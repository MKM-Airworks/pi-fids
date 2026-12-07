const test=require('node:test');const assert=require('node:assert/strict');
const recovery=require('../pifids/static/display-recovery.js');
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
test('stalled fetch is aborted and the next attempt succeeds',async()=>{
 const original=global.fetch;let calls=0,aborted=false;
 global.fetch=async(_url,{signal})=>{calls++;if(calls===1){signal.addEventListener('abort',()=>aborted=true);return new Promise(()=>{});}return new Response('{"online":true}');};
 try{assert.deepEqual(await(await recovery.request('/health',{timeout:15})).json(),{online:true});assert.equal(calls,2);assert.equal(aborted,true);}finally{global.fetch=original;}
});
test('deadline also covers a response body that never finishes',async()=>{
 const original=global.fetch;let calls=0;
 global.fetch=async()=>{calls++;return calls===1?{ok:true,arrayBuffer:()=>new Promise(()=>{})}:new Response('recovered');};
 try{assert.equal(await(await recovery.request('/image',{timeout:15})).text(),'recovered');assert.equal(calls,2);}finally{global.fetch=original;}
});
test('failed first update retries without overlapping and recovers automatically',async()=>{
 let calls=0,active=0,peak=0,failed=0,screen='saved',stop;
 stop=recovery.poll(async signal=>{calls++;active++;peak=Math.max(peak,active);try{if(calls===1)await recovery.bounded(()=>new Promise(()=>{}),500,signal);else screen='new';}finally{active--;}},()=>{failed++;assert.equal(screen,'saved');},{interval:5,timeout:15});
 try{await sleep(65);assert.ok(calls>=2);assert.equal(failed,1);assert.equal(peak,1);assert.equal(screen,'new');}finally{stop();}
});
test('a failed image batch keeps the screen, revokes partial URLs, and retries successfully',async()=>{
 const fs=require('node:fs'),vm=require('node:vm'),{webcrypto}=require('node:crypto');
 const body=Buffer.from('logo');const digest=Buffer.from(await webcrypto.subtle.digest('SHA-256',body)).toString('hex');let bad=true,revoked=[];const other=Buffer.from('second logo');const otherDigest=Buffer.from(await webcrypto.subtle.digest('SHA-256',other)).toString('hex');
 const source=fs.readFileSync(require.resolve('../pifids/static/app.js'),'utf8');
 const code=source.slice(source.indexOf('async function prepareAssets('),source.indexOf('async function refreshAssets('));
 const cache=new Map();const context={DisplayRecovery:recovery,crypto:webcrypto,Response,Blob,Error,Array,Uint8Array,JSON,Date,setTimeout,
  caches:{open:async()=>({match:async key=>cache.get(key)?.clone(),put:async(key,r)=>cache.set(key,r)})},imageCacheName:'test',imagePath:d=>d,
  URL:{createObjectURL:()=> 'blob:test',revokeObjectURL:u=>revoked.push(u)}};
 context.DisplayRecovery={...recovery,request:async path=>{if(bad&&path===otherDigest)throw Error('temporary timeout');return new Response(path===otherDigest?other:body);}};
 vm.createContext(context);vm.runInContext(code,context);
 await assert.rejects(context.prepareAssets({logo:digest,image:otherDigest}),/temporary timeout/);assert.deepEqual(revoked,['blob:test']);
 bad=false;assert.equal((await context.prepareAssets({logo:digest}))[digest],'blob:test');
 // Corrupt cached bytes must be re-downloaded, never displayed.
 cache.set(digest,new Response('corrupt'));assert.equal((await context.prepareAssets({logo:digest}))[digest],'blob:test');
});

test('LAN HTTP fallback SHA-256 matches known vectors and block boundaries',()=>{
 const {createHash}=require('node:crypto');
 for(const text of ['', 'abc', 'a'.repeat(55),'a'.repeat(56),'a'.repeat(63),'a'.repeat(64),'a'.repeat(65),'a'.repeat(1000000)]){
  const bytes=new TextEncoder().encode(text);assert.equal(recovery.sha256Fallback(bytes),createHash('sha256').update(bytes).digest('hex'));
 }
});
test('image verification works with Web Crypto absent on HTTP',async()=>{
 const fs=require('node:fs'),vm=require('node:vm'),source=fs.readFileSync(require.resolve('../pifids/static/display-recovery.js'),'utf8');const scope={Uint8Array,Uint32Array,DataView,Array,Math,Promise};vm.createContext(scope);vm.runInContext(source,scope);
 assert.equal(await scope.DisplayRecovery.sha256Hex(new TextEncoder().encode('abc')),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
});
