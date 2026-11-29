const shellCache='pifids-shell-v9';
self.addEventListener('install',event=>event.waitUntil(caches.open(shellCache).then(cache=>cache.addAll(['/display','/static/app.js','/static/display-recovery.js','/static/airport-names.js','/static/board-policy.js','/static/signage-policy.js','/static/branding/mkm-airworks-horizontal.png','/static/style.css','/static/display.css'])).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);
 if(url.origin!==self.location.origin||event.request.method!=='GET')return;
 const key=url.pathname==='/display'?'/display':url.pathname;
 if(!['/display','/static/app.js','/static/display-recovery.js','/static/airport-names.js','/static/board-policy.js','/static/signage-policy.js','/static/branding/mkm-airworks-horizontal.png','/static/style.css','/static/display.css'].includes(key))return;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
 event.respondWith(fetch(event.request,{signal:controller.signal}).then(async response=>{const bytes=await response.arrayBuffer();response=new Response(bytes,{status:response.status,headers:response.headers});if(response.ok){const copy=response.clone();event.waitUntil(caches.open(shellCache).then(cache=>cache.put(key,copy)));}return response;}).catch(()=>caches.open(shellCache).then(cache=>cache.match(key))).finally(()=>clearTimeout(timer)));
});
