// Keeps a copy of the site, so the tool works without the internet after the first visit.
// It never sees a loan file: those are read inside the page.

const NAME = `rollcast-${__VERSION__}`;
const FILES = __FILES__;

self.addEventListener("install", (event) => {
  event.waitUntil(save());
});

async function save() {
  const cache = await caches.open(NAME);
  const one = async (file) => {
    const answer = await fetch(file);
    if (!answer.ok) throw new Error(`${file}: ${answer.status}`);
    // Some hosts send "page.html" on to "page". A browser does not open a saved answer that was
    // sent on, so only its content is kept.
    await cache.put(file, new Response(await answer.blob(), { headers: answer.headers }));
  };
  await Promise.all(FILES.map(one));
}

/** The saved copy of a page, also if its address has no ".html" or has something after a "?". */
async function savedPage(cache, address) {
  const { origin, pathname } = new URL(address);
  for (const page of [pathname, `${pathname}.html`]) {
    const saved = await cache.match(origin + page, { ignoreVary: true });
    if (saved) return saved;
  }
  return (await cache.match("./", { ignoreVary: true })) ?? Response.error();
}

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
        return savedPage(cache, request.url);
      }
    }
    return (await cache.match(request, { ignoreVary: true })) ?? fetch(request);
  };
  event.respondWith(answer());
});
