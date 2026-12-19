(() => {
 if(!manager)return;
 let prepared=null;
 const file=$('seasonalCsvFile'),day=$('seasonalCsvDate'),message=$('seasonalCsvMessage'),apply=$('importSeasonalCsv');
 const formatHint = document.createElement('small');
 formatHint.id = 'seasonalCsvFormatHint';
 formatHint.style.display = 'block';
 file.closest('label').after(formatHint);
 file.setAttribute('aria-describedby', formatHint.id);
 function updateFormatHint() {
  formatHint.textContent = document.documentElement.lang === 'ja'
   ? 'CSVファイルはUTF-8で保存してください。Excelでは「CSV UTF-8（コンマ区切り）」を選択します。'
   : 'Save the CSV file in UTF-8. In Excel, choose “CSV UTF-8 (Comma delimited)”.';
 }
 updateFormatHint();
 window.addEventListener('managerlanguagechange', updateFormatHint);
 const clear=()=>{prepared=null;apply.disabled=true;};file.onchange=day.onchange=clear;$('airport').addEventListener('change',clear);
 $('previewSeasonalCsv').onclick=async()=>{clear();try{
  if(!file.files[0]||file.files[0].size>128*1024)throw Error(mt('UTF-8のCSV（128KBまで）を選んでください。'));
  if(!day.value)day.value=BoardPolicy.today(fidsNow());
  const payload={airport:$('airport').value,serviceDate:day.value,csv:await file.files[0].text(),expectedDraftRevision:state.draftRevision};
  const result=await post('/api/schedules/csv/preview',payload);
  prepared=payload;apply.disabled=false;
  message.textContent=mt('シーズナル設定：')+result.scheduleCount+' · '+result.coverage.from+' → '+result.coverage.to+' · '+mt('運航日の便数：')+result.flights.length;
  if(result.seasonalOnly)message.textContent += document.documentElement.lang==='ja' ? ' · 翌月以降の登録（当日の便は維持）' : ' · Future schedule only (today’s flights are preserved)';
  const table=document.createElement('table');for(const row of result.flights){const tr=table.insertRow();for(const text of [row.flightNumber,row.direction,row.destination,row.serviceDate,row.time])tr.insertCell().textContent=text;}$('seasonalCsvPreview').replaceChildren(table);
 }catch(error){message.textContent=error.message;}};
 const publish = document.createElement('button');
 publish.type = 'button';
 publish.hidden = true;
 apply.after(publish);
 let imported = null;
 const label = (ja,en) => document.documentElement.lang === 'ja' ? ja : en;
 function publishLabel() { publish.textContent = label('日別の下書きを公開','Publish daily draft'); }
 publishLabel();
 window.addEventListener('managerlanguagechange',publishLabel);
 function resetPublish() { imported = null; publish.hidden = true; }
 for (const input of [file,day,$('airport')]) input.addEventListener('change',resetPublish);
 publish.onclick = async () => {
  if (!imported || imported.airport !== $('airport').value) return;
  publish.disabled = true;
  try {
   const response = await fetch('/api/state?airport='+encodeURIComponent(imported.airport),{cache:'no-store'});
   if (!response.ok) throw Error(label('下書きを取得できません。','Could not load the draft.'));
   const current = await response.json();
   if (current.draftRevision !== imported.revision) {
    resetPublish();
    throw Error(label('下書きが変更されました。日別フライトで内容を確認してください。','The draft has changed. Review it in Daily flights.'));
   }
   if (!window.confirm(label('この空港の日別の下書きをすべて公開しますか？','Publish the entire daily draft for this airport?')+' '+current.draft.length+label('便',' flights'))) return;
   await post('/api/publish',{airport:imported.airport});
   resetPublish();
   message.textContent = mt('公開しました。');
  } catch (error) { message.textContent=error.message; }
  finally { publish.disabled=false; }
 };
 apply.onclick=async()=>{
  if(!prepared)return;
  const payload=prepared;
  apply.disabled=true; resetPublish();
  try {
   const result=await post('/api/schedules/csv/import',payload);
   clear();
   if (result.seasonalOnly) {
    message.textContent=label('将来月のシーズンダイヤを登録しました。公開操作は不要です。','Future seasonal schedule saved. No publish action is needed.');
   } else {
    message.textContent=mt('CSVを下書きへ取り込みました。確認して「下書きを公開」を押してください。');
    imported={airport:payload.airport,revision:payload.expectedDraftRevision+1};
    publish.hidden=false;
   }
   window.dispatchEvent(new Event('seasonalcsvimported'));
  }catch(error){clear();message.textContent=error.message;}
 };
})();
