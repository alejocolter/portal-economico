// Colter Económico: funciona sin conexión mostrando lo último que se vio.
// Páginas y datos: primero la red (para tener lo más nuevo) y, si no hay señal, la copia guardada.
// Estilos, scripts, fuentes e íconos: primero la copia guardada (cambian poco).
const VERSION = 'colter-__VERSION__';
const BASE = ['./', 'index.html', 'economia.html', 'finanzas.html', 'laboratorio.html', 'serie.html', 'lista.html', 'internacional.html', 'estilos.css', 'comun.js', 'manifest.webmanifest', 'iconos/icono-192.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(BASE)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const req = e.request; if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const estatico = /\.(css|js|png|woff2?|webmanifest)$/.test(url.pathname) || url.host.includes('fonts.') || url.host.includes('jsdelivr');
  if (estatico && !url.pathname.endsWith('comun.js')) {
    e.respondWith(caches.match(req).then(r => r || fetch(req).then(res => { const c = res.clone(); caches.open(VERSION).then(k => k.put(req, c)); return res; })));
  } else if (url.origin === location.origin) {
    e.respondWith(fetch(req).then(res => { const c = res.clone(); caches.open(VERSION).then(k => k.put(req, c)); return res; })
      .catch(() => caches.match(req, {ignoreSearch: url.pathname.endsWith('serie.html') || url.pathname.endsWith('laboratorio.html')})));
  }
});

// Avisos de las alertas de precio (los manda la función "alertas" de Supabase)
self.addEventListener('push', e => {
  let d = {}; try { d = e.data ? e.data.json() : {}; } catch (x) { d = {title: 'Colter Económico', body: e.data ? e.data.text() : ''}; }
  e.waitUntil(self.registration.showNotification(d.title || 'Colter Económico', {body: d.body || '', tag: d.tag, renotify: true,
    icon: 'iconos/icono-192.png', badge: 'iconos/icono-192.png', data: {url: d.url || 'cuenta.html#alertas'}}));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || 'cuenta.html#alertas', self.registration.scope).href;
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(cs => {
    const c = cs.find(x => x.url.startsWith(self.registration.scope)); if (c) { c.navigate(url); return c.focus(); } return clients.openWindow(url); }));
});
