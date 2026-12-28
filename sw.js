const PREFIX = 'jion-dashboard:' + self.registration.scope + ':';
const CACHE = PREFIX + 'v1';
const SHELL = ['./', './index.html', './manifest.webmanifest', './icons/icon-192.png', './icons/icon-512.png'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(()=>self.skipWaiting()));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith(PREFIX)&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim()));
});
self.addEventListener('fetch', event => {
  const req = event.request;
  if(req.method!=='GET') return;
  const url = new URL(req.url);
  const root = new URL(self.registration.scope);
  if(url.origin!==root.origin || !url.pathname.startsWith(root.pathname)) return;
  if(req.mode==='navigate' && [root.pathname,root.pathname+'index.html'].includes(url.pathname)) {
    event.respondWith((async()=>{
      const cache=await caches.open(CACHE);
      try{
        const response=await fetch(req,{cache:'no-cache'});
        if(response.ok) await cache.put(new URL('./index.html',root).href,response.clone());
        return response;
      }catch(e){
        return (await cache.match(new URL('./index.html',root).href)) || Response.error();
      }
    })());
    return;
  }
  const asset = SHELL.slice(2).some(path=>new URL(path,root).href===url.href);
  if(asset) event.respondWith(fetch(req).catch(()=>caches.open(CACHE).then(cache=>cache.match(req)).then(r=>r||Response.error())));
});
