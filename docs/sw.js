// 앱 껍데기(화면 틀·아이콘)만 저장해 두어 빠르게 열리게 함.
// 주가 데이터는 매번 새로 받아오므로 저장하지 않음.
const CACHE = "maemae-v3";
const FILES = ["./", "index.html", "manifest.webmanifest",
               "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)));
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;          // Streamlit 앱 요청은 건드리지 않음
  e.respondWith(                                        // 최신 우선, 안 되면 저장본
    fetch(e.request)
      .then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; })
      .catch(() => caches.match(e.request).then(r => r || caches.match("index.html")))
  );
});
