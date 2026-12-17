import sodium from "libsodium-wrappers-sumo";
import {
  KeyHelper as KH,
  SessionBuilder,
  SessionCipher,
  SignalProtocolAddress,
  FingerprintGenerator,
} from "@privacyresearch/libsignal-protocol-typescript";
export const ready = sodium.ready;
export const clock = () => Math.floor(Date.now() / 1000);
export const id = () => crypto.randomUUID().replaceAll("-", "");
export const utf = (s) => new TextEncoder().encode(s);
export const decode = (b) => new TextDecoder("utf8", { fatal: true }).decode(b);
export function b64(ab) {
  const a = new Uint8Array(ab);
  let text = "";
  for (let n = 0; n < a.length; n += 8192)
    text += String.fromCharCode(...a.subarray(n, n + 8192));
  return btoa(text);
}
export const bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
export const key = () => sodium.crypto_secretbox_keygen();
export function pack(data, k) {
  const nonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const sealed = sodium.crypto_secretbox_easy(data, nonce, k);
  const out = new Uint8Array(nonce.length + sealed.length);
  out.set(nonce);
  out.set(sealed, nonce.length);
  return out;
}
export function unpack(data, k) {
  const n = sodium.crypto_secretbox_NONCEBYTES;
  return sodium.crypto_secretbox_open_easy(
    data.subarray(n),
    data.subarray(0, n),
    k,
  );
}
export function unlockKey(password, salt) {
  if (password.length < 12)
    throw Error("Use at least 12 characters for the local passphrase.");
  return sodium.crypto_pwhash(
    32,
    password,
    salt,
    3,
    33554432,
    sodium.crypto_pwhash_ALG_ARGON2ID13,
  );
}
export function backup(state) {
  const recovery = key();
  const history = state.messages.filter(
    (m) => !m.disappear && !m.file && m.type === "text",
  );
  return {
    recovery: b64(recovery),
    data: pack(utf(JSON.stringify({ version: 1, history })), recovery),
  };
}
export function restore(data, recovery) {
  const doc = JSON.parse(decode(unpack(data, bytes(recovery))));
  if (doc.version !== 1 || !Array.isArray(doc.history))
    throw Error("Invalid backup");
  return doc.history
    .filter((m) => typeof m.text === "string")
    .map((m) => ({ text: m.text, at: m.at, mine: !!m.mine }));
}
const raw = (k) => ({
  pubKey: bytes(k.pub).buffer,
  privKey: bytes(k.priv).buffer,
});
const encode = (k) => ({ pub: b64(k.pubKey), priv: b64(k.privKey) });
export async function fresh() {
  await ready;
  const pair = await KH.generateIdentityKeyPair();
  const state = {
    identity: encode(pair),
    registration: KH.generateRegistrationId(),
    signed: {},
    pre: {},
    next: 1,
    sessions: {},
    pins: {},
    verified: {},
    messages: [],
    seen: {},
    outbox: [],
    calls: [],
    archive: [],
    dead: {},
    settings: {},
  };
  return state;
}
export async function bundle(s, amount = 12) {
  const t = clock();
  if (!s.current || s.signed[s.current].at < t - 21 * 86400) {
    const k = await KH.generateSignedPreKey(raw(s.identity), s.next++);
    s.current = k.keyId;
    s.signed[k.keyId] = { ...encode(k.keyPair), sig: b64(k.signature), at: t };
  }
  for (const group of [s.signed, s.pre])
    for (const [i, k] of Object.entries(group))
      if (k.at < t - 38 * 86400) delete group[i];
  const sig = s.signed[s.current],
    one_time = [];
  for (let i = 0; i < amount; i++) {
    const k = await KH.generatePreKey(s.next++);
    s.pre[k.keyId] = { ...encode(k.keyPair), at: t };
    one_time.push({ id: k.keyId, key: b64(k.keyPair.pubKey) });
  }
  return {
    identity: s.identity.pub,
    registration: s.registration,
    signed: { id: s.current, key: sig.pub, signature: sig.sig },
    one_time,
  };
}
export function pin(s, peer, identity) {
  if (s.pins[peer] && s.pins[peer] !== identity)
    throw Error(
      "Identity changed. Sending paused. Verify this device in person.",
    );
  s.pins[peer] = identity;
}
function store(s, peer) {
  // Synchronous trust check supports the library's synchronous receive path too.
  const trust = (address, k) => {
    if (address.split(".")[0] !== peer || s.pins[peer] !== b64(k))
      throw Error("Identity changed. Session blocked.");
    return true;
  };
  return {
    getIdentityKeyPair: async () => raw(s.identity),
    getLocalRegistrationId: async () => s.registration,
    isTrustedIdentity: trust,
    saveIdentity: (a, k) => {
      trust(a, k);
      return Promise.resolve(false);
    },
    loadPreKey: async (n) => s.pre[n] && raw(s.pre[n]),
    loadSignedPreKey: async (n) => s.signed[n] && raw(s.signed[n]),
    removePreKey: async (n) => {
      delete s.pre[n];
    },
    loadSession: async (address) => s.sessions[address],
    storeSession: async (address, value) => {
      s.sessions[address] = value;
    },
  };
}
const address = (peer) => new SignalProtocolAddress(peer, 1);
export async function fingerprint(s, me, peer) {
  return new FingerprintGenerator(5200).createFor(
    me,
    bytes(s.identity.pub).buffer,
    peer,
    bytes(s.pins[peer]).buffer,
  );
}
export async function encrypt(s, me, target, payload, claim, ttl = 604800) {
  const db = store(s, target),
    to = address(target),
    cipher = new SessionCipher(db, to);
  if (!(await cipher.hasOpenSession())) {
    const b = await claim();
    pin(s, target, b.identity);
    await new SessionBuilder(db, to).processPreKey({
      registrationId: b.registration,
      identityKey: bytes(b.identity).buffer,
      signedPreKey: {
        keyId: b.signed.id,
        publicKey: bytes(b.signed.key).buffer,
        signature: bytes(b.signed.signature).buffer,
      },
      preKey: { keyId: b.one_time.id, publicKey: bytes(b.one_time.key).buffer },
    });
  }
  const cid = id(),
    expires = clock() + ttl;
  const msg = await cipher.encrypt(
    utf(JSON.stringify({ cid, from: me, to: target, expires, payload })).buffer,
  );
  return { target, cid, expires, flavor: msg.type, body: btoa(msg.body) };
}
export async function decrypt(s, me, packet) {
  const peer = packet.sender;
  const cipher = new SessionCipher(store(s, peer), address(peer));
  const ab = bytes(packet.body).buffer;
  const plain =
    packet.flavor === 3
      ? await cipher.decryptPreKeyWhisperMessage(ab)
      : await cipher.decryptWhisperMessage(ab);
  const d = JSON.parse(decode(plain));
  if (
    d.from !== peer ||
    d.to !== me ||
    d.cid !== packet.cid ||
    d.expires !== packet.expires ||
    d.expires <= clock()
  )
    throw Error("Envelope mismatch");
  return d.payload;
}
