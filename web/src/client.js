import { io } from "socket.io-client";
import { Capacitor } from "@capacitor/core";
import * as S from "./secure";

const origin = Capacitor.isNativePlatform()
  ? "http://127.0.0.1:5056"
  : location.origin;
const url64 = (b) =>
  S.b64(b).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const j64 = (v) => url64(S.utf(JSON.stringify(v)));
const valid = (s) => typeof s === "string" && /^[a-f0-9]{32}$/.test(s);
function storage() {
  return new Promise((resolve, reject) => {
    const db = indexedDB.open("holychat-v1", 1);
    db.onupgradeneeded = () => db.result.createObjectStore("vault");
    db.onerror = () => reject(db.error);
    db.onsuccess = () => {
      db.result.onversionchange = () => db.result.close();
      resolve(
        (name, value) =>
          new Promise((yes, no) => {
            const tx = db.result.transaction(
              "vault",
              value === undefined ? "readonly" : "readwrite",
            );
            const store = tx.objectStore("vault");
            const op =
              value === undefined ? store.get(name) : store.put(value, name);
            tx.oncomplete = () => yes(op.result);
            tx.onabort = () => no(tx.error);
          }),
      );
    };
  });
}

export class Client {
  constructor(render, notice) {
    this.render = render;
    this.notice = notice;
    this.events = {};
    this.tasks = Promise.resolve();
    this.access = null;
  }
  async open(password) {
    await S.ready;
    this.db = await storage();
    let saved = await this.db("snapshot");
    this.salt = saved?.salt || crypto.getRandomValues(new Uint8Array(16));
    this.key = S.unlockKey(password, this.salt);
    if (saved) {
      try {
        this.state = JSON.parse(S.decode(S.unpack(saved.box, this.key)));
        trim(this.state);
      } catch {
        throw Error("Cannot unlock. Check your passphrase.");
      }
    } else this.state = await S.fresh();
    this.signing = await this.db("sign");
    if (saved && !this.signing)
      throw Error("This vault has lost its device key.");
    if (!this.signing) {
      this.signing = await crypto.subtle.generateKey(
        { name: "ECDSA", namedCurve: "P-256" },
        false,
        ["sign", "verify"],
      );
      await this.db("sign", this.signing);
    }
    const { kty, crv, x, y } = await crypto.subtle.exportKey(
      "jwk",
      this.signing.publicKey,
    );
    this.jwk = { kty, crv, x, y };
    this.access = this.state.auth;
  }
  async commit(next) {
    await this.db("snapshot", {
      salt: this.salt,
      box: S.pack(S.utf(JSON.stringify(next)), this.key),
    });
    this.state = next;
  }
  change(fn) {
    const task = this.tasks.then(async () => {
      const copy = structuredClone(this.state);
      const value = await fn(copy);
      await this.commit(copy);
      return value;
    });
    this.tasks = task.catch(() => {});
    return task;
  }
  async http(path, method = "GET", data, signed = true, extra = {}) {
    const token = signed ? this.access?.access_token : null;
    if (signed && !token) throw Error("Please sign in again.");
    const proof = {
      jti: S.id(),
      iat: S.clock(),
      htm: method,
      htu: origin + path.split("?")[0],
    };
    const headers = { ...extra };
    if (token) {
      headers.Authorization = "DPoP " + token;
      proof.ath = url64(await crypto.subtle.digest("SHA-256", S.utf(token)));
    }
    const input =
      j64({ typ: "dpop+jwt", alg: "ES256", jwk: this.jwk }) + "." + j64(proof);
    headers.DPoP =
      input +
      "." +
      url64(
        await crypto.subtle.sign(
          { name: "ECDSA", hash: "SHA-256" },
          this.signing.privateKey,
          S.utf(input),
        ),
      );
    const binary = data instanceof Uint8Array;
    if (data !== undefined)
      headers["Content-Type"] = binary
        ? "application/octet-stream"
        : "application/json";
    const res = await fetch(origin + path, {
      headers,
      method,
      body: binary ? data : JSON.stringify(data),
      credentials: "omit",
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(20000),
    });
    if (res.status === 204) return;
    if (res.ok && res.headers.get("Content-Type")?.includes("octet-stream"))
      return new Uint8Array(await res.arrayBuffer());
    const result = await res.json();
    if (!res.ok)
      throw Object.assign(
        Error(
          (result.error || "Request failed").replaceAll("_", " ") +
            (res.status === 429
              ? " · wait " + (res.headers.get("Retry-After") || 60) + "s"
              : ""),
        ),
        { status: res.status },
      );
    return result;
  }
  async otp(phone, purpose = "login") {
    this.phone = phone;
    this.purpose = purpose;
    const result = await this.http(
      "/v1/auth/otp",
      "POST",
      { phone_e164: phone, purpose, proof_jwk: this.jwk },
      purpose !== "login",
    );
    this.challenge = result.challenge_id;
  }
  async verify(code) {
    const auth = await this.http(
      "/v1/auth/verify",
      "POST",
      { phone_e164: this.phone, code, challenge_id: this.challenge },
      this.purpose !== "login",
    );
    if (this.purpose !== "login") return auth.step_up_token;
    if (this.state.device && this.state.device !== auth.device_id)
      throw Error("This vault belongs to another device.");
    this.access = auth;
    await this.change((s) => {
      s.device = auth.device_id;
      s.auth = auth;
      s.phone = this.phone;
    });
  }
  async refresh() {
    if (this.rotating) return this.rotating;
    this.rotating = (async () => {
      const token = this.access.refresh_token;
      const newAuth = await this.http(
        "/v1/auth/refresh",
        "POST",
        { refresh_token: token },
        false,
      );
      this.access = newAuth;
      await this.change((s) => {
        s.auth = newAuth;
      });
    })().finally(() => {
      this.rotating = null;
    });
    return this.rotating;
  }
  async publish() {
    const { available } = await this.http("/v1/keys/self/counts");
    // Persist all private prekeys before making the public halves available.
    if (
      available < 5 ||
      !this.state.current ||
      this.state.signed[this.state.current].at < S.clock() - 21 * 86400
    ) {
      const keys = await this.change((s) =>
        S.bundle(s, available < 5 ? 20 : 0),
      );
      await this.http("/v1/keys/self", "PUT", keys);
    }
  }
  async connect() {
    if (this.connecting) return;
    this.connecting = true;
    try {
      this.socket?.disconnect();
      const { ticket } = await this.http("/v1/auth/socket-ticket", "POST", {});
      const sock = (this.socket = io(origin, {
        auth: { ticket },
        transports: ["websocket"],
        reconnection: false,
        forceNew: true,
      }));
      sock.on("inbox.ready", () => this.sync());
      sock.on("connect", () => {
        this.render();
        this.sync();
        this.events.online?.();
      });
      sock.on("disconnect", () => this.render());
      sock.onAny((name, data) => this.events[name]?.(data));
    } finally {
      this.connecting = false;
    }
  }
  emit(event, p) {
    if (!this.socket?.connected) throw Error("Reconnect to continue.");
    return this.socket
      .timeout(8000)
      .emitWithAck(event, p)
      .then((r) => {
        if (!r?.ok) throw Error(r?.error || "Relay unavailable");
        return r;
      });
  }
  async start() {
    if (this.access.expires_at <= S.clock() + 45) await this.refresh();
    this.profile = await this.http("/v1/me");
    await this.publish();
    await this.contacts();
    await this.connect();
    clearInterval(this.timer);
    this.timer = setInterval(() => this.tick(), 15000);
    this.render();
  }
  async tick() {
    if (this.ticking || !this.access) return;
    this.ticking = true;
    try {
      if (this.access.expires_at <= S.clock() + 45) {
        await this.refresh();
        this.socket?.disconnect();
      }
      if (!this.socket?.connected) await this.connect();
      else await this.emit("presence.ping", {});
      await this.sync();
      if (
        this.state.messages.some((m) => m.disappear && m.expires <= S.clock())
      )
        await this.change(trim);
      this.render();
    } catch (e) {
      this.notice(e.message);
    } finally {
      this.ticking = false;
    }
  }
  async contacts() {
    this.people = (await this.http("/v1/contacts")).items;
  }
  async pin(peer, account) {
    if (!valid(peer)) throw Error("Unknown device");
    const remote = await this.http("/v1/keys/" + peer);
    if (remote.account !== account)
      throw Error("Account changed. Verify your contact.");
    if (this.state.pins[peer] !== remote.identity)
      await this.change((s) => S.pin(s, peer, remote.identity));
  }
  async send(contact, payload, ttl = 604800) {
    const peer = contact.devices[0].id;
    if (navigator.onLine || !this.state.pins[peer]) {
      try {
        await this.pin(peer, contact.id);
      } catch (e) {
        if (
          !this.state.pins[peer] ||
          !(e instanceof TypeError || e.name === "TimeoutError")
        )
          throw e;
      }
    }
    const result = await this.change(async (s) => {
      trim(s);
      const p = await S.encrypt(
        s,
        s.device,
        peer,
        payload,
        () => this.http("/v1/keys/claim", "POST", { target_device: peer }),
        ttl,
      );
      s.outbox.push(p);
      if (["text", "media"].includes(payload.type))
        s.messages.push({
          ...payload,
          id: p.cid,
          peer,
          mine: true,
          at: S.clock(),
          expires: p.expires,
          status: "pending",
        });
      if (payload.type === "delete")
        s.messages = s.messages.filter(
          (m) => m.id !== payload.ref || m.peer !== peer || !m.mine,
        );
      return p.cid;
    });
    this.render();
    await this.flush();
    return result;
  }
  async flush() {
    if (this.flushing) {
      await this.flushing;
      return this.flush();
    }
    this.flushing = (async () => {
      for (const item of this.state.outbox.slice()) {
        if (item.expires <= S.clock()) {
          await this.change(trim);
          continue;
        }
        if (item.retry > S.clock() || item.failed) continue;
        const { retry, attempts, failed, ...wire } = item;
        try {
          if (this.socket?.connected) await this.emit("sealed.send", wire);
          else await this.http("/v1/sealed", "POST", wire);
          await this.change((s) => {
            s.outbox = s.outbox.filter((w) => w.cid !== item.cid);
            const m = s.messages.find((m) => m.mine && m.id === item.cid);
            if (m?.status === "pending") m.status = "sent";
          });
        } catch (e) {
          await this.change((s) => {
            const w = s.outbox.find((x) => x.cid === item.cid);
            if (w) {
              w.attempts = (w.attempts || 0) + 1;
              w.retry =
                S.clock() + Math.min(120, 2 ** w.attempts) + Math.random() * 2;
              w.failed =
                [400, 403, 404, 409].includes(e.status) ||
                ["unavailable", "conflict", "invalid"].includes(e.message);
              const m = s.messages.find((m) => m.mine && m.id === item.cid);
              if (w.failed && m) m.status = "failed";
            }
          });
          this.notice("Send pending or blocked. " + e.message);
        }
      }
      this.render();
    })().finally(() => {
      this.flushing = null;
    });
    return this.flushing;
  }
  async sync() {
    if (this.syncing) {
      this.again = true;
      return;
    }
    this.syncing = true;
    try {
      await this.flush();
      for (let page = 0; page < 10; page++) {
        const { items } = await this.http("/v1/sealed");
        if (!items.length) break;
        const ack = [];
        for (const item of items) {
          if (!this.people.some((p) => p.id === item.account))
            await this.contacts();
          const peer = this.people.find(
            (p) => p.id === item.account && p.devices[0].id === item.sender,
          );
          if (!peer) continue;
          if (!this.state.seen[item.sender + item.cid]) {
            try {
              await this.pin(item.sender, item.account);
              await this.change(async (s) => {
                const d = await S.decrypt(s, s.device, item);
                s.seen[item.sender + item.cid] = item.expires;
                await applyPayload(s, item, d, peer, this);
              });
            } catch (e) {
              this.notice(
                e.message.includes("Identity")
                  ? e.message
                  : "Could not verify an incoming message. It was not displayed.",
              );
              continue;
            }
          }
          ack.push(item.seq);
        }
        if (ack.length)
          await this.http("/v1/sealed/ack", "POST", { seqs: ack });
        if (items.length < 8 || !ack.length) break;
      }
      await this.flush();
      this.render();
      this.events.signals?.();
      if (!this.checked || S.clock() - this.checked > 120) {
        this.checked = S.clock();
        await this.publish();
      }
    } catch (e) {
      this.notice(e.message);
    } finally {
      this.syncing = false;
      if (this.again) {
        this.again = false;
        setTimeout(() => this.sync(), 100);
      }
    }
  }
  async read(contact) {
    if (!this.profile.privacy.allow_read || document.hidden) return;
    const peer = contact.devices[0].id;
    const unread = this.state.messages
      .filter((m) => m.peer === peer && !m.mine && !m.read)
      .slice(-30);
    if (!unread.length) return;
    if (!(await this.http("/v1/peers/" + contact.id)).read_ok) return;
    await this.change(async (s) => {
      const refs = unread.map((m) => m.id);
      for (const m of s.messages)
        if (!m.mine && m.peer === peer && refs.includes(m.id)) m.read = true;
      s.outbox.push(await S.encrypt(s, s.device, peer, { type: "read", refs }));
    });
    await this.flush();
  }
}
function trim(s) {
  const t = S.clock();
  s.messages = s.messages.filter((m) => !m.disappear || m.expires > t);
  for (const p of s.outbox)
    if (p.expires <= t) {
      const m = s.messages.find((m) => m.id === p.cid);
      if (m) m.status = "expired";
    }
  s.outbox = s.outbox.filter((p) => p.expires > t);
  for (const table of [s.dead, s.seen])
    for (const [id, expiry] of Object.entries(table))
      if (expiry <= t) delete table[id];
}
async function applyPayload(s, i, d, contact, client) {
  const peer = i.sender;
  trim(s);
  if (["text", "media"].includes(d.type)) {
    if (s.dead[peer + i.cid]) return;
    if (typeof d.text !== "string" || d.text.length > 4096)
      throw Error("Invalid message");
    s.messages.push({
      type: d.type,
      text: d.text,
      file: d.file,
      reply: d.reply,
      forward: !!d.forward,
      disappear: !!d.disappear,
      id: i.cid,
      peer,
      mine: false,
      at: S.clock(),
      expires: i.expires,
    });
    s.outbox.push(
      await S.encrypt(s, s.device, peer, { type: "delivered", refs: [i.cid] }),
    );
  } else if (["delivered", "read"].includes(d.type) && Array.isArray(d.refs)) {
    for (const m of s.messages)
      if (
        m.mine &&
        m.peer === peer &&
        d.refs.includes(m.id) &&
        m.status !== "read"
      )
        m.status = d.type;
  } else if (d.type === "delete" && valid(d.ref)) {
    s.messages = s.messages.filter(
      (m) => m.mine || m.peer !== peer || m.id !== d.ref,
    );
    s.dead[peer + d.ref] = i.expires;
  } else if (d.type === "rtc") {
    s.signals ??= [];
    s.signals.push({ d, owner: contact.id, expire: i.expires });
  }
}
