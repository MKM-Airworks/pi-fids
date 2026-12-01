/* Bounded GETs and a single retry loop: a stalled first load must not stop recovery. */
(function(root){
 'use strict';
 function bounded(operation,ms=8000,signal){
  const controller=new AbortController();
  return new Promise((resolve,reject)=>{
   let settled=false;
   const finish=(fn,value)=>{if(settled)return;settled=true;clearTimeout(timer);signal?.removeEventListener('abort',abort);fn(value);};
   const abort=()=>{controller.abort();finish(reject,Error('Display request cancelled'));};
   const timer=setTimeout(()=>{controller.abort();finish(reject,Error('Display request timed out'));},ms);
   if(signal?.aborted){abort();return;}
   signal?.addEventListener('abort',abort,{once:true});
   Promise.resolve().then(()=>operation(controller.signal)).then(value=>finish(resolve,value),error=>finish(reject,error));
  });
 }
 async function request(url,{signal,timeout=8000,attempts=2,allow404=false}={}){
  let error;
  for(let attempt=0;attempt<attempts;attempt++){
   if(signal?.aborted)throw Error('Display request cancelled');
   try{return await bounded(async inner=>{
    const response=await fetch(url,{signal:inner,cache:'no-store'});
    if(!response.ok&&!(allow404&&response.status===404))throw Error('HTTP '+response.status);
    // The deadline covers the body as well as response headers.
    const bytes=await response.arrayBuffer();
    return new Response(bytes,{status:response.status,headers:response.headers});
   },timeout,signal);}catch(e){error=e;if(signal?.aborted)throw e;}
  }
  throw error;
 }
 function poll(refresh,onFailure,{interval=5000,timeout=45000}={}){
  let stopped=false,timer;
  async function tick(){
   try{await bounded(signal=>refresh(signal),timeout);}catch(error){onFailure(error);}
   finally{if(!stopped)timer=setTimeout(tick,interval);}
  }
  tick();
  return ()=>{stopped=true;clearTimeout(timer);};
 }
 const api={bounded,request,poll};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.DisplayRecovery=api;
})(typeof globalThis!=='undefined'?globalThis:this);
