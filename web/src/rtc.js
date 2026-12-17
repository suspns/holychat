import { clock, id } from "./secure";
export class Calls {
  constructor(client, update, notice) {
    this.c = client;
    this.update = update;
    this.notice = notice;
    this.local = null;
    this.remote = null;
    this.call = null;
    client.events["call.state"] = (v) =>
      this.state(v).catch((e) => this.fail(e));
    client.events.signals = () => this.drain();
    this.timer = setInterval(() => this.poll(), 4000);
  }
  async poll() {
    const r = this.call;
    if (!r) return;
    if (r.deadline <= clock())
      return this.stop(r.state === "ringing" ? "missed" : "ended");
    try {
      await this.state(await this.c.http("/v1/calls/" + r.call_id));
    } catch (e) {
      if ([401, 404].includes(e.status)) this.stop("ended");
    }
  }
  async start(peer, video) {
    if (this.call) throw Error("Already in a call");
    await this.c.pin(peer.devices[0].id, peer.id);
    const r = await this.c.emit("call.invite", {
      call_id: id(),
      target_device: peer.devices[0].id,
    });
    this.call = r;
    this.peer = peer;
    this.outgoing = true;
    this.video = video;
    if (r.state === "busy") {
      this.notice("Busy");
      return this.stop("busy");
    }
    this.update();
    await this.signal("invite", { video });
  }
  async signal(kind, fields = {}) {
    const r = this.call;
    if (r)
      await this.c.send(
        this.peer,
        { type: "rtc", call: r.call_id, kind, ...fields },
        Math.max(1, Math.min(45, r.deadline - clock())),
      );
  }
  async drain() {
    if (this.draining) return;
    this.draining = true;
    try {
      while (this.c.state.signals?.length) {
        const { d, owner, expire } = await this.c.change((s) =>
          s.signals.shift(),
        );
        if (expire <= clock() || !/^[a-f0-9]{32}$/.test(d.call)) continue;
        if (d.kind === "invite" && !this.call) {
          const peer = this.c.people.find((p) => p.id === owner);
          if (!peer) continue;
          const r = await this.c.http("/v1/calls/" + d.call);
          if (r.caller !== owner || r.callee !== this.c.access.account_id)
            continue;
          this.peer = peer;
          this.call = r;
          this.outgoing = false;
          this.video = d.video === true;
          if (r.state !== "ringing") await this.stop(r.state);
          else this.update();
          continue;
        }
        if (
          !this.call ||
          this.peer.id !== owner ||
          d.call !== this.call.call_id
        )
          continue;
        if (d.kind === "ready" && this.outgoing) {
          await this.state(await this.c.http("/v1/calls/" + d.call));
          if (this.call?.state === "accepted" && !this.pc) {
            await this.setup();
            await this.offer(false);
          }
        } else if (d.kind === "restart" && this.outgoing && this.pc)
          await this.offer(true);
        else if (
          d.kind === "offer" &&
          !this.outgoing &&
          this.pc &&
          d.round > this.round
        ) {
          this.round = d.round;
          await this.pc.setRemoteDescription({ type: "offer", sdp: d.sdp });
          await this.describe(await this.pc.createAnswer());
        } else if (
          d.kind === "answer" &&
          this.outgoing &&
          this.pc &&
          d.round === this.round &&
          this.pc.signalingState === "have-local-offer"
        ) {
          await this.pc.setRemoteDescription({ type: "answer", sdp: d.sdp });
        }
      }
    } catch (e) {
      this.fail(e);
    } finally {
      this.draining = false;
    }
  }
  async act(action) {
    if (!this.call) return;
    const { call_id, version } = this.call;
    try {
      const r = await this.c.emit("call.action", { call_id, action, version });
      await this.state(r);
      if (action === "accept" && this.call) {
        await this.setup();
        await this.signal("ready");
      }
    } catch (e) {
      this.fail(e);
    }
  }
  async state(v) {
    if (
      !this.call ||
      v.call_id !== this.call.call_id ||
      v.version < this.call.version
    )
      return;
    if (!["ringing", "accepted"].includes(v.state)) return this.stop(v.state);
    this.call = v;
    this.update();
  }
  async setup() {
    const r = this.call;
    const ice = await this.c.http("/v1/calls/ice", "POST", {
      call_id: r.call_id,
    });
    const relay = this.c.state.settings.relay;
    if (relay && !ice.ice_servers.length)
      throw Error("Relay-only selected but no TURN server is configured.");
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: true,
      video: this.video
        ? { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" }
        : false,
    });
    if (this.call?.call_id !== r.call_id) {
      stream.getTracks().forEach((t) => t.stop());
      throw Error("Call ended");
    }
    this.local = stream;
    this.round = 0;
    this.facing = "user";
    this.retries = 0;
    const pc = (this.pc = new RTCPeerConnection({
      iceServers: ice.ice_servers,
      iceTransportPolicy: relay ? "relay" : "all",
    }));
    this.remote = new MediaStream();
    for (const track of stream.getTracks()) pc.addTrack(track, stream);
    pc.ontrack = (e) => {
      if (this.pc === pc) {
        this.remote.addTrack(e.track);
        this.update();
      }
    };
    pc.onconnectionstatechange = () => {
      if (this.pc !== pc) return;
      this.update();
      if (pc.connectionState === "connected") clearTimeout(this.retryTimer);
      if (["failed", "disconnected"].includes(pc.connectionState)) {
        clearTimeout(this.retryTimer);
        this.retryTimer = setTimeout(
          () => this.restart().catch((e) => this.fail(e)),
          2500,
        );
      }
    };
    this.update();
  }
  async restart() {
    if (!this.pc || this.pc.connectionState === "connected") return;
    if (++this.retries > 2) return this.act("end");
    if (this.outgoing) await this.offer(true);
    else await this.signal("restart");
    this.retryTimer = setTimeout(
      () => this.restart().catch((e) => this.fail(e)),
      8000,
    );
  }
  async offer(restart) {
    if (this.pc.signalingState !== "stable") return;
    this.round++;
    await this.describe(await this.pc.createOffer({ iceRestart: restart }));
  }
  async describe(desc) {
    const pc = this.pc;
    await pc.setLocalDescription(desc);
    // Non-trickle ICE. Carry candidates and fingerprints together inside encrypted SDP.
    if (pc.iceGatheringState !== "complete")
      await new Promise((done) => {
        const timer = setTimeout(finish, 6000);
        function finish() {
          clearTimeout(timer);
          pc.onicegatheringstatechange = null;
          done();
        }
        pc.onicegatheringstatechange = () => {
          if (pc.iceGatheringState === "complete") finish();
        };
      });
    if (this.pc === pc)
      await this.signal(desc.type, {
        sdp: pc.localDescription.sdp,
        round: this.round,
      });
  }
  mute() {
    const t = this.local?.getAudioTracks()[0];
    if (t) t.enabled = !t.enabled;
    this.update();
  }
  async switchCamera() {
    const old = this.local?.getVideoTracks()[0];
    if (!old) return;
    const next = this.facing === "user" ? "environment" : "user";
    const track = (
      await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { exact: next } },
      })
    ).getVideoTracks()[0];
    try {
      await this.pc
        .getSenders()
        .find((s) => s.track === old)
        .replaceTrack(track);
    } catch (e) {
      track.stop();
      throw e;
    }
    old.stop();
    this.local.removeTrack(old);
    this.local.addTrack(track);
    this.facing = next;
    this.update();
  }
  async speaker(element) {
    if (!element.setSinkId || !navigator.mediaDevices.selectAudioOutput)
      throw Error("Use the Android audio output control on this device.");
    const choice = await navigator.mediaDevices.selectAudioOutput();
    await element.setSinkId(choice.deviceId);
  }
  fail(e) {
    this.notice(e.message);
    const r = this.call;
    if (r?.state === "accepted")
      this.c
        .emit("call.action", {
          call_id: r.call_id,
          action: "end",
          version: r.version,
        })
        .catch(() => {});
    this.stop("ended");
  }
  async stop(reason) {
    if (!this.call) return;
    const history = {
      id: this.call.call_id,
      peer: this.peer.display_name,
      at: clock(),
      state: reason,
      video: this.video,
    };
    clearTimeout(this.retryTimer);
    this.call = null;
    this.local?.getTracks().forEach((t) => t.stop());
    this.pc?.close();
    this.pc = null;
    this.local = null;
    this.remote = null;
    this.update();
    await this.c.change((s) => {
      s.calls = [history, ...s.calls].slice(0, 80);
    });
  }
}
