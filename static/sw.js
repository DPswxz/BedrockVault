const ROOT = new URL(self.registration.scope);
const SHELL = new URL("static/index.html", ROOT).href;
const MINECOIN = new URL("static/minecoin.png", ROOT);
const SHELL_CACHE = "bedrockvault-shell-v1";
const IMAGE_CACHE = "bedrockvault-artwork-v1";
const MARKETPLACE_CDN = /^(?:content[12]\.prod\.catalog\.playfab\.com|xforgeassets\d+\.xboxlive\.com)$/;
const IMAGE_BUDGET = 64 * 1024 * 1024;
const MAX_IMAGE = 8 * 1024 * 1024;
const ARTWORK_FRESHNESS = 24 * 60 * 60 * 1000;
let shellRefresh;
let imageWrites = Promise.resolve();
let artworkSizes;
let artworkBytes = 0;

async function refreshShell() {
  if (!shellRefresh) {
    shellRefresh = (async () => {
      const response = await fetch(SHELL, { credentials: "omit", cache: "no-cache" });
      if (!response.ok) throw new Error("App shell unavailable");
      const html = await response.clone().text();
      const assets = [...html.matchAll(/\b(?:src|href)="(static\/(?:app\.js|i18n\.js|styles\.css)\?v=\d+)"/g)]
        .map(match => new Request(new URL(match[1], ROOT), { credentials: "omit" }));
      if (assets.length !== 3) throw new Error("App assets unavailable");
      assets.push(new Request(MINECOIN, { credentials: "omit" }));
      const cache = await caches.open(SHELL_CACHE);
      const missing = (await Promise.all(assets.map(async asset => await cache.match(asset) ? null : asset))).filter(Boolean);
      if (missing.length) await cache.addAll(missing);
      await cache.put(SHELL, response);
      const assetURLs = new Set(assets.map(asset => asset.url));
      const previousAssets = (await cache.keys()).filter(entry => entry.url !== SHELL && !assetURLs.has(entry.url));
      await Promise.all(previousAssets.slice(0, -2).map(entry => cache.delete(entry)));
    })().finally(() => { shellRefresh = null; });
  }
  return shellRefresh;
}

self.addEventListener("install", event => {
  event.waitUntil(refreshShell().then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(self.clients.claim());
});

function localCover(url) {
  const prefix = new URL("static/covers/", ROOT);
  return url.origin === prefix.origin && url.pathname.startsWith(prefix.pathname)
    && /^[a-f0-9]{32}\.webp$/.test(url.pathname.slice(prefix.pathname.length));
}

function remoteArtwork(url) {
  return url.protocol === "https:" && MARKETPLACE_CDN.test(url.host);
}

async function storeArtwork(url, response) {
  const contentType = response.headers.get("Content-Type");
  if (!response.ok || !contentType?.startsWith("image/")) return;
  if (Number(response.headers.get("Content-Length")) > MAX_IMAGE) return;
  const image = await response.blob();
  if (!image.size || image.size > MAX_IMAGE) return;

  const write = imageWrites.then(async () => {
    const cache = await caches.open(IMAGE_CACHE);
    if (!artworkSizes) {
      const keys = await cache.keys();
      const entries = await Promise.all(keys.map(async key => {
        const saved = await cache.match(key);
        return [key.url, Number(saved?.headers.get("X-Bedrock-Image-Bytes")) || 0];
      }));
      artworkSizes = new Map(entries);
      artworkBytes = entries.reduce((total, [, size]) => total + size, 0);
    }
    const existingSize = artworkSizes.get(url) || 0;
    for (const [oldest, size] of artworkSizes) {
      const count = artworkSizes.size + Number(!artworkSizes.has(url));
      if (artworkBytes - existingSize + image.size <= IMAGE_BUDGET && count <= 240) break;
      if (oldest === url) continue;
      await cache.delete(oldest);
      artworkSizes.delete(oldest);
      artworkBytes -= size;
    }
    await cache.put(url, new Response(image, { headers: {
      "Content-Type": contentType,
      "X-Bedrock-Image-Bytes": String(image.size),
      "X-Bedrock-Image-Saved": String(Date.now()),
    } }));
    artworkSizes.delete(url);
    artworkSizes.set(url, image.size);
    artworkBytes += image.size - existingSize;
  });
  imageWrites = write.catch(() => {});
  await imageWrites;
}

function fetchArtwork(url) {
  return fetch(new Request(url, {
    mode: remoteArtwork(new URL(url)) ? "cors" : "same-origin", credentials: "omit", redirect: "error",
  }));
}

async function serveArtwork(event, url) {
  const cache = await caches.open(IMAGE_CACHE);
  const saved = await cache.match(url.href);
  if (saved) {
    if (remoteArtwork(url) && Date.now() - Number(saved.headers.get("X-Bedrock-Image-Saved")) >= ARTWORK_FRESHNESS) {
      event.waitUntil(fetchArtwork(url.href).then(response => storeArtwork(url.href, response)).catch(() => {}));
    }
    return saved;
  }
  try {
    const response = await fetchArtwork(url.href);
    if (!response.ok) return fetch(event.request);
    event.waitUntil(storeArtwork(url.href, response.clone()).catch(() => {}));
    return response;
  } catch {
    return fetch(event.request);
  }
}

self.addEventListener("fetch", event => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (request.mode === "navigate" && url.origin === ROOT.origin && url.pathname === ROOT.pathname) {
    event.waitUntil(refreshShell().catch(() => {}));
    event.respondWith(caches.open(SHELL_CACHE).then(cache => cache.match(SHELL))
      .then(saved => saved || fetch(request)).catch(() => fetch(request)));
  } else if (request.destination === "image" && (localCover(url) || remoteArtwork(url))) {
    event.respondWith(serveArtwork(event, url).catch(() => fetch(request)));
  } else if (url.origin === ROOT.origin && (url.pathname === MINECOIN.pathname ||
    ["static/i18n.js", "static/app.js", "static/styles.css"].some(asset => url.pathname === new URL(asset, ROOT).pathname))) {
    event.respondWith(caches.open(SHELL_CACHE).then(cache => cache.match(request))
      .then(saved => saved || fetch(request)).catch(() => fetch(request)));
  }
});

self.addEventListener("message", event => {
  if (event.data?.type !== "bedrockvault-seen-artwork" || !Array.isArray(event.data.urls)) return;
  const urls = [...new Set(event.data.urls)].slice(0, 24).flatMap(value => {
    try {
      const url = new URL(value);
      return localCover(url) || remoteArtwork(url) ? [url.href] : [];
    } catch {
      return [];
    }
  });
  event.waitUntil((async () => {
    const cache = await caches.open(IMAGE_CACHE);
    for (let i = 0; i < urls.length; i += 4) {
      await Promise.all(urls.slice(i, i + 4).map(async url => {
        if (!await cache.match(url)) await storeArtwork(url, await fetchArtwork(url));
      }).map(task => task.catch(() => {})));
    }
  })().catch(() => {}));
});
