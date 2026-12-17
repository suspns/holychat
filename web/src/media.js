import { b64, bytes, key, pack, unpack, clock } from "./secure";
const maximum = 8388608;
export async function attach(client, peer, file, ttl, voice = false) {
  if (!file.size || file.size > maximum)
    throw Error("Choose a nonempty file up to 8 MiB.");
  const device = peer.devices[0].id;
  await client.pin(device, peer.id);
  const secret = key();
  const sealed = pack(new Uint8Array(await file.arrayBuffer()), secret);
  const upload = await client.http(
    "/v1/blobs/" + device + "/" + ttl,
    "POST",
    sealed,
  );
  const meta = {
    id: upload.id,
    expires: upload.expires,
    key: b64(secret),
    name: file.name.slice(0, 128),
    size: file.size,
    mime: file.type,
    voice,
  };
  await client.send(
    peer,
    { type: "media", file: meta, text: meta.name, disappear: ttl < 604800 },
    Math.max(1, upload.expires - clock()),
  );
}
export async function openFile(client, meta) {
  if (!/^[0-9a-f]{32}$/.test(meta.id) || meta.expires <= clock())
    throw Error("Attachment unavailable or expired.");
  const data = await client.http("/v1/blobs/" + meta.id);
  const raw = unpack(data, bytes(meta.key));
  if (raw.length !== meta.size) throw Error("Size mismatch");
  const mime = [
    "image/png",
    "image/jpeg",
    "image/webp",
    "audio/webm",
    "audio/mp4",
    "audio/ogg",
  ].includes(meta.mime)
    ? meta.mime
    : "application/octet-stream";
  return new Blob([raw], { type: mime });
}
export async function recordVoice(done) {
  if (!window.MediaRecorder)
    throw Error("Voice recording unavailable in this browser.");
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const chunks = [];
  let recorder;
  try {
    recorder = new MediaRecorder(stream);
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop());
    throw e;
  }
  recorder.ondataavailable = (e) => chunks.push(e.data);
  const stop = () => {
    if (recorder.state === "recording") recorder.stop();
  };
  const timeout = setTimeout(stop, 120000);
  recorder.onstop = () => {
    clearTimeout(timeout);
    stream.getTracks().forEach((t) => t.stop());
    const type = recorder.mimeType.split(";")[0];
    done(
      new File(chunks, "Voice note." + (type.split("/")[1] || "webm"), {
        type,
      }),
    );
  };
  recorder.start();
  return stop;
}
