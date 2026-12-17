import { Client } from "./client";
import { Calls } from "./rtc";
import { attach, openFile, recordVoice } from "./media";
import { language, phrase, suggest, summary } from "./local";
import { Capacitor, registerPlugin } from "@capacitor/core";
import { PushNotifications } from "@capacitor/push-notifications";
import QRCode from "qrcode";
import jsQR from "jsqr";
import * as S from "./secure";

const $ = (id) => document.getElementById(id);
const app = $("app"),
  sheet = $("sheet"),
  live = $("live");
const paths = {
  chats: "M4 4h16v12H9l-5 4z M8 9h8M8 12h5",
  call: "M4 3h4l2 5-3 2q2 5 7 7l2-3 5 2v4Q5 23 3 5z",
  video: "M3 6h12v12H3z M15 10l6-4v12l-6-4z",
  back: "M20 12H4l7-7M4 12l7 7",
  plus: "M12 4v16M4 12h16",
  shield: "M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M8 12l3 3 5-6",
  close: "M5 5l14 14M19 5L5 19",
  send: "M3 3l18 9-18 9 4-9zM7 12h14",
  mic: "M9 5a3 3 0 016 0v6a3 3 0 01-6 0zM5 10a7 7 0 0014 0M12 17v5M8 22h8",
  people: "M7 8a4 4 0 108 0 4 4 0 10-8 0M3 21q0-7 8-7t8 7M20 4v6M17 7h6",
  star: "M12 2q1 9 10 10-9 1-10 10Q11 13 2 12 11 11 12 2M19 2v5M17 4h5",
  settings:
    "M3 7h6M13 7h8M3 17h10M17 17h4M9 7a2 2 0 104 0 2 2 0 10-4 0M13 17a2 2 0 104 0 2 2 0 10-4 0",
  clip: "M20 11L11 20A6 6 0 012 12L12 2a4 4 0 016 6l-9 9a2 2 0 01-3-3l8-8",
};
const el = (tag, cls, ...children) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...children);
  return e;
};
const div = (cls, ...nodes) => el("div", cls, ...nodes);
const small = (s) => el("small", "", s);
const note = (s) => el("p", "note", s);
const head = (s) => el("h2", "", s);
function icon(name) {
  const ns = "http://www.w3.org/2000/svg",
    svg = document.createElementNS(ns, "svg"),
    p = document.createElementNS(ns, "path");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "1.8",
    "stroke-linejoin": "round",
    "stroke-linecap": "round",
    "aria-hidden": "true",
  }))
    svg.setAttribute(k, v);
  p.setAttribute("d", paths[name]);
  svg.append(p);
  return svg;
}
let toastTimer;
function notice(text) {
  const target = [live, sheet].find((x) => x.open);
  if (target) {
    let line = target.querySelector(".error");
    if (!line) {
      line = note("");
      line.className = "warn error";
      target.append(line);
    }
    line.textContent = text;
    return;
  }
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 5500);
}
function btn(label, fn, cls = "", symbol) {
  const b = el("button", cls);
  if (symbol) b.append(icon(symbol));
  if (!cls.includes("icon")) b.append(label);
  b.setAttribute("aria-label", label);
  b.title = label;
  b.type = "button";
  b.onclick = async () => {
    if (b.disabled) return;
    b.disabled = true;
    try {
      await fn(b);
    } catch (e) {
      notice(e.message || "Action failed");
    } finally {
      b.disabled = false;
    }
  };
  return b;
}
const ib = (label, name, fn, fill = "bare") =>
  btn(label, fn, "icon " + fill, name);
const primary = (t, f) => btn(t, f, "primary wide");
const bar = (...nodes) => div("bar", ...nodes);
function input(label, type = "text", value = "") {
  const x = el("input");
  x.type = type;
  x.value = value;
  x.setAttribute("aria-label", label);
  return x;
}
const field = (label, x) => el("label", "", label, x);
function toggle(text, value, change) {
  const t = input(text, "checkbox");
  t.checked = !!value;
  t.onchange = async () => {
    try {
      await change(t.checked);
    } catch (e) {
      t.checked = !t.checked;
      notice(e.message);
    }
  };
  return el("label", "row", text, t);
}
let objectUrl, pushHandle;
function modal(name, ...nodes) {
  sheet.replaceChildren(
    div(
      "row",
      div("grow", head(name)),
      ib("Close", "close", () => sheet.close()),
    ),
    ...nodes,
  );
  if (!sheet.open) sheet.showModal();
}
sheet.onclose = () => {
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = null;
};
const clock = (t) =>
  new Date(t * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
const c = new Client(render, notice);
let tab = "Chats",
  peer = null,
  rtc,
  reply,
  stopRecording,
  ttl = 604800,
  inputText,
  waiting = false,
  cloud = false,
  readTimer;
let lastTyping = 0,
  typingUntil = 0,
  onlineUntil = 0;
const did = () => peer?.devices[0].id;
const dark = () =>
  localStorage.theme === "dark" ||
  (!localStorage.theme && matchMedia("(prefers-color-scheme: dark)").matches);
const theme = () =>
  (document.documentElement.dataset.theme = dark() ? "dark" : "light");
theme();
if (!Capacitor.isNativePlatform() && "serviceWorker" in navigator)
  navigator.serviceWorker.register("/sw.js").catch(() => {});
function intro(...parts) {
  const img = el("img");
  img.src = "/mark.svg";
  img.width = 62;
  img.alt = "";
  app.replaceChildren(
    el(
      "section",
      "intro",
      div(
        "art",
        img,
        div("", small("LOCAL PILOT   /   01"), el("h1", "", "HolyChat")),
      ),
      ...parts,
    ),
  );
}
async function login() {
  const exists = await indexedDB
    .databases?.()
    .then((list) => list.some((x) => x.name === "holychat-v1"))
    .catch(() => false);
  const pass = input("Local passphrase", "password");
  pass.autocomplete = exists ? "current-password" : "new-password";
  pass.placeholder = "At least 12 characters";
  const next = primary(exists ? "Unlock" : "Create local vault", async () => {
    if (pass.value.length < 12) throw Error("Choose at least 12 characters.");
    await c.open(pass.value);
    pass.value = "";
    if (c.access) {
      try {
        await enter();
        return;
      } catch (e) {
        if (e.status !== 401) {
          notice(e.message);
          return;
        }
      }
    }
    phoneScreen();
  });
  pass.onkeydown = (e) => {
    if (e.key === "Enter") next.click();
  };
  intro(
    head(exists ? "Welcome back" : "Your private space"),
    note(
      "Your passphrase protects messages and keys on this device. Keep it safe. We can’t recover it.",
    ),
    field("Local passphrase", pass),
    next,
    div(
      "warn",
      "Testing only. Use fictional phone numbers and sample conversations.",
    ),
    btn(
      "Switch theme",
      () => {
        localStorage.theme = dark() ? "light" : "dark";
        theme();
      },
      "bare",
    ),
  );
}
function phoneScreen() {
  const phone = input(
    "Fictional phone",
    "tel",
    c.state.phone || "+12025550141",
  );
  if (c.state.device) phone.readOnly = true;
  intro(
    head("Register this browser"),
    note(
      "Pick a fictional number from +12025550100 to +12025550199. Use a second browser profile and a different number for another person. No SMS is sent.",
    ),
    field("Fictional phone", phone),
    primary("Request test code", async () => {
      await c.otp(phone.value.trim());
      const code = input("Code", "text");
      code.maxLength = 6;
      code.inputMode = "numeric";
      code.autocomplete = "one-time-code";
      intro(
        head("Check your test mailbox"),
        note("In your second Termux session run"),
        el("code", "", "python -m holychat codes"),
        note(
          "Use the six digits beside " +
            c.challenge.slice(0, 6) +
            ". Valid for three minutes.",
        ),
        field("Code", code),
        primary("Sign in", async () => {
          await c.verify(code.value);
          await enter();
        }),
        btn("Back", phoneScreen, "bare"),
      );
    }),
  );
}
async function enter() {
  c.events.online = watch;
  c.events["presence.changed"] = (p) => {
    if (p.peer_id === peer?.id) {
      onlineUntil = p.online ? p.expires_at : 0;
      subtitle();
    }
  };
  c.events["typing.changed"] = (p) => {
    if (p.peer_id === peer?.id) {
      typingUntil = p.active ? p.expires_at : 0;
      subtitle();
    }
  };
  await c.start();
  rtc = new Calls(c, callView, notice);
  rtc.drain();
  c.features = await c.http("/v1/features");
  cloud = (await c.http("/v1/me/consents/ai_remote")).granted;
  if (!c.state.welcome) setup();
  else go("Chats");
}
function setup() {
  const name = input("Your display name", "text", "");
  name.maxLength = 60;
  name.placeholder = "Choose a test name";
  let discover = false;
  intro(
    head("Set up your profile"),
    note(c.state.phone),
    field("Display name", name),
    toggle("Let people find me by number", false, (v) => (discover = v)),
    note(
      "When enabled, someone who knows this number can see your name and about text and begin a chat. Change this anytime in Privacy.",
    ),
    primary("Open inbox", async () => {
      if (!name.value.trim()) throw Error("Enter a display name.");
      await changeProfile({ display_name: name.value });
      await discoverable(discover);
      await c.change((s) => {
        s.welcome = true;
      });
      go("Chats");
    }),
  );
}
async function changeProfile(data) {
  c.profile = await c.http("/v1/me", "PATCH", data);
}
async function discoverable(granted) {
  await c.http("/v1/me/consents/discovery", "PUT", {
    notice_version: "discovery-v1",
    granted,
  });
  c.profile.privacy.discoverable = granted;
}
function go(name) {
  if (stopRecording) {
    stopRecording();
    stopRecording = null;
  }
  tab = name;
  peer = null;
  reply = null;
  inputText = null;
  render();
}
function empty(title, desc, action) {
  return div(
    "empty",
    div("sign", icon("chats")),
    head(title),
    note(desc),
    action || "",
  );
}
const emblems = { sun: "☀", leaf: "☘", star: "✦", moon: "☾" };
function avatar(p) {
  return div(
    "avatar",
    emblems[p.avatar] || Array.from(p.display_name)[0].toUpperCase(),
  );
}
function person(p, action = () => openChat(p)) {
  const row = btn("", action, "row");
  const last = c.state.messages.findLast(
    (m) =>
      m.peer === p.devices[0].id && (!m.disappear || m.expires > S.clock()),
  );
  row.append(
    avatar(p),
    div(
      "grow",
      p.display_name,
      small(last ? last.text.slice(0, 54) : p.about || "Start a conversation"),
    ),
    small(last ? clock(last.at) : ""),
  );
  row.setAttribute("aria-label", p.display_name);
  return row;
}
function add() {
  const n = input("Fictional number", "tel", "+120255501");
  n.maxLength = 12;
  modal(
    "Find a contact",
    note(
      "Enter a fictional number with discovery enabled. A match adds it to your contacts.",
    ),
    field("Phone number", n),
    primary("Find and open chat", async () => {
      const r = await c.http("/v1/contacts/lookup", "POST", {
        phone_e164: n.value.trim(),
      });
      if (!r.match)
        throw Error(
          "No available contact. Check the number and discovery setting.",
        );
      await c.contacts();
      sheet.close();
      openChat(r.match);
    }),
  );
}
function render() {
  if (!rtc || !c.state?.welcome) return;
  if (peer) {
    feed();
    return;
  }
  if (tab === "Privacy" && $("preferences")) return;
  if (tab === "AI" && $("compose-ai")) return;
  const old = $("page")?.scrollTop || 0;
  const mark = el("img");
  mark.src = "/mark.svg";
  mark.width = 41;
  mark.alt = "";
  const title = tab === "Chats" ? "HolyChat" : tab;
  const header = el(
    "header",
    "",
    mark,
    div(
      "grow",
      el("h1", "", title),
      small(c.socket?.connected ? "Connected · Local pilot" : "Reconnecting…"),
    ),
    ib("Find a contact", "plus", add, "primary"),
  );
  const page = div("page");
  page.id = "page";
  if (tab === "Chats") {
    const list = c.people
      .slice()
      .sort(
        (a, b) =>
          (c.state.messages.findLast((m) => m.peer === b.devices[0].id)?.at ||
            0) -
          (c.state.messages.findLast((m) => m.peer === a.devices[0].id)?.at ||
            0),
      );
    page.append(
      div(
        "row",
        div("grow", head("Conversations")),
        ib("Refresh contacts", "people", async () => {
          await c.contacts();
          render();
        }),
      ),
    );
    if (!list.length)
      page.append(
        empty(
          "Start a conversation",
          "Ask another pilot user to enable discovery, then look up their test number.",
          btn("Find a contact", add, "primary", "plus"),
        ),
      );
    for (const p of list) page.append(person(p));
    page.append(
      note(
        "Encrypted chats · Verify a contact’s safety number before trusting a new device.",
      ),
    );
  } else if (tab === "Calls") {
    if (!c.state.calls.length)
      page.append(
        empty("No calls yet", "Open a chat to start a voice or video call."),
      );
    for (const v of c.state.calls)
      page.append(
        div(
          "row",
          icon(v.video ? "video" : "call"),
          div("grow", v.peer, small(v.state)),
          small(new Date(v.at * 1000).toLocaleString()),
        ),
      );
  } else if (tab === "Privacy") prefs(page);
  else aiPage(page);
  const nav = el("nav");
  for (const [name, symbol] of [
    ["Chats", "chats"],
    ["Calls", "call"],
    ["AI", "star"],
    ["Privacy", "settings"],
  ])
    nav.append(
      btn(name, () => go(name), tab === name ? "active" : "bare", symbol),
    );
  app.replaceChildren(header, page, nav);
  page.scrollTop = old;
}
function watch() {
  if (peer && c.socket?.connected)
    c.emit("presence.watch", { peer_ids: [peer.id] }).catch(() => {});
}
function subtitle() {
  const tag = $("subtitle");
  if (tag)
    tag.textContent =
      typingUntil > S.clock()
        ? "Typing…"
        : onlineUntil > S.clock()
          ? "Online"
          : c.state.verified[did()]
            ? "Verified identity"
            : "Check safety number";
}
setInterval(subtitle, 1000);
function openChat(p) {
  peer = p;
  reply = null;
  ttl = 604800;
  typingUntil = onlineUntil = 0;
  watch();
  const sub = small("");
  sub.id = "subtitle";
  const name = btn("", safety, "grow bare");
  name.append(div("grow", head(p.display_name), sub));
  name.setAttribute("aria-label", "Safety number");
  const header = el(
    "header",
    "",
    ib("Back", "back", () => go("Chats")),
    name,
    ib("Voice call", "call", () => rtc.start(p, false)),
    ib("Video call", "video", () => rtc.start(p, true)),
    ib("Chat controls", "settings", chatOptions),
  );
  inputText = el("textarea");
  inputText.rows = 1;
  inputText.placeholder = "Message";
  inputText.maxLength = 4096;
  inputText.setAttribute("aria-label", "Message");
  inputText.oninput = () => {
    if (Date.now() - lastTyping > 2300 && c.profile.privacy.allow_typing) {
      lastTyping = Date.now();
      c.emit("typing.set", { peer_id: p.id, active: true }).catch(() => {});
    }
  };
  const send = ib(
    "Send",
    "send",
    async () => {
      const text = inputText.value.trim();
      if (!text) return;
      inputText.value = "";
      const payload = {
        type: "text",
        text,
        reply: reply?.id,
        disappear: ttl < 604800,
      };
      reply = null;
      try {
        await c.send(p, payload, ttl);
      } catch (e) {
        if (peer === p) inputText.value = text;
        throw e;
      }
      if (c.profile.privacy.allow_typing)
        c.emit("typing.set", { peer_id: p.id, active: false }).catch(() => {});
    },
    "primary",
  );
  inputText.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send.click();
    }
  };
  const files = input("Attach a file", "file");
  files.hidden = true;
  files.onchange = () => {
    const f = files.files[0];
    if (f) attach(c, p, f, ttl).catch((e) => notice(e.message));
    files.value = "";
  };
  const mic = ib("Record voice note", "mic", async (b) => {
    if (stopRecording) {
      stopRecording();
      return;
    }
    stopRecording = await recordVoice((f) => {
      stopRecording = null;
      b.classList.remove("danger");
      if (peer === p)
        modal(
          "Voice note",
          note("Send this recording to " + p.display_name + "?"),
          primary("Send recording", async () => {
            await attach(c, p, f, ttl, true);
            sheet.close();
          }),
        );
    });
    b.classList.add("danger");
    notice("Recording · Tap the microphone to stop");
  });
  const panel = div("feed");
  panel.id = "feed";
  const tools = div("tools");
  tools.id = "tools";
  app.replaceChildren(
    header,
    panel,
    tools,
    div(
      "compose",
      files,
      ib("Attach", "clip", () => files.click()),
      inputText,
      mic,
      send,
    ),
  );
  feed();
}
function feed() {
  const panel = $("feed");
  if (!panel || !peer) return;
  subtitle();
  const atEnd = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 130;
  const items = c.state.messages.filter(
    (m) => m.peer === did() && (!m.disappear || m.expires > S.clock()),
  );
  panel.replaceChildren();
  if (!items.length)
    panel.append(
      empty(
        "Say hello",
        "Private messages use device keys. This pilot is for test data only.",
      ),
    );
  for (const m of items.slice(-150)) {
    const b = btn("", () => messageMenu(m), "bubble" + (m.mine ? " mine" : ""));
    const parent = items.find((x) => x.id === m.reply);
    if (m.reply)
      b.append(
        el(
          "label",
          "",
          "↩ " + (parent?.text.slice(0, 55) || "Earlier message"),
        ),
      );
    if (m.forward) b.append(small("Forwarded · "));
    b.append(
      m.file ? "↧ " + m.text : m.text,
      small(
        clock(m.at) +
          (m.disappear ? " · timed" : "") +
          (m.mine ? " · " + m.status : ""),
      ),
    );
    b.setAttribute("aria-label", m.text);
    panel.append(b);
  }
  if (atEnd) panel.scrollTop = panel.scrollHeight;
  const tools = $("tools");
  tools.replaceChildren();
  if (reply)
    tools.append(
      btn(
        "↩ " + reply.text.slice(0, 24) + " ×",
        () => {
          reply = null;
          feed();
        },
        "active",
      ),
    );
  if (ttl < 604800)
    tools.append(btn("Timer " + ttl + "s", chatOptions, "active"));
  if (c.state.settings.local && items.length) {
    tools.append(
      btn(
        "Highlights",
        () =>
          modal(
            "Local highlights",
            el(
              "p",
              "",
              summary(items.filter((m) => !m.file).map((m) => m.text)),
            ),
          ),
        "bare",
        "star",
      ),
    );
    if (!items.at(-1).mine)
      for (const text of suggest(items.at(-1).text))
        tools.append(
          btn(
            text,
            () => {
              inputText.value = text;
              inputText.focus();
            },
            "active",
          ),
        );
  }
  clearTimeout(readTimer);
  if (
    c.profile.privacy.allow_read &&
    !waiting &&
    items.some((m) => !m.mine && !m.read)
  ) {
    const current = peer;
    readTimer = setTimeout(async () => {
      if (
        peer !== current ||
        sheet.open ||
        live.open ||
        panel.scrollHeight - panel.scrollTop - panel.clientHeight > 80
      )
        return;
      waiting = true;
      try {
        await c.read(current);
      } catch (e) {
        notice(e.message);
      } finally {
        waiting = false;
      }
    }, 500);
  }
}
async function safety() {
  const device = did();
  await c.pin(device, peer.id);
  const number = await S.fingerprint(c.state, c.state.device, device);
  const canvas = el("canvas");
  await QRCode.toCanvas(canvas, number, { width: 210, margin: 2 });
  const verify = async (comparison) => {
    if (comparison !== number)
      throw Error("Safety numbers do not match. Stop and verify the contact.");
    await c.change((s) => {
      s.verified[device] = true;
    });
    sheet.close();
    subtitle();
    notice("Identity marked as verified.");
  };
  const scan = input("Compare QR image", "file");
  scan.accept = "image/*";
  scan.capture = "environment";
  scan.onchange = async () => {
    try {
      const pic = await createImageBitmap(scan.files[0]);
      const ctx = el("canvas");
      const ratio = Math.min(1, 1000 / Math.max(pic.width, pic.height));
      ctx.width = pic.width * ratio;
      ctx.height = pic.height * ratio;
      const g = ctx.getContext("2d");
      g.drawImage(pic, 0, 0, ctx.width, ctx.height);
      pic.close();
      const code = jsQR(
        g.getImageData(0, 0, ctx.width, ctx.height).data,
        ctx.width,
        ctx.height,
      );
      if (!code) throw Error("No QR found. Try again.");
      await verify(code.data);
    } catch (e) {
      notice(e.message);
    }
  };
  modal(
    "Safety number",
    note(
      "Compare all digits with " +
        peer.display_name +
        " in person or on a trusted channel.",
    ),
    canvas,
    el("code", "", number.match(/.{1,5}/g).join(" ")),
    field("Scan the other person’s QR code", scan),
    primary("I compared all digits and they match", () => verify(number)),
  );
}
function chatOptions() {
  const timer = el("select");
  for (const [t, v] of [
    ["Off", 604800],
    ["One minute", 60],
    ["One hour", 3600],
    ["One day", 86400],
  ])
    timer.add(new Option(t, v));
  timer.value = ttl;
  timer.onchange = () => {
    ttl = Number(timer.value);
    feed();
  };
  const reason = el("select");
  for (const opt of ["spam", "abuse", "impersonation", "other"])
    reason.add(new Option(opt, opt));
  modal(
    "Chat controls",
    btn("Verify safety number", safety, "wide", "shield"),
    field("Disappear after sending · this chat view", timer),
    note("Copies and screenshots may remain."),
    field("Report reason", reason),
    btn(
      "Send report without messages",
      async () => {
        await c.http("/v1/reports", "POST", {
          peer_id: peer.id,
          reason: reason.value,
        });
        sheet.close();
        notice("Report recorded");
      },
      "wide",
    ),
    btn(
      "Block this person",
      async () => {
        const blocked = peer;
        await c.http("/v1/me/blocks/" + blocked.id, "PUT");
        await c.change((s) => {
          s.outbox = s.outbox.filter((p) => p.target !== blocked.devices[0].id);
        });
        if (rtc.call && rtc.peer.id === blocked.id) await rtc.stop("ended");
        await c.contacts();
        sheet.close();
        go("Chats");
      },
      "danger wide",
    ),
  );
}
function messageMenu(m) {
  const actions = [];
  if (m.file)
    actions.push(
      primary("Decrypt attachment", async () => {
        const blob = await openFile(c, m.file);
        objectUrl = URL.createObjectURL(blob);
        const link = el("a", "link", "Save file");
        link.href = objectUrl;
        link.download = m.text.replace(/[^\p{L}\p{N} ._-]/gu, "_");
        const view = blob.type.startsWith("image")
          ? el("img")
          : blob.type.startsWith("audio")
            ? el("audio")
            : null;
        if (view) {
          view.src = objectUrl;
          view.controls = true;
        }
        modal(m.text, view || note("Save only files you trust."), link);
      }),
    );
  actions.push(
    btn(
      "Reply",
      () => {
        reply = m;
        sheet.close();
        feed();
        inputText.focus();
      },
      "wide",
    ),
  );
  if (!m.file) {
    if (!m.disappear)
      actions.push(
        btn(
          "Forward",
          () =>
            modal(
              "Forward to",
              ...c.people.map((p) =>
                person(p, async () => {
                  await c.send(p, {
                    type: "text",
                    text: m.text,
                    forward: true,
                  });
                  sheet.close();
                  openChat(p);
                }),
              ),
            ),
          "wide",
        ),
      );
    if (c.state.settings.local)
      actions.push(
        btn("Translate on this device", () => translate(m.text), "wide"),
      );
  }
  actions.push(
    btn(
      "Delete for me",
      async () => {
        await c.change((s) => {
          s.messages = s.messages.filter(
            (x) => x.peer !== m.peer || x.mine !== m.mine || x.id !== m.id,
          );
          if (m.mine) s.outbox = s.outbox.filter((w) => w.cid !== m.id);
        });
        sheet.close();
        feed();
      },
      "wide danger",
    ),
  );
  if (m.mine)
    actions.push(
      btn(
        "Delete for everyone",
        async () => {
          if (m.file)
            await c.http("/v1/blobs/" + m.file.id, "DELETE").catch(() => {});
          await c.send(peer, { type: "delete", ref: m.id });
          sheet.close();
        },
        "wide danger",
      ),
    );
  modal("Message", ...actions);
}
function translate(text) {
  const out = el("p");
  const buttons = ["en", "hi", "bn"].map((lang, i) =>
    btn(["English", "हिन्दी", "বাংলা"][i], async () => {
      const from = language(text);
      if (lang === from) {
        out.textContent = text;
        return;
      }
      const built = phrase(text, lang);
      if (built) {
        out.textContent = built;
        return;
      }
      if (!Capacitor.isNativePlatform())
        throw Error(
          "This phrase is outside the browser phrasebook. Longer translations require the Android model.",
        );
      out.textContent = "Preparing the local model…";
      const data = await registerPlugin("LocalTranslate").translate({
        from,
        to: lang,
        text,
      });
      out.textContent = data.text + " · Translated by Google";
    }),
  );
  modal(
    "Translate locally",
    note(
      "Common phrases work offline. Android can download additional language models over Wi-Fi. No chat text is sent for translation.",
    ),
    bar(...buttons),
    out,
  );
}
function prefs(page) {
  page.id = "preferences";
  const badge = el("select");
  badge.add(new Option("Initial", "initial"));
  for (const [id, symbol] of Object.entries(emblems))
    badge.add(new Option(symbol + " " + id, id));
  badge.value = c.profile.profile.avatar;
  const prof = c.profile.profile,
    name = input("Display name", "text", prof.display_name),
    about = input("About", "text", prof.about);
  page.append(
    head("Profile"),
    note(c.state.phone),
    field("Display name", name),
    field("About", about),
    field("Avatar", badge),
    primary("Save profile", async () => {
      await changeProfile({
        display_name: name.value,
        about: about.value,
        avatar: badge.value,
      });
      notice("Saved");
    }),
    el("hr"),
    head("Privacy"),
  );
  page.append(
    toggle("Find me by number", c.profile.privacy.discoverable, discoverable),
    note(
      "People with your number can view your profile and start a chat. Existing chats remain when disabled.",
    ),
  );
  for (const [k, label] of [
    ["allow_typing", "Typing indicator"],
    ["allow_read", "Read receipts"],
    ["allow_presence", "Online status"],
  ])
    page.append(
      toggle(label, c.profile.privacy[k], (v) =>
        changeProfile({ privacy: { [k]: v } }),
      ),
    );
  page.append(
    btn(
      "Blocked contacts",
      async () => {
        const { peer_ids } = await c.http("/v1/me/blocks");
        modal(
          "Blocked contacts",
          ...(peer_ids.length
            ? peer_ids.map((id) =>
                btn(
                  "Unblock " + id.slice(0, 8),
                  async () => {
                    await c.http("/v1/me/blocks/" + id, "DELETE");
                    await c.contacts();
                    sheet.close();
                  },
                  "wide",
                ),
              )
            : [note("No blocked contacts")]),
        );
      },
      "wide",
    ),
    el("hr"),
    head("Device"),
  );
  const setting = (k, v) =>
    c.change((s) => {
      s.settings[k] = v;
    });
  page.append(
    toggle("Dark theme", dark(), (v) => {
      localStorage.theme = v ? "dark" : "light";
      theme();
    }),
    toggle(
      "Local reply suggestions and summaries",
      c.state.settings.local,
      (v) => setting("local", v),
    ),
    note(
      "Uses recent messages on this device. Also enables the translation menu.",
    ),
    toggle("Relay-only calls", c.state.settings.relay, async (v) => {
      if (v && !c.features.turn) throw Error("No TURN relay configured.");
      await setting("relay", v);
    }),
    note("Direct calls can reveal your network address to the other person."),
    toggle("Android wake notifications", c.state.settings.push, async (v) => {
      if (!v) {
        if (pushHandle) await pushHandle.remove();
        await c.http("/v1/me/push", "DELETE");
        await setting("push", false);
        if (Capacitor.isNativePlatform()) await PushNotifications.unregister();
        return;
      }
      if (!c.features.push || !Capacitor.isNativePlatform())
        throw Error("Requires an Android build with FCM configured.");
      if ((await PushNotifications.requestPermissions()).receive !== "granted")
        throw Error("Permission denied");
      if (pushHandle) await pushHandle.remove();
      pushHandle = await PushNotifications.addListener(
        "registration",
        async (token) => {
          try {
            await c.http("/v1/me/push", "PUT", { fcm_token: token.value });
            await setting("push", true);
          } catch (e) {
            notice(e.message);
          }
        },
      );
      await PushNotifications.register();
    }),
    note("Firebase receives a device token and a generic sync wake."),
    btn("Export encrypted history", exportHistory, "wide"),
    btn("Read an encrypted backup", readBackup, "wide"),
    btn("Lock this device", () => location.reload(), "wide"),
    btn(
      "Sign out",
      async () => {
        await c.http("/v1/auth/logout", "POST");
        if (c.state.settings.push && Capacitor.isNativePlatform())
          await PushNotifications.unregister().catch(() => {});
        await c.change((s) => {
          delete s.auth;
          s.settings.push = false;
        });
        location.reload();
      },
      "wide",
    ),
    btn("Delete account", removeAccount, "danger wide"),
  );
}
function exportHistory() {
  const backup = S.backup(c.state);
  objectUrl = URL.createObjectURL(
    new Blob([backup.data], { type: "application/octet-stream" }),
  );
  const link = el("a", "link primary wide", "Download backup");
  link.href = objectUrl;
  link.download = "holychat.hcb";
  modal(
    "Save your recovery key",
    note(
      "Keep the key separate from this download. Export includes regular text history only. Disappearing messages, files and session keys are excluded.",
    ),
    el("code", "", backup.recovery),
    link,
  );
}
function readBackup() {
  const file = input("Backup", "file"),
    key = input("Recovery key", "password");
  modal(
    "Read history",
    field("Encrypted backup", file),
    field("Recovery key", key),
    primary("Decrypt locally", async () => {
      if (!file.files[0] || file.files[0].size > 15000000)
        throw Error("Choose a backup up to 15 MB.");
      const history = S.restore(
        new Uint8Array(await file.files[0].arrayBuffer()),
        key.value.trim(),
      );
      modal(
        "Read-only history",
        note("This view cannot resume old sessions."),
        ...history.map((m) =>
          el("p", "", (m.mine ? "You · " : "Received · ") + m.text),
        ),
      );
    }),
  );
}
function removeAccount() {
  modal(
    "Delete your account?",
    note(
      "Access stops immediately. Server cleanup is permanent. Downloaded copies on other devices remain.",
    ),
    btn(
      "Request deletion code",
      async () => {
        await c.otp(c.state.phone, "delete_account");
        const code = input("Deletion code");
        modal(
          "Confirm deletion",
          note(
            "Run python -m holychat codes. Match " + c.challenge.slice(0, 6),
          ),
          field("Deletion code", code),
          btn(
            "Permanently delete account",
            async () => {
              const token = await c.verify(code.value);
              await c.http(
                "/v1/me",
                "DELETE",
                { deletion_confirmation: "DELETE" },
                true,
                { "X-Step-Up": token },
              );
              c.socket?.disconnect();
              clearInterval(c.timer);
              if (c.state.settings.push && Capacitor.isNativePlatform())
                await PushNotifications.unregister().catch(() => {});
              await new Promise((ok, fail) => {
                const op = indexedDB.deleteDatabase("holychat-v1");
                op.onsuccess = ok;
                op.onerror = () =>
                  fail(
                    Error(
                      "Server deletion queued. Clear site data on this device.",
                    ),
                  );
                op.onblocked = () =>
                  notice("Close other tabs to clear the local vault.");
              });
              location.reload();
            },
            "wide danger",
          ),
        );
      },
      "wide danger",
    ),
  );
}
function aiPage(page) {
  page.id = "compose-ai";
  const answer = el("p");
  const box = el("textarea");
  box.rows = 4;
  box.maxLength = 1200;
  const send = primary("Send to HolyChat AI", async () => {
    if (!cloud || !box.value.trim())
      throw Error("Enable cloud chat and enter a message.");
    const r = await c.http("/v1/ai/messages", "POST", {
      text: box.value.trim(),
      notice_version: "openai-v1",
    });
    answer.textContent = r.reply;
    box.value = "";
  });
  send.disabled = !cloud || !c.features.ai;
  page.append(
    div("sign ai", icon("star")),
    head("HolyChat AI"),
    div("warn", "Not end-to-end encrypted"),
    note(
      "Only the text typed here goes to the HolyChat server and OpenAI. No chat history is attached. Provider security retention may apply. This separate session shows one response at a time.",
    ),
    toggle("I agree to send this text to OpenAI", cloud, async (v) => {
      if (v && !c.features.ai)
        throw Error("Cloud AI is disabled on this server.");
      await c.http("/v1/me/consents/ai_remote", "PUT", {
        granted: v,
        notice_version: "openai-v1",
      });
      cloud = v;
      send.disabled = !v;
      box.disabled = !v;
    }),
    field("Separate AI message", box),
    send,
    answer,
  );
  box.disabled = !cloud || !c.features.ai;
  if (!c.features.ai)
    page.append(
      note("Cloud AI is off. Local tools are available under Privacy."),
    );
}
function callView() {
  if (!rtc?.call) {
    live.close();
    $("remote").srcObject = null;
    $("self").srcObject = null;
    return;
  }
  if (!live.open) live.showModal();
  const ring = rtc.call.state === "ringing";
  $("callInfo").replaceChildren(
    head(rtc.peer.display_name),
    note(
      ring
        ? rtc.outgoing
          ? "Ringing…"
          : "Incoming " + (rtc.video ? "video" : "voice") + " call"
        : rtc.pc?.connectionState || "Connecting…",
    ),
  );
  $("remote").srcObject = rtc.remote;
  $("self").srcObject = rtc.local;
  $("self").hidden = !rtc.video;
  const controls = $("controls");
  controls.replaceChildren();
  if (ring && !rtc.outgoing)
    controls.append(
      btn("Accept", () => rtc.act("accept"), "primary"),
      btn("Decline", () => rtc.act("decline"), "danger"),
    );
  else {
    if (!ring) {
      controls.append(
        btn(rtc.local?.getAudioTracks()[0]?.enabled ? "Mute" : "Unmute", () =>
          rtc.mute(),
        ),
        btn("Audio output", () => rtc.speaker($("remote"))),
      );
      if (rtc.video)
        controls.append(btn("Switch camera", () => rtc.switchCamera()));
      controls.append(btn("Play audio", () => $("remote").play()));
    }
    controls.append(btn("Hang up", () => rtc.act("end"), "danger"));
  }
}
live.oncancel = (e) => e.preventDefault();
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && rtc) {
    c.tick();
    feed();
  }
});
if (Capacitor.isNativePlatform())
  PushNotifications.addListener("pushNotificationReceived", () => {
    if (rtc) c.sync();
  });
if (navigator.locks)
  navigator.locks.request(
    "holychat-owner",
    { ifAvailable: true },
    async (lock) => {
      if (!lock) {
        intro(
          head("Already open"),
          note("Close HolyChat in your other tab, then reload this one."),
          primary("Reload", () => location.reload()),
        );
        return;
      }
      await login();
      await new Promise(() => {});
    },
  );
else
  intro(
    head("Browser update required"),
    note("This client needs Web Locks and a secure browser context."),
  );
