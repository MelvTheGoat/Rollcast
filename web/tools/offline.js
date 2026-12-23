// Keeps a copy of the site, so the tool works without the internet after the first visit.
// It never sees a loan file: those are read inside the page.

const NAME = `rollcast-${__VERSION__}`;
const FILES = __FILES__;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(NAME).then((cache) => cache.addAll(FILES)));
});

self.addEventListener("activate", (event) => {
  const clean = async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith("rollcast-") && name !== NAME) await caches.delete(name);
    }
    await self.clients.claim();
  };
  event.waitUntil(clean());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET" || !request.url.startsWith(self.registration.scope)) return;
  const answer = async () => {
    const cache = await caches.open(NAME);
    if (request.mode === "navigate") {
      // The newest page if there is internet, and the saved copy if not.
      try {
        return await fetch(request);
      } catch {
        return (await cache.match(request, { ignoreVary: true })) ?? (await cache.match("./", { ignoreVary: true })) ?? Response.error();
      }
    }
    return (await cache.match(request, { ignoreVary: true })) ?? fetch(request);
  };
  event.respondWith(answer());
});
