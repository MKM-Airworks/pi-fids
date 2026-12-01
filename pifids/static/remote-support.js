(()=>{
 if(document.body.dataset.view!=='manager')return;
 const el=id=>document.getElementById(id),t=(ja,en)=>document.documentElement.lang==='ja'?ja:en;
 let latest=null,busy=false;
 function draw(){
  const admin=window.managerSession?.user?.role==='admin';el('remoteSupportCard').hidden=!admin;
  el('remoteSupportTitle').textContent=t('遠隔サポート','Remote Support');
  el('remoteSupportHelp').textContent=t('MKMが事前登録した機器情報で自動接続します。現地ユーザーのログイン操作は不要です。','Connects automatically using the device enrollment prepared by MKM. No user sign-in is required.');
  el('remoteSupportInstall').textContent=t('Tailscaleの導入手順（公式）','Tailscale installation guide (official)');
  el('remoteSupportOpen').textContent=t('再接続','Reconnect');el('remoteSupportRefresh').textContent=t('状態を更新','Refresh status');
  el('remoteSupportNote').textContent=t('無人運転前に、再起動後も接続を維持する設定と外部回線からの接続を確認してください。','Before leaving this PC unattended, verify access after restart and from an external network.');
  const words={'not-installed':['MKMによる初期設定が必要','MKM setup required'],connected:['接続中','Connected'],disconnected:['切断中','Disconnected'],'needs-login':['MKMによる認証設定が必要','MKM authentication required'],'needs-approval':['端末の承認待ち','Device approval required'],starting:['起動中','Starting'],unavailable:['状態を取得できません','Status unavailable']};
  el('remoteSupportState').textContent=latest?t(...(words[latest.state]||words.unavailable)):t('未確認','Not checked');
  el('remoteSupportState').className=latest?.state==='connected'?'remote-connected':'';
  el('remoteSupportHost').textContent=latest?.host||'—';el('remoteSupportOpen').disabled=busy||!latest?.canReconnect;el('remoteSupportRefresh').disabled=busy;
  el('remoteSupportInstall').hidden=true;
 }
 async function refresh(){if(window.managerSession?.user?.role!=='admin'||busy)return;busy=true;draw();try{const r=await fetch('/api/remote-support');if(!r.ok)throw Error();latest=await r.json();}catch{latest={state:'unavailable'};}finally{busy=false;draw();}}
 el('remoteSupportOpen').onclick=async()=>{if(busy)return;busy=true;draw();try{const r=await fetch('/api/remote-support/reconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({airport:el('airport').value})});if(!r.ok)throw Error();latest=await r.json();el('remoteSupportMessage').textContent=latest.state==='connected'?t('接続しました。','Connected.'):t('再接続を開始しました。状態を更新してください。','Reconnection started. Refresh the status.');}catch{el('remoteSupportMessage').textContent=t('再接続できませんでした。MKMへお問い合わせください。','Could not reconnect. Contact MKM support.');}finally{busy=false;draw();}};
 el('remoteSupportRefresh').onclick=refresh;
 function page(){draw();if(location.hash==='#clockPanel')refresh();}
 addEventListener('hashchange',page);addEventListener('managersessionchange',page);addEventListener('managerlanguagechange',draw);
 setInterval(()=>{if(!document.hidden&&location.hash==='#clockPanel')refresh();},30000);page();
})();
