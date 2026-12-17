import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
import { build } from "esbuild";
import { options } from "../options.mjs";
const test = await build({
  ...options,
  stdin: {
    contents:
      "import {Client} from './src/client.js'; import {Calls} from './src/rtc.js';import {attach, openFile} from './src/media.js';globalThis.services={Calls,attach,openFile};globalThis.c=new Client(()=>{},m=>globalThis.warn=m)",
    resolveDir: process.cwd(),
  },
  write: false,
});
const base = "http://127.0.0.1:5056";
const browser = await chromium.launch({
  executablePath: process.env.CHROME || "/usr/bin/chromium",
  args: [
    "--no-sandbox",
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    "--disable-dev-shm-usage",
    "--allow-loopback-in-peer-connection",
  ],
});
async function user(phone) {
  const p = await browser.newPage();
  p.on("pageerror", (e) => console.error(e.message));
  await p.route(base + "/pilot.js", (r) =>
    r.fulfill({
      contentType: "application/javascript",
      body: test.outputFiles[0].text,
    }),
  );
  await p.goto(base + "/pilot.html");
  await p.addScriptTag({ url: base + "/pilot.js" });
  await p
    .context()
    .grantPermissions(["camera", "microphone"], { origin: base });
  const cid = await p.evaluate(async (phone) => {
    await c.open("only for testing 123");
    await c.otp(phone);
    return c.challenge;
  }, phone);
  const otp = readFileSync(process.env.HC_HOME + "/outbox/" + cid, "utf8");
  await p.evaluate(async (code) => {
    await c.verify(code);
    await c.start();
    await c.http("/v1/me/consents/discovery", "PUT", {
      notice_version: "discovery-v1",
      granted: true,
    });
  }, otp);
  await p.waitForFunction(() => c.socket?.connected);
  return p;
}
try {
  const a = await user("+12025550170"),
    b = await user("+12025550171");
  await a.evaluate(async () => {
    await c.http("/v1/contacts/lookup", "POST", { phone_e164: "+12025550171" });
    await c.contacts();
    await c.send(c.people[0], { type: "text", text: "private canary 9401" });
  });
  await b.evaluate(() => c.sync());
  await b
    .waitForFunction(
      () => c.state.messages[0]?.text === "private canary 9401",
      null,
      { timeout: 8000 },
    )
    .catch(async (e) => {
      console.error(await b.evaluate(() => window.warn));
      throw e;
    });
  await a.evaluate(() => c.sync());
  await a.waitForFunction(
    () => c.state.messages[0]?.status === "delivered",
    null,
    { timeout: 8000 },
  );
  console.log(
    "PASS two Chromium profiles, server prekey claim, encrypted letter and receipt",
  );
  await b.evaluate(async () => {
    await c.http("/v1/contacts/lookup", "POST", { phone_e164: "+12025550170" });
    c.profile = await c.http("/v1/me", "PATCH", {
      privacy: { allow_read: true },
    });
  });
  await a.evaluate(async () => {
    c.profile = await c.http("/v1/me", "PATCH", {
      privacy: { allow_read: true },
    });
  });
  await b.evaluate(() => c.read(c.people[0]));
  await a.waitForFunction(() => c.state.messages[0].status === "read");
  console.log("PASS encrypted mutual read receipt");
  await a.context().setOffline(true);
  await a.evaluate(async () => {
    c.socket.disconnect();
    await c.send(c.people[0], { type: "text", text: "retry after offline" });
    if (!c.state.outbox.length) throw Error("No queued ciphertext");
  });
  await a.context().setOffline(false);
  await a.evaluate(() => c.connect());
  await b.waitForFunction(() =>
    c.state.messages.some((m) => m.text === "retry after offline"),
  );
  console.log("PASS offline queue and reconnect");
  await a.evaluate(() =>
    services.attach(
      c,
      c.people[0],
      new File(["voice bytes"], "secret-note.txt"),
      600,
    ),
  );
  await b.waitForFunction(() => c.state.messages.some((m) => m.file));
  if (
    (await b.evaluate(
      async () =>
        await (
          await services.openFile(c, c.state.messages.find((m) => m.file).file)
        ).text(),
    )) !== "voice bytes"
  )
    throw Error("File mismatch");
  console.log("PASS browser file round trip");
  await a.evaluate(() =>
    c.send(c.people[0], { type: "delete", ref: c.state.messages[0].id }),
  );
  await b.waitForFunction(
    () => !c.state.messages.some((m) => m.text === "private canary 9401"),
  );
  console.log("PASS encrypted deletion request");
  for (const p of [a, b])
    await p.evaluate(() => {
      globalThis.rtc = new services.Calls(
        c,
        () => {},
        (m) => (globalThis.warn = m),
      );
    });
  await a.evaluate(() => rtc.start(c.people[0], true));
  await b.waitForFunction(() => rtc.call?.state === "ringing", null, {
    timeout: 8000,
  });
  await b.evaluate(() => rtc.act("accept"));
  for (const p of [a, b])
    await p
      .waitForFunction(
        () =>
          rtc.pc?.connectionState === "connected" &&
          rtc.remote.getTracks().length === 2,
        null,
        { timeout: 18000 },
      )
      .catch(async (e) => {
        for (const q of [a, b])
          console.log(
            await q.evaluate(() => [
              window.warn,
              rtc.pc?.connectionState,
              rtc.pc?.signalingState,
              rtc.call?.state,
              rtc.pc?.iceGatheringState,
              rtc.pc?.localDescription?.sdp.match(/a=candidate/g)?.length,
              rtc.remote?.getTracks().length,
            ]),
          );
        throw e;
      });
  await a.evaluate(() => rtc.act("end"));
  await b.waitForFunction(() => !rtc.call);
  console.log(
    "PASS direct WebRTC audio/video tracks, encrypted signaling, hangup",
  );
} finally {
  await browser.close();
}
