const CACHE_NAME = 'splash-rc-v10'; 
const ASSETS_TO_CACHE = [
    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css',
    'https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css',
    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js',
];


self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache => {
            return Promise.all(
                ASSETS_TO_CACHE.map(url => {
                    return fetch(url).then(response => {
                        if (!response.ok) throw new TypeError('Falha ao baixar ' + url);
                        return cache.put(url, response);
                    }).catch(err => console.warn('Arquivo ignorado no cache offline:', url));
                })
            );
        }).then(() => self.skipWaiting())
    );
});


self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys().then(keys =>
            Promise.all(keys
                .filter(key => key !== CACHE_NAME)
                .map(key => caches.delete(key))
            )
        ).then(() => self.clients.claim())
    );
});


self.addEventListener('fetch', event => {
    const bypassRoutes = ['/login', '/logout', '/admin', '/password_reset', '/reset', '/api/', '/sindico/', '/morador/', '/portaria/', '/pwa/manifest/', '/manifest/', 'manifest.json'];
    if (bypassRoutes.some(route => event.request.url.includes(route))) {
        event.respondWith(fetch(event.request)); 
        return;
    }

    if (event.request.method !== 'GET') return;

    event.respondWith(
        fetch(event.request)
            .then(response => {
                const clone = response.clone();
                caches.open(CACHE_NAME).then(cache => cache.put(event.request, clone));
                return response;
            })
            .catch(() => caches.match(event.request))
    );
});


self.addEventListener('push', event => {
    let data = {};
    try {
        if (event.data) {
            data = event.data.json();
        }
    } catch (e) {
        data = { titulo: 'Notificação', mensagem: event.data.text() };
    }

    const titulo = data.titulo || data.title || "KS Tech - Condomínio";
    const mensagem = data.mensagem || data.body || "Você tem um novo aviso no painel.";
    const url = data.link || data.url || "/";
    const icon = data.icon || "/static/img/icon-192.png";
    const options = {
        body: mensagem,
        icon: icon,
        badge: '/static/img/icon-192.png',
        vibrate: [200, 100, 200, 100, 200],
        data: { url: url }
    };
    if (data.tag) {
        options.tag = String(data.tag);
        options.renotify = true;
    }

    event.waitUntil(
        self.registration.showNotification(titulo, options)
    );
});


self.addEventListener('notificationclick', event => {
    event.notification.close();
    const rawUrl = (event.notification.data && event.notification.data.url) || '/';
    let targetUrl = self.location.origin + '/';
    try {
        const parsed = new URL(rawUrl, self.location.origin);
        if (parsed.origin === self.location.origin) {
            targetUrl = parsed.href;
        }
    } catch (e) {
        targetUrl = self.location.origin + '/';
    }

    event.waitUntil(
        clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async windowClients => {
            for (const client of windowClients) {
                if (client.url === targetUrl && 'focus' in client) {
                    return client.focus();
                }
            }
            for (const client of windowClients) {
                if (client.url && client.url.startsWith(self.location.origin) && 'focus' in client) {
                    if ('navigate' in client) {
                        try {
                            await client.navigate(targetUrl);
                            return client.focus();
                        } catch (e) {
                            if (clients.openWindow) {
                                return clients.openWindow(targetUrl);
                            }
                        }
                    }
                    return client.focus();
                }
            }
            if (clients.openWindow) {
                return clients.openWindow(targetUrl);
            }
        })
    );
});