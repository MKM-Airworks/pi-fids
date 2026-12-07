(()=>{
 if(document.body.dataset.view!=='manager')return;
 const el=id=>document.getElementById(id),t=(ja,en)=>el('managerLanguage').value==='ja'?ja:en;
 const steps=[['接続先と空き容量を確認','Check target and free space'],['一貫したデータを保存','Save a consistent snapshot'],['試験先へ復元','Restore the isolated target'],['復元データを検証','Verify restored data'],['試験用端末へ配信','Deliver to the test receiver'],['便・画像の受信を確認','Verify received flights and images']];
 let current=null,busy=false,emergencySha=null,emergencyAvailable=false;
 const localTime=stamp=>stamp?new Date(stamp).toLocaleString(el('managerLanguage').value==='ja'?'ja-JP':'en-GB',{timeZone:'Pacific/Palau'}):'—';
 function emergencyButton(){el('emergencyPromote').disabled=busy||!emergencyAvailable||!emergencySha||!el('emergencyIsolated').checked||!el('emergencyLoss').checked;}
 el('emergencyIsolated').onchange=emergencyButton;el('emergencyLoss').onchange=emergencyButton;
 el('emergencyPromote').onclick=async()=>{if(el('emergencyPromote').disabled)return;if(!confirm(t('02の切り離しと保存日時を確認したデータで昇格します。02への接続は行わず、表示と時刻同期を従系PCへ切り替えます。実行しますか？','Promote the confirmed saved snapshot after isolating 02? The source will not be contacted. Display and NTP will switch to the standby.')))return;busy=true;let failed=false;emergencyButton();el('liveCutoverStatus').textContent=t('故障時の引き継ぎ中…','Emergency takeover in progress…');try{await api('/api/live-cutover/emergency',{backupSha:emergencySha,isolated:el('emergencyIsolated').checked,lossAcknowledged:el('emergencyLoss').checked});}catch{failed=true;}finally{busy=false;await handover();await liveStatus();if(failed)el('liveCutoverStatus').textContent+=' · '+t('引き継ぎ未完了。保存日時と隔離を再確認し、取得中なら完了後に再試行してください。','Takeover incomplete. Review the snapshot and isolation; retry after any pull finishes.');}};
 async function liveStatus(){
 const x=await api('/api/live-cutover');el('liveCutoverCard').hidden=!x.configured;el('emergencyCard').hidden=!x.configured||x.emergencyAvailable===false;if(!x.configured)return;
 emergencyAvailable=['idle','returned','failed'].includes(x.phase)||(x.emergency&&['needs-attention','emergency-promoting'].includes(x.phase));emergencyButton();
 el('emergencyTitle').textContent=t('故障時の引き継ぎ','Emergency takeover');el('emergencyIsolationLabel').textContent=t('02が配信・編集できない状態に隔離されていることを確認しました（電源断・LAN切り離し等）','I confirmed that 02 is isolated from serving and editing (powered off or disconnected)');el('emergencyLossLabel').textContent=t('表示された保存日時以降の変更が含まれない可能性を確認しました','I acknowledge that changes after the snapshot time may be missing');el('emergencyPromote').textContent=t('保存済みデータで引き継ぐ','Take over using the saved snapshot');el('emergencyHelp').textContent=t('02へ接続せずに昇格します。復旧した02は隔離した状態で復帰の準備をしてください。','Promotes without contacting 02. Keep the repaired source isolated until return preparation is complete.');
 el('switchoverHelp').textContent=t('実機の切り替えは下の専用ボタンで操作します。「切り替え試験」は、このPC内のコピーだけを使う隔離試験です。','Use the live switchover buttons below for physical devices. The rehearsal above uses isolated local copies only.');
 el('fetchHandover').disabled=x.targetActive;el('prepareHandover').disabled=x.targetActive;el('startSwitchover').disabled=x.targetActive;
 const banner=document.querySelector('.manager-identity');if(banner){const role=x.phase==='active'?'primary':['idle','returned','failed'].includes(x.phase)?'standby':'unassigned';banner.classList.remove('primary','standby','unassigned');banner.classList.add(role);banner.querySelector('strong').textContent=role==='primary'?t('主系','Primary'):role==='standby'?t('従系','Standby'):t('状態確認中','Checking');}
 el('liveCutoverTitle').textContent=t('実機の切り替え・02への復帰','Live switchover / return to 02');
 el('liveCutoverHelp').textContent=t('通常切替では02の編集を停止し、復帰時は従系側の最新データを02へ戻します。表示と時刻同期は主系に追従します。','Planned handover fences editing on 02. Returning transfers the latest target data back. Display and NTP follow the active manager.');
 el('promoteLive').textContent=t('従系PCを主系にして表示端末を切替','Promote standby and switch display');el('returnLive').textContent=t('最新データを02へ戻して復帰','Return latest data and display to 02');
 el('promoteLive').disabled=!['idle','returned','failed'].includes(x.phase)||(x.inPlace&&!x.ready);el('returnLive').disabled=x.returnAvailable===undefined?['idle','returned'].includes(x.phase):!x.returnAvailable;
 const labels={'emergency-promoting':['故障時の引き継ぎ中','Emergency takeover in progress'],idle:['現在：02が主系','Current primary: 02'],active:['主系：ROR-FIDS-01・表示端末の正常受信を確認','Primary: ROR-FIDS-01 · display reception confirmed'],returned:['02へ復帰済み・表示端末の正常受信を確認','Returned to 02 · display reception confirmed'],promoting:['切り替え中','Switching'],returning:['02へ復帰中','Returning to 02'],failed:['切り替え未完了・02へ復旧済み','Cutover failed; restored to 02'],'needs-attention':['状態確認が必要です。「02へ復帰」を再実行してください。','Attention required. Retry return to 02.']};
 el('liveCutoverStatus').textContent=t(...(labels[x.phase]||labels['needs-attention']))+' · '+t('時刻同期：','NTP: ')+x.clockSource;
 el('activeManagerLink').hidden=!x.targetActive;el('activeManagerLink').textContent=t('主系の管理画面を開く','Open active manager console');el('activeManagerLink').href=x.activeConsole||location.protocol+'//'+location.hostname+':'+(Number(location.port)+10)+'/';
 }
 async function liveAction(action){if(busy)return;if(!confirm(action==='promote'?t('02の編集を停止し、従系PCへ表示端末を切り替えます。実行しますか？','Fence editing on 02 and switch the display to the standby?'):t('最新データと表示端末を02へ戻します。実行しますか？','Return the latest data and display to 02?')))return;busy=true;el('promoteLive').disabled=true;el('returnLive').disabled=true;el('fetchHandover').disabled=true;el('liveCutoverStatus').textContent=t('処理中です。画面を閉じずにお待ちください…','Working. Keep this page open…');try{await api('/api/live-cutover/'+action,{});}catch{}finally{busy=false;await liveStatus();}}
 el('promoteLive').onclick=()=>liveAction('promote');el('returnLive').onclick=()=>liveAction('return');
 async function handover(){
 el('handoverTitle').textContent=t('実機間のデータ引き継ぎ','Transfer between managers');
 el('handoverHelp').textContent=t('転送済みのバックアップを検証し、別フォルダーへ復元します。主系への昇格・端末切り替えは行いません。','Validate a received backup and restore it into a separate folder. This does not activate the standby or switch displays.');
 el('prepareHandover').textContent=t('受領データを検証・準備','Verify and prepare received data');
 el('fetchHandover').textContent=t('02の最新データを取得・検証','Fetch and verify latest data from 02');
 const x=await api('/api/handover');
 if(emergencySha!==x.sha256){el('emergencyIsolated').checked=false;el('emergencyLoss').checked=false;}emergencySha=x.state==='verified'?x.sha256:null;emergencyButton();
 el('emergencySnapshot').textContent=t('保存データ日時（パラオ）：','Snapshot time (Palau): ')+localTime(x.backupCreatedAt)+' · '+t('最終受領：','Last received: ')+localTime(x.receivedAt);
 const schedule=x.schedule,attempt=x.fetchStatus;el('scheduleStatus').textContent=(schedule?.enabled?t('定期取得：','Scheduled pull: ')+(schedule.intervalSeconds/60)+t('分ごと',' minutes'):t('定期取得：停止','Scheduled pull: stopped'))+' · '+(attempt?.state==='failed'?t('最終取得に失敗・検証済みデータを保持','Last pull failed; verified data retained'):attempt?.state==='fetching'?t('取得中','Fetching'):t('検証済みデータを保存','Verified data saved'));
 el('fetchHandover').disabled=!x.fetchConfigured;
 el('prepareHandover').disabled=x.state==='empty';
 el('handoverStatus').textContent=x.state==='empty'?t('受領データはありません。','No received data.'):x.sourceHost+' · '+x.receivedAt+' · '+(x.state==='verified'?t('検証済み・未稼働','Verified; not activated')+' · '+x.flights+t('便',' flights')+' · '+x.images+t('画像',' images'):t('受領済み・未検証','Received; not verified'));
 }
 el('fetchHandover').onclick=async()=>{el('fetchHandover').disabled=true;el('prepareHandover').disabled=true;el('handoverStatus').textContent=t('02から取得・検証中…','Fetching and verifying from 02…');try{await api('/api/handover/fetch',{});await handover();}catch{el('handoverStatus').textContent=t('取得できませんでした。最後の検証済みデータは保持しています。','Transfer failed. The last verified data was retained.');el('fetchHandover').disabled=false;}};
 el('prepareHandover').onclick=async()=>{el('prepareHandover').disabled=true;el('handoverStatus').textContent=t('検証中…','Verifying…');try{await api('/api/handover/prepare',{});await handover();}catch{el('handoverStatus').textContent=t('検証できませんでした。稼働設定は変更していません。','Validation failed. Live configuration was not changed.');el('prepareHandover').disabled=false;}};
 async function api(path,data){const response=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({airport:el('airport').value,...data})}:{});const result=await response.json();if(!response.ok)throw Error('request-failed');return result;}
 function render(){
  el('switchoverTitle').textContent=t('主系・従系の切り替え','Primary / standby switchover');
  el('refreshSwitchover').textContent=t('状態を更新','Refresh status');
  const job=current?.job||{state:'idle'},enabled=current?.mode==='rehearsal';
  el('switchoverHelp').textContent=enabled?t('隔離試験モード：このPC内のコピーと試験用端末で確認します。02・実際の表示端末・NTP接続先は変更しません。実機の切り替えは未構成です。','Isolated rehearsal: uses copies and a test receiver on this PC. Manager 02, physical displays and NTP sources remain unchanged. Live switchover is not configured.'):t('切り替え先・端末の連携設定が未構成です。実機の切り替えは実行できません。','Manager and display integration is not configured. Live switchover is unavailable.');
  el('startSwitchover').textContent=job.state==='failed'||job.state==='ready'||job.state==='running'?t('切り替え試験を再開','Resume switchover rehearsal'):t('切り替え試験を開始','Start switchover rehearsal');
  el('startSwitchover').disabled=busy||!enabled;
  el('refreshSwitchover').disabled=busy;
  const messages={idle:['未実施','Not started'],ready:['再開できます','Ready to continue'],running:['処理中…','Working…'],failed:['試験が停止しました。完了していない手順から再開できます。','Rehearsal stopped. Resume from the unfinished step.'],complete:['切り替え試験完了（このPC内のみ）。実機の接続先は変更していません。','Local rehearsal complete. Physical device connections were not changed.']};
  el('switchoverMessage').textContent=t(...(messages[job.state]||messages.idle));
  const ids=['validate_target','snapshot','restore_target','verify_target','switch_displays','verify_displays'];
  el('switchoverSteps').replaceChildren(...steps.map((pair,index)=>{const li=document.createElement('li');const done=(job.completed||[]).includes(ids[index]);li.textContent=(done?'✓ ':job.step===ids[index]&&job.state==='failed'?'! ':'')+t(...pair);if(done)li.style.color='#18733c';return li;}));
 }
 let peerBusy=false,peerConfigured=false;
 async function peerStatus(){
 const admin=window.managerSession?.user?.role==='admin';el('primaryCutoverCard').hidden=!admin;if(!admin)return;
 const x=await api('/api/cutover-peer');peerConfigured=!!x.configured;el('primaryCutoverCard').hidden=!x.configured;if(!x.configured)return;
 el('primaryCutoverTitle').textContent=t('従系PCへの切り替え','Switch to standby manager');
 el('primaryCutoverHelp').textContent=t('従系側で最新データの取得・検証後、表示端末と時刻同期先を切り替えます。受付後は02の編集を停止します。以後の操作と02への復帰は従系PCの管理画面で行います。','The standby fetches and verifies the latest data, then switches the display and NTP. Editing on 02 stops after acceptance. Continue operations and return to 02 from the standby console.');
 el('primaryCutoverButton').textContent=t('従系へ切り替える','Switch to standby');el('primaryCutoverRefresh').textContent=t('接続状態を確認','Check connection');
 el('primaryCutoverButton').disabled=peerBusy||!x.ready;
 el('primaryCutoverStatus').textContent=x.unreachable?t('従系へ接続できません。切り替えは開始していません。','Standby is unreachable. Handover has not started.'):t('従系：','Standby: ')+x.peerHost+' · '+(x.ready?t('接続済み・切り替え受付可能','Connected · ready for handover'):t('処理中または主系として稼働中。従系側の状態を確認してください。','Busy or already active. Check the standby console.'));
 }
 el('primaryCutoverRefresh').onclick=()=>peerStatus().catch(()=>{el('primaryCutoverButton').disabled=true;});
 el('primaryCutoverButton').onclick=async()=>{
 if(peerBusy||el('primaryCutoverButton').disabled)return;
 if(!confirm(t('02の最新データを従系へ引き継ぎ、表示と時刻同期先を切り替えます。02の編集は停止します。実行しますか？','Transfer latest 02 data and switch display and NTP to the standby? Editing on 02 will stop.')))return;
 peerBusy=true;el('primaryCutoverButton').disabled=true;el('primaryCutoverRefresh').disabled=true;
 try{await api('/api/cutover-peer/promote',{});el('primaryCutoverStatus').textContent=t('切り替えを受け付けました。処理は従系側で続行します。表示端末のOn-Lineと主系名を確認してください。','Handover accepted and continuing on the standby. Confirm On-Line and the primary name on the display.');}
 catch{el('primaryCutoverStatus').textContent=t('受付を確認できません。繰り返し押さずに、従系PCの切り替え状態を確認してください。','Acknowledgement unavailable. Check standby handover status before retrying.');}
 };
 async function refresh(){await peerStatus().catch(()=>{el('primaryCutoverButton').disabled=true;});const admin=window.managerSession?.user?.role==='admin';el('switchoverCard').hidden=!admin;if(!admin)return;try{current=await api('/api/switchover');render();await handover();await liveStatus();el('switchoverCard').hidden=peerConfigured;}catch{el('startSwitchover').disabled=true;el('switchoverMessage').textContent=t('状態を取得できません。再ログインまたは状態更新を行ってください。','Unable to load status. Sign in again or refresh.');}}
 el('refreshSwitchover').onclick=refresh;
 el('startSwitchover').onclick=async()=>{
  if(busy||current?.mode!=='rehearsal')return;
  if(!confirm(t('このPC内で切り替え試験を実行します。02と実際の表示端末は変更しません。続けますか？','Run an isolated rehearsal on this PC? Manager 02 and physical displays will remain unchanged.')))return;
  busy=true;render();
  try{
   if(['idle','complete'].includes(current.job.state))current=await api('/api/switchover/start',{});
   render();
   for(let count=0;count<6&&current.job.state!=='complete';count++){
    current=await api('/api/switchover/advance',{id:current.job.id});render();
    if(current.job.state==='failed')break;
   }
  }catch{el('switchoverMessage').textContent=t('通信を確認して状態を更新してください。完了済みの手順は保存されています。','Check the connection and refresh status. Completed steps have been saved.');}
  finally{busy=false;el('refreshSwitchover').disabled=false;el('startSwitchover').disabled=current?.mode!=='rehearsal';}
 };
 window.addEventListener('managersessionchange',refresh);window.addEventListener('managerlanguagechange',()=>{peerStatus().catch(()=>{});if(current){render();handover().catch(()=>{});liveStatus().catch(()=>{});}});window.addEventListener('hashchange',()=>{if(location.hash==='#backupPanel')refresh();});el('airport').addEventListener('change',refresh);
 refresh();
})();
