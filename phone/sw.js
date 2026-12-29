// Shows the notifications, and keeps the empty page (never the helper's status) so the app opens without the desktop.
'use strict';
const SHELL = 'shell-10', FILES = ['/', '/app.js', '/style.css', '/icon-192.png'];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(FILES)));
});
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL).map(k => caches.delete(k)))).then(() => self.clients.claim())));

self.addEventListener('fetch', e => {
  const path = new URL(e.request.url).pathname;
  if (e.request.method !== 'GET' || !FILES.includes(path)) return;
  e.respondWith((async () => {
    const kept = await caches.open(SHELL), stop = new AbortController(), t = setTimeout(() => stop.abort(), 4000);
    try {
      const r = await fetch(e.request.url, { cache: 'no-store', signal: stop.signal });
      if (r.ok) { await kept.put(path, r.clone()); return r; }
    } catch { /* the desktop can't be reached */ } finally { clearTimeout(t); }
    return await kept.match(path) || Response.error();
  })());
});

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch { /* shown as is */ }
  if (d.until && Date.now() / 1000 > d.until + 60) d = {};            // came late: it may be lockdown time by now
  e.waitUntil(self.registration.showNotification(d.title || 'Obelisk Helper', { body: d.body || 'Open the app when you have time.', icon: '/icon-192.png' }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then(all => all.length ? all[0].focus() : self.clients.openWindow('/')));
});
