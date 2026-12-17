import * as S from "./secure";
function ok(v) {
  if (!v) throw Error("Unexpected result");
}
async function reject(f) {
  try {
    await f();
  } catch {
    return;
  }
  throw Error("Expected rejection");
}
globalThis.checks = (async () => {
  const a = await S.fresh(),
    b = await S.fresh(),
    x = S.id(),
    y = S.id();
  const bundle = await S.bundle(b, 1);
  bundle.one_time = bundle.one_time[0];
  S.pin(a, y, b.identity.pub);
  S.pin(b, x, a.identity.pub);
  const bad = structuredClone(bundle);
  bad.signed.signature = S.b64(new Uint8Array(64));
  await reject(() => S.encrypt(structuredClone(a), x, y, {}, () => bad));
  const msg = await S.encrypt(
    a,
    x,
    y,
    { text: "private sample" },
    () => bundle,
  );
  const packet = { ...msg, sender: x };
  const altered = S.bytes(msg.body);
  altered[altered.length - 1] ^= 1;
  await reject(() =>
    S.decrypt(structuredClone(b), y, { ...packet, body: S.b64(altered) }),
  );
  const wrong = structuredClone(b);
  wrong.pins[x] = b.identity.pub;
  await reject(() => S.decrypt(wrong, y, packet));
  ok((await S.decrypt(b, y, packet)).text === "private sample");
  await reject(() => S.decrypt(structuredClone(b), y, packet));
  const reply = await S.encrypt(b, y, x, { text: "response" });
  ok((await S.decrypt(a, x, { ...reply, sender: y })).text === "response");
  ok((await S.fingerprint(a, x, y)) === (await S.fingerprint(b, y, x)));
  await reject(() => S.pin(a, y, a.identity.pub));
  a.messages = [
    { type: "text", text: "history" },
    { type: "text", text: "temporary", disappear: true },
  ];
  const k = S.key(),
    f = S.pack(S.utf("file"), k);
  ok(S.decode(S.unpack(f, k)) === "file");
  f[30] ^= 1;
  await reject(() => S.unpack(f, k));
  const backup = S.backup(a);
  ok(S.restore(backup.data, backup.recovery).length === 1);
  await reject(() => S.restore(backup.data, S.b64(S.key())));
})();
import { phrase, summary, suggest } from "./local";
ok(phrase("Hello!", "bn") === "নমস্কার");
ok(phrase("নমস্কার", "hi") === "नमस्ते");
ok(suggest("कैसे हो?")[0] === "हाँ");
ok(summary(["Hi", "Tomorrow at 5", "Hi"]).includes("Tomorrow at 5"));
