/* App-local controls: browser/OS language must not leak into the console UI. */
(function(root){
 'use strict';
 const pad=n=>String(n).padStart(2,'0');
 function validValue(value,kind='date',minimum='',maximum=''){
  if(!value)return true;
  const match=/^(\d{4}-\d{2}-\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2}))?)?$/.exec(value);
  if(!match||((kind==='date')!==!match[2]))return false;
  const date=new Date(match[1]+'T00:00:00Z');
  if(!Number.isFinite(date.getTime())||date.toISOString().slice(0,10)!==match[1])return false;
  if(match[2]&&(Number(match[2])>23||Number(match[3])>59||Number(match[4]||0)>59))return false;
  return (!minimum||value>=minimum)&&(!maximum||value<=maximum);
 }
 if(typeof module!=='undefined'&&module.exports){module.exports={validValue};return;}
 if(document.body.dataset.view!=='manager')return;
 const text=(ja,en)=>document.documentElement.lang==='ja'?ja:en;
 const updates=new Set();let openCalendar=null;
 function element(tag,className,value){const node=document.createElement(tag);if(className)node.className=className;if(value!==undefined)node.textContent=value;return node;}
 function button(value,action){const node=element('button','secondary-button',value);node.type='button';node.addEventListener('click',action);return node;}
 function fileControl(input){
  input.dataset.localizedControl='file';input.hidden=true;
  const box=element('span','localized-file-control'),choose=button('',event=>{event.preventDefault();event.stopPropagation();if(!input.disabled)input.click();}),name=element('span','localized-file-name');
  name.setAttribute('aria-live','polite');input.after(box);box.append(choose,name);
  function update(){choose.textContent=text('ファイルを選択','Choose file');if(choose.disabled!==input.disabled)choose.disabled=input.disabled;const files=Array.from(input.files||[]);name.textContent=files.length?files.map(f=>f.name).join(', '):text('ファイルが選択されていません','No file selected');}
  input.addEventListener('change',update);input.form?.addEventListener('reset',()=>setTimeout(update,0));updates.add(update);update();
 }
 function dateControl(input){
  const kind=input.type;input.dataset.localizedControl=kind;input.type='text';input.classList.add('localized-date-value');input.autocomplete='off';
  const box=element('span','localized-date-control'),choose=button('',event=>{event.preventDefault();event.stopPropagation();if(!input.disabled)calendar(input,kind,choose);});
  input.before(box);box.append(input,choose);
  const validate=()=>{const ok=validValue(input.value,kind,input.min,input.max);input.setCustomValidity(ok?'':text('YYYY-MM-DD形式の有効な日付を入力してください。','Enter a valid date in YYYY-MM-DD format.')+(kind==='datetime-local'?text(' 時刻はHH:mm:ssです。',' Use HH:mm:ss for the time.'):''));};
  input.addEventListener('input',validate);input.addEventListener('change',validate);input.form?.addEventListener('reset',()=>setTimeout(validate,0));
  function update(){choose.textContent=text('日付を選択','Choose date');choose.setAttribute('aria-label',choose.textContent);if(choose.disabled!==input.disabled)choose.disabled=input.disabled;input.placeholder=kind==='date'?'YYYY-MM-DD':'YYYY-MM-DDTHH:mm:ss';input.lang=document.documentElement.lang;validate();}
  updates.add(update);update();
 }
 function calendar(input,kind,trigger){
  if(openCalendar){openCalendar.close();openCalendar=null;}
  let selected=input.value.slice(0,10),initial=new Date(selected+'T00:00:00Z');
  if(!Number.isFinite(initial.getTime())){const parts=new Intl.DateTimeFormat('en-CA',{timeZone:window.installationTimezone||'UTC',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());const part=name=>parts.find(p=>p.type===name).value;selected=part('year')+'-'+part('month')+'-'+part('day');initial=new Date(selected+'T00:00:00Z');}
  let year=initial.getUTCFullYear(),month=initial.getUTCMonth();
  const dialog=element('dialog','localized-calendar'),heading=element('h2'),monthLabel=element('label'),yearLabel=element('label'),monthName=element('span'),yearName=element('span'),select=element('select'),yearInput=element('input'),grid=element('div','localized-calendar-grid'),navigation=element('div','localized-calendar-navigation'),timeLabel=element('label'),timeName=element('span'),timeInput=element('input'),actions=element('div','localized-calendar-actions');
  yearInput.type='number';yearInput.min='100';yearInput.max='9999';timeInput.type='text';timeInput.placeholder='HH:mm:ss';timeInput.value=input.value.split('T')[1]||'00:00:00';timeInput.inputMode='numeric';
  monthLabel.append(monthName,select);yearLabel.append(yearName,yearInput);timeLabel.append(timeName,timeInput);timeLabel.hidden=kind==='date';
  const previous=button('',()=>move(-1)),next=button('',()=>move(1)),cancel=button('',()=>dialog.close()),clear=button('',()=>{input.value='';notify();dialog.close();}),apply=button('',()=>{
   const time=timeInput.value.length===5?timeInput.value+':00':timeInput.value;
   const value=selected+(kind==='datetime-local'?'T'+time:'');
   if(!validValue(value,kind,input.min,input.max)){timeInput.setCustomValidity(text('有効な日付・時刻を選択してください。','Select a valid date and time.'));timeInput.reportValidity();return;}
   input.value=value;notify();dialog.close();
  });
  function notify(){input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));}
  function move(offset){const date=new Date(Date.UTC(year,month+offset,1));if(date.getUTCFullYear()<100||date.getUTCFullYear()>9999)return;year=date.getUTCFullYear();month=date.getUTCMonth();draw();}
  select.addEventListener('change',()=>{month=Number(select.value);draw();});yearInput.addEventListener('change',()=>{const n=Number(yearInput.value);if(Number.isInteger(n)&&n>=100&&n<=9999){year=n;draw();}});timeInput.addEventListener('input',()=>timeInput.setCustomValidity(''));
  function draw(){
   const locale=document.documentElement.lang==='ja'?'ja-JP':'en-US';heading.textContent=text('日付を選択','Choose date');dialog.setAttribute('aria-label',heading.textContent);monthName.textContent=text('月','Month');yearName.textContent=text('年','Year');timeName.textContent=text('時刻（24時間）','Time (24-hour)');
   select.replaceChildren();for(let m=0;m<12;m++){const option=element('option','',new Intl.DateTimeFormat(locale,{month:'long',timeZone:'UTC'}).format(new Date(Date.UTC(2026,m,1))));option.value=String(m);select.append(option);}select.value=String(month);yearInput.value=String(year);
   previous.textContent=text('前月','Previous month');next.textContent=text('翌月','Next month');cancel.textContent=text('キャンセル','Cancel');clear.textContent=text('クリア','Clear');clear.disabled=input.required;apply.textContent=text('適用','Apply');
   grid.replaceChildren();for(const day of (document.documentElement.lang==='ja'?['日','月','火','水','木','金','土']:['Sun','Mon','Tue','Wed','Thu','Fri','Sat']))grid.append(element('span','localized-calendar-weekday',day));
   const start=new Date(Date.UTC(year,month,1)).getUTCDay(),days=new Date(Date.UTC(year,month+1,0)).getUTCDate();for(let n=0;n<start;n++)grid.append(element('span'));
   for(let d=1;d<=days;d++){const value=String(year).padStart(4,'0')+'-'+pad(month+1)+'-'+pad(d),day=button(String(d),()=>{selected=value;draw();});day.setAttribute('aria-label',value);day.setAttribute('aria-pressed',String(value===selected));day.disabled=Boolean(input.min&&value<input.min.slice(0,10)||input.max&&value>input.max.slice(0,10));grid.append(day);}
  }
  navigation.append(previous,monthLabel,yearLabel,next);actions.append(clear,cancel,apply);dialog.append(heading,navigation,grid,timeLabel,actions);document.body.append(dialog);draw();openCalendar=dialog;
  dialog.addEventListener('close',()=>{dialog.remove();if(openCalendar===dialog)openCalendar=null;trigger.focus();});dialog.updateLocale=draw;dialog.showModal();
 }
 function scan(scope=document){
  for(const input of scope.querySelectorAll('input[type="file"],input[type="date"],input[type="datetime-local"]')){
   if(input.dataset.localizedControl)continue;
   if(input.type==='file')fileControl(input);else dateControl(input);
  }
 }
 scan();
 new MutationObserver(records=>{if(records.some(r=>r.type==='attributes'))for(const update of updates)update();if(records.some(r=>Array.from(r.addedNodes).some(n=>n.nodeType===1)))scan();}).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
 addEventListener('managerlanguagechange',()=>{for(const update of updates)update();openCalendar?.updateLocale();});
})(typeof globalThis!=='undefined'?globalThis:this);
