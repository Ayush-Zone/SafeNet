const cacheName='safenet-family-v9'
const files=['./index.html','./icons.js','./app.js','./firebase-feed.js','./monitor.js','./monitor.css','./actions.js','./state.js','./style.css','./school.svg','./gps.js','./campus.js','./drills.js','./sound.js','./alert.mp3','./location.js','./location.css','./leaflet/leaflet.js','./leaflet/leaflet.css','./boy.svg','./girl.svg','./brand.svg','./icon-192.png','./icon-512.png','./app.webmanifest','./manrope.woff2']
self.addEventListener('install',event=>event.waitUntil(caches.open(cacheName).then(c=>c.addAll(files))))
self.addEventListener('activate',event=>event.waitUntil((async()=>{
 for(const k of await caches.keys())if(k.startsWith('safenet-family-')&&k!==cacheName)await caches.delete(k)
 await self.clients.claim()
})()))
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url)
 if(url.origin!==self.location.origin||event.request.method!=='GET')return
 const file=files.find(f=>new URL(f,self.registration.scope).pathname===url.pathname)
 if(!file&&url.pathname!==new URL(self.registration.scope).pathname)return
 event.respondWith(fetch(event.request).catch(()=>caches.match(file||'./index.html')))
})
