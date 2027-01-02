/* Think Tank service worker: offline shell only.
   Never caches API responses, admin pages, or authenticated account pages. */
"use strict";

var CACHE = "think-tank-shell-v4";
var SHELL = [
  "/",
  "/index.html",
  "/offline.html",
  "/topics",
  "/learnwise-ui.css",
  "/scaling.css",
  "/scaling.js",
  "/manifest.webmanifest",
  "/favicon.png",
  "/assets/think-tank-logo.png",
  "/og-image.svg"
];
var NEVER_CACHE = ["/api/", "/admin", "/account", "/guardian", "/assessment", "/lesson"];

function neverCache(pathname) {
  return NEVER_CACHE.some(function (prefix) { return pathname.indexOf(prefix) === 0; });
}

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE)
      .then(function (cache) { return cache.addAll(SHELL); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (key) {
        return key === CACHE ? null : caches.delete(key);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  var url = new URL(request.url);
  if (url.origin !== self.location.origin || neverCache(url.pathname)) return;

  if (request.mode === "navigate") {
    // Network first so pages stay fresh; fall back to cache, then offline page.
    event.respondWith(
      fetch(request).then(function (response) {
        if (response.ok && !neverCache(url.pathname)) {
          var copy = response.clone();
          caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
        }
        return response;
      }).catch(function () {
        return caches.match(request).then(function (cached) {
          return cached || caches.match("/offline.html");
        });
      })
    );
    return;
  }

  // Static assets: cache first, refresh in the background.
  event.respondWith(
    caches.match(request).then(function (cached) {
      var network = fetch(request).then(function (response) {
        if (response.ok) {
          var copy = response.clone();
          caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
        }
        return response;
      }).catch(function () { return cached; });
      return cached || network;
    })
  );
});
