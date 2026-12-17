const version = "holychat-shell-1";
const assets = [
  "/",
  "/app.css",
  "/app.js",
  "/mark.svg",
  "/manifest.webmanifest",
  "/icon192.png",
  "/icon512.png",
];
self.addEventListener("install", (e) =>
  e.waitUntil(caches.open(version).then((c) => c.addAll(assets))),
);
self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith("holychat-shell-") && k !== version)
            .map((k) => caches.delete(k)),
        ),
      ),
  ),
);
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (
    e.request.method !== "GET" ||
    url.origin !== location.origin ||
    !assets.includes(url.pathname) ||
    url.search
  )
    return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
