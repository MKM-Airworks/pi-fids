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
  el('timedSupportControls').hidden=!latest?.timed;
  el('remoteSupportOpen').hidden=!!latest?.timed;
  el('supportNetworkLabel').textContent=t('保守用Wi-Fi','Maintenance Wi-Fi');
  el('supportDurationLabel').textContent=t('接続時間','Duration');
  el('supportStart').textContent=t('遠隔サポートを開始','Start remote support');
  el('supportEnd').textContent=t('遠隔サポートを終了','End remote support');
  const select=el('supportNetwork'),old=select.value;
  const signature=JSON.stringify(latest?.profiles||[]);
  if(select.dataset.profiles!==signature){select.replaceChildren(...(latest?.profiles||[]).map(name=>{const o=document.createElement('option');o.value=name;o.textContent=name;return o;}));select.dataset.profiles=signature;if([...select.options].some(o=>o.value===old))select.value=old;}
  select.disabled=busy||latest?.active;
  el('supportMinutes').disabled=busy||latest?.active;
  el('supportStart').disabled=busy||!latest?.available||latest?.active||!select.value;
  el('supportEnd').disabled=busy||!latest?.available;
  el('supportRemaining').textContent=latest?.active?t('残り '+Math.ceil(latest.remainingSeconds/60)+' 分','Remaining '+Math.ceil(latest.remainingSeconds/60)+' min'):t('遠隔サポートは停止しています。','Remote support is off.');
  if(latest?.unmanaged)el('supportRemaining').textContent=t('時間制限外の接続を検出しました。終了を押してください。','An unmanaged remote connection is open. Select End remote support.');
  if(latest?.timed){el('remoteSupportHelp').textContent=t('接続先と時間を選んで開始します。事前登録済みのTailscaleへ自動接続し、期限でWi-Fiと遠隔接続を切断します。','Choose a saved maintenance Wi-Fi and duration. The enrolled Tailscale device connects automatically. Wi-Fi and remote access close when time expires.');el('remoteSupportNote').textContent=t('保守用Wi-Fiの初回登録はWindowsで行います。再起動後は接続を再開しません。有線LANのFIDS配信は継続します。','Register maintenance Wi-Fi in Windows during setup. A restart never resumes remote support. FIDS distribution continues over Ethernet.');}
  el('remoteSupportInstall').hidden=true;
 }
 async function refresh(){if(window.managerSession?.user?.role!=='admin'||busy)return;busy=true;draw();try{const r=await fetch('/api/remote-support');if(!r.ok)throw Error();latest=await r.json();}catch{latest={state:'unavailable'};}finally{busy=false;draw();}}
 el('remoteSupportOpen').onclick=async()=>{if(busy)return;busy=true;draw();try{const r=await fetch('/api/remote-support/reconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({airport:el('airport').value})});if(!r.ok)throw Error();latest=await r.json();el('remoteSupportMessage').textContent=latest.state==='connected'?t('接続しました。','Connected.'):t('再接続を開始しました。状態を更新してください。','Reconnection started. Refresh the status.');}catch{el('remoteSupportMessage').textContent=t('再接続できませんでした。MKMへお問い合わせください。','Could not reconnect. Contact MKM support.');}finally{busy=false;draw();}};
 async function timed(action){
  if(busy)return;
  if(action==='start'&&!confirm(t('選択したWi-Fiで遠隔サポートを開始します。よろしいですか？','Start remote support over the selected maintenance Wi-Fi?')))return;
  busy=true;draw();
  try{const data={airport:el('airport').value};if(action==='start'){data.profile=el('supportNetwork').value;data.minutes=Number(el('supportMinutes').value);}
   const r=await fetch('/api/remote-support/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});if(!r.ok)throw Error();latest=await r.json();el('remoteSupportMessage').textContent=action==='start'?t('遠隔サポートを開始しました。','Remote support started.'):t('遠隔サポートを終了しました。','Remote support ended.');
  }catch{el('remoteSupportMessage').textContent=t('操作に失敗しました。接続状態を確認してください。','Operation failed. Check connectivity and refresh status.');}finally{busy=false;draw();}
 }
 el('supportStart').onclick=()=>timed('start');el('supportEnd').onclick=()=>timed('end');
 el('remoteSupportRefresh').onclick=refresh;
 function page(){draw();if(location.hash==='#clockPanel')refresh();}
 addEventListener('hashchange',page);addEventListener('managersessionchange',page);addEventListener('managerlanguagechange',draw);
 setInterval(()=>{if(!document.hidden&&location.hash==='#clockPanel')refresh();},30000);page();
})();
