// 不快取程式（每次都拿最新）；只在完全沒網路時顯示提示頁
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => new Response('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><body style="margin:0;background:#0e1116;color:#e8ecf2;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center"><div><h2>沒有網路</h2><p style="color:#8994a4">PlateCut 第一次要連網路下載計算核心</p><button onclick="location.reload()" style="padding:12px 24px;border:0;border-radius:10px;background:#e51e63;color:#fff;font-size:16px">重試</button></div>', { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
