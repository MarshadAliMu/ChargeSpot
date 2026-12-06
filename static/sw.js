/* ChargeSpot service worker: lets the phone install the site like an app,
   and opens the right page when a reminder notification is tapped.
   Pages always come from the server (fresh data). Only when there is no internet,
   a small "You are offline" page is shown instead of the browser's error page. */
var CACHE = "chargespot-v2";
var SAVED = ["/offline", "/static/style.css", "/static/logo.svg", "/static/icon-192.png"];

// 1. When the app is installed: keep a copy of the offline page and its design
self.addEventListener("install", function (event) {
  event.waitUntil(caches.open(CACHE).then(function (cache) { return cache.addAll(SAVED); }));
  self.skipWaiting();
});

// 2. Remove copies made by older versions of this file
self.addEventListener("activate", function (event) {
  event.waitUntil(caches.keys().then(function (names) {
    return Promise.all(names.filter(function (name) { return name !== CACHE; })
      .map(function (name) { return caches.delete(name); }));
  }));
  self.clients.claim();
});

// 3. Ask the server first; use the saved copy only when the network fails
self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== self.location.origin) {
    return;  // forms and other websites are not touched
  }
  event.respondWith(fetch(request).catch(function () {
    if (request.mode === "navigate") {
      return caches.match("/offline");
    }
    return caches.match(request).then(function (saved) { return saved || Response.error(); });
  }));
});

// 4. A reminder notification was tapped: open its reservation page
self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  var url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(self.clients.matchAll({ type: "window" }).then(function (windows) {
    if (windows.length) {
      return windows[0].focus().then(function (page) { return page.navigate(url); })
        .catch(function () { return self.clients.openWindow(url); });
    }
    return self.clients.openWindow(url);
  }));
});
