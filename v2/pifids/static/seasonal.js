(() => {
  const t=(ja,en)=>document.documentElement.lang==='ja'?ja:en;
  const flightPage = document.querySelector('#flightPage');
  const daily = document.createElement('div');
  daily.append(document.getElementById('flightsPanel'), document.getElementById('upstreamPanel'));
  const seasonal = document.createElement('div');
  seasonal.append(document.getElementById('csvPanel'));
  const heading = document.createElement('nav');
  heading.className = 'demo-flight-tabs';
  heading.setAttribute('aria-label', 'フライト情報の種類');
  heading.innerHTML = '<button type="button">日別フライト</button> <button type="button">シーズンダイヤ</button>';
  flightPage.append(heading, daily, seasonal);
  const [dayButton, seasonButton] = heading.querySelectorAll('button');
  function selectTab(isSeasonal) {
    seasonal.hidden = !isSeasonal;
    daily.hidden = isSeasonal;
    dayButton.setAttribute('aria-pressed', String(!isSeasonal));
    seasonButton.setAttribute('aria-pressed', String(isSeasonal));
  }
  dayButton.onclick = () => selectTab(false);
  seasonButton.onclick = () => selectTab(true);
  selectTab(false);
  window.managerTranslate?.(heading);
  if (document.currentScript.dataset.role !== 'admin') return;

  const panel = document.createElement('section');
  panel.className = 'manager-panel';

  panel.innerHTML = `<h2>シーズンダイヤ</h2>
    <p>保存した変更は空港の現地日付の次回の日次展開から反映されます。</p>
    <p id="seasonal-summary"></p>
    <button type="button" id="period-open" aria-haspopup="dialog"></button>
    <dialog id="seasonal-period" aria-labelledby="period-title" style="width:min(44rem,90vw);max-height:80vh;overflow:auto;padding:1.25rem;border:1px solid #a6bbcd;border-radius:.5rem">
      <h3 id="period-title"></h3>
      <label><span></span> <input type="date" id="period-start"></label>
      <label><span></span> <input type="date" id="period-end"></label>
      <button type="button" id="period-preview"></button>
      <div id="period-results" aria-live="polite"></div>
      <button type="button" id="period-delete" hidden disabled></button>
          <button type="button" id="period-close"></button>
    </dialog>
    <button type="button" id="seasonal-add" disabled>フライトを追加</button>
    <div style="overflow-x:auto"><table aria-label="保存済みシーズンダイヤ">
      <thead><tr><th>便名</th><th>出発／到着</th><th>出発地</th><th>到着地</th><th>適用開始</th><th>適用終了</th><th>運航曜日</th><th>月内の運航週</th><th>定刻</th><th>Gate</th><th>操作</th></tr></thead>
      <tbody id="seasonal-schedules"></tbody>
    </table></div>
    <form hidden aria-label="シーズンダイヤ編集">
      <fieldset hidden disabled><label>出発／到着 <select name="direction"><option value="departure">出発</option><option value="arrival">到着</option></select></label>
      <label>国内／国際 <select name="geo"><option value="">—</option><option value="DOM">国内</option><option value="INTL">国際</option></select></label></fieldset>
      <label>便名 <input name="flightNumber" required></label>
      <label>出発地 <input name="origin" maxlength="3" required></label>
      <label>到着地 <input name="destination" maxlength="3" required></label>
      <label>適用開始日 <input name="validFrom" type="date" required></label>
      <label>適用終了日 <input name="validTo" type="date" required></label>
      <label>運航曜日（1＝月曜、7＝日曜） <input name="operatingDays" pattern="[1-7]{1,7}" required></label>
      <label>月内の運航週（日曜始まり・空欄は毎週） <input name="weeksText" pattern="[1-6]{1,6}" placeholder="135"></label>
      <label>定刻 <input name="scheduledTime" type="time" required></label>
      <label>Gate <select name="gate"></select><input name="otherGate" maxlength="20"></label>
      <label>プレビュー運航日 <input name="serviceDate" type="date" required></label>
      <button type="submit" value="preview">プレビュー</button>
      <button type="submit" value="save">シーズンダイヤを保存</button>
    </form>
    <p role="status"></p>
    <table aria-label="運航日プレビュー"><thead><tr><th>便名</th><th>出発／到着</th><th>行先／出発地</th><th>定刻</th><th>Gate</th></tr></thead><tbody></tbody></table>`;
  seasonal.append(panel);
  const form = panel.querySelector('form');
  const rows = panel.querySelector('#seasonal-schedules');
  let selectedId;
  const status = panel.querySelector('[role=status]');
  const preview = panel.querySelector('table[aria-label="運航日プレビュー"] tbody');
  let schedule;

  async function request(path, body) {
    const response = await fetch('/api/seasonal' + path, body ? {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({...body,airport:document.getElementById('airport').value})
    } : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    return data;
  }


  const period = panel.querySelector('#seasonal-period');
  const start = period.querySelector('#period-start'), end = period.querySelector('#period-end');
  const inspect = period.querySelector('#period-preview'), removePeriod = period.querySelector('#period-delete');
  const results = period.querySelector('#period-results');
  let generation = 0, pending = null;
  function clearPeriod() {
    generation++;
    pending = null;
    results.replaceChildren();
    removePeriod.disabled = removePeriod.hidden = true;
  }
  function periodLabels() {
    openPeriod.textContent = period.querySelector('#period-title').textContent = t('期間を指定して一括削除','Remove schedules by date range');
    closePeriod.textContent = t('閉じる','Close');
    const labels = period.querySelectorAll('label span');
    labels[0].textContent = t('開始日','Start date');
    labels[1].textContent = t('終了日','End date');
    inspect.textContent = t('削除対象を確認','Preview removal');
  }
  const openPeriod = panel.querySelector('#period-open'), closePeriod = period.querySelector('#period-close');
  openPeriod.onclick = () => { clearPeriod(); period.showModal(); start.focus(); };
  closePeriod.onclick = () => period.close();
  period.addEventListener('close', () => { clearPeriod(); openPeriod.focus(); });
  periodLabels();
  addEventListener('managerlanguagechange', () => { clearPeriod(); periodLabels(); });
  for (const input of [start,end]) {
    input.addEventListener('input',clearPeriod);
    input.addEventListener('change',clearPeriod);
  }
  function periodRows(title, flights) {
    if (!flights.length) return;
    const heading = document.createElement('h3'), list = document.createElement('ul');
    heading.textContent = title;
    for (const f of flights) {
      const li = document.createElement('li');
      const direction = f.direction === 'arrival' ? t('到着','Arrival') : t('出発','Departure');
      li.textContent = [f.flightNumber,direction,f.origin+' → '+f.destination,f.scheduledTime,
                        f.validFrom+' – '+f.validTo].join(' · ');
      list.append(li);
    }
    results.append(heading,list);
  }
  inspect.onclick = async () => {
    clearPeriod();
    if (!schedule || !start.value || !end.value || start.value > end.value) {
      results.textContent = t('開始日と終了日を確認してください。','Check the start and end dates.');
      return;
    }
    const sequence = generation;
    const query = {start:start.value,end:end.value,revision:schedule.revision};
    try {
      const result = await request('/period-preview',query);
      if (sequence !== generation) return;
      const count = result.selected.length;
      results.textContent = t('削除対象 ','To remove: ') + count + t('件、保持 ',' · Keeping ') + result.remaining;
      if (result.affectsFuture) {
        const warning = document.createElement('p');
        warning.textContent = t('次の日付以降の便の自動生成にも影響します：','Affects automatic flight generation from ') + result.effective;
        results.append(warning);
      }
      periodRows(t('削除対象','Rows to remove'),result.selected);
      periodRows(t('期間をまたぐため保持','Kept because they cross the date range'),result.crossing);
      if (count) {
        pending = {...query,preview:result.preview};
        removePeriod.textContent = t('削除する：','Remove ') + count + t('件',' schedules');
        removePeriod.hidden = removePeriod.disabled = false;
      }
    } catch (error) { if (sequence === generation) results.textContent = error.message; }
  };
  removePeriod.onclick = async () => {
    if (!pending || pending.start !== start.value || pending.end !== end.value) return;
    if (!window.confirm(removePeriod.textContent+' ('+pending.start+' – '+pending.end+')?')) return;
    const payload = pending;
    clearPeriod();
    try {
      const result = await request('/period-delete',payload);
      preview.replaceChildren();
      period.close();
      status.textContent = t('削除した件数：','Schedules removed: ') + result.count;
      await load();
    } catch (error) { results.textContent = error.message; }
  };

  const add = panel.querySelector('#seasonal-add');
  const gate = form.elements.gate;
  for (const n of ['', '1','2','3','4','5','6']) gate.add(new Option(n || '—', n));
  function showGate(direction, value = '') {
    const ror = document.getElementById('airport').value === 'ROR';
    gate.parentElement.hidden = direction !== 'departure';
    gate.hidden = !ror;
    form.elements.otherGate.hidden = ror;
    gate.disabled = !ror || direction !== 'departure';
    form.elements.otherGate.disabled = ror || direction !== 'departure';
    gate.value = form.elements.otherGate.value = value;
  }
  const creationFields = form.querySelector('fieldset');
  add.onclick = () => {
    selectedId = null;
    form.reset();
    showGate(form.elements.direction.value);
    creationFields.hidden = creationFields.disabled = false;
    form.hidden = false;
    const start = [schedule.effective, schedule.coverage.from].sort()[1];
    form.elements.validFrom.value = form.elements.serviceDate.value = start;
    form.elements.validTo.value = [start, schedule.coverage.to].sort()[1];
    form.elements.origin.value = document.getElementById('airport').value;
    status.textContent = '';
    preview.replaceChildren();
    form.elements.flightNumber.focus();
  };
  form.elements.validFrom.addEventListener('change', () => {
    if (selectedId || !form.elements.validFrom.value) return;
    const start = form.elements.validFrom.value;
    if (form.elements.validTo.value < start) form.elements.validTo.value = start;
    form.elements.serviceDate.value = [schedule.effective, start].sort()[1];
  });
  form.elements.direction.onchange = () => {
    showGate(form.elements.direction.value);
    const {origin, destination} = form.elements;
    [origin.value, destination.value] = [destination.value, origin.value];
  };

  function selectFlight(flight) {
    creationFields.hidden = creationFields.disabled = true;
    selectedId = flight.id;
    showGate(flight.direction, flight.gate);
    form.hidden = false;
    for (const key of ['flightNumber','origin','destination','validFrom','validTo','scheduledTime']) {
      form.elements[key].value = flight[key];
    }
    form.elements.operatingDays.value = flight.operatingDays.join('');
    form.elements.weeksText.value = flight.weeksText || '';
    preview.replaceChildren();
  }

  function renderSchedules(){
    rows.replaceChildren();
      for (const flight of schedule.flights) {
        const row = rows.insertRow();
        const weekdays = flight.operatingDays.map(day => (document.documentElement.lang==='ja'?['月','火','水','木','金','土','日']:['Mon','Tue','Wed','Thu','Fri','Sat','Sun'])[day-1]).join(document.documentElement.lang==='ja'?'・':', ');
        const direction = flight.direction === 'arrival' ? t('到着','Arrival') : t('出発','Departure');
        for (const value of [flight.flightNumber, direction, flight.origin, flight.destination,
                             flight.validFrom, flight.validTo, weekdays, flight.weeksText || (flight.validFrom===flight.validTo ? t('日付指定','Specific date') : t('毎週','Every week')), flight.scheduledTime, flight.gate || '—']) {
          row.insertCell().textContent = value;
        }
        const edit = document.createElement('button');
        edit.type = 'button';
        edit.textContent = t('編集','Edit');
        edit.setAttribute('aria-label', flight.flightNumber + ' ' + flight.validFrom + ' ' + direction + t('を編集',' · Edit'));
        edit.onclick = () => {
          status.textContent = '';
          selectFlight(flight);
          form.elements.flightNumber.focus();
        };
        const actions = row.insertCell();
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.textContent = t('削除','Delete');
        const description = [flight.flightNumber, direction, flight.origin + ' → ' + flight.destination,
          flight.scheduledTime, flight.validFrom + ' – ' + flight.validTo, weekdays].join(' · ');
        remove.setAttribute('aria-label', remove.textContent + ' · ' + description);
        remove.onclick = async () => {
          const message = t('次の日付からこの便をシーズンダイヤから削除しますか？',
                            'Remove this row from the seasonal schedule effective');
          if (!window.confirm(message + ' ' + schedule.effective + '\n' + description)) return;
          remove.disabled = true;
          try {
            const result = await request('/delete', {id: flight.id, revision: schedule.revision});
            preview.replaceChildren();
            status.textContent = t('削除しました。適用開始 ', 'Removed. Effective from ') + result.effective;
            await load();
          } catch (error) {
            status.textContent = error.message;
            remove.disabled = false;
          }
        };
        actions.append(edit, remove);
        if (schedule.conflicts.includes(flight.id)) actions.append(' '+t('競合あり','Conflict'));
      }
      if (!schedule.flights.length) rows.insertRow().insertCell().textContent = t('保存済みの運航便はありません。','No saved schedules.');
      panel.querySelector('#seasonal-summary').textContent = schedule.source +
        ' · '+schedule.flights.length+t('件 · 保存した変更の適用開始 ',' schedules · Changes effective from ') + schedule.effective +
        (schedule.conflicts.length ? t(' · 配信元との競合あり。現在の値を確認して保存してください。',' · Conflicts with source data. Review current values before saving.') : '');
  }

  async function load(keep = '') {
    clearPeriod();
    add.disabled = true;
    schedule = null;
    rows.replaceChildren();
    selectedId = null;
    form.hidden = true;
    try {
      schedule = await request('');
      const manualExtension = document.getElementById('airport').value === 'ROR' && schedule.source === 'CSV';
      add.disabled = !manualExtension && schedule.effective > schedule.coverage.to;
      renderSchedules();
      form.elements.serviceDate.min = schedule.effective;
      form.elements.serviceDate.max = manualExtension ? '' : schedule.coverage.to;
      if (!form.elements.serviceDate.value || form.elements.serviceDate.value < schedule.effective) {
        form.elements.serviceDate.value = schedule.effective;
      }
      const flight = schedule.flights.find(row => row.id === keep);
      if (flight) selectFlight(flight);
    } catch (error) {
      status.textContent = error.message;
    }
  }

  seasonButton.onclick = () => {
    selectTab(true);
    status.textContent = '';
    load();
  };
  window.addEventListener('seasonalcsvimported', () => { if (!seasonal.hidden) load(); });
  window.managerTranslate?.(heading);window.managerTranslate?.(panel);
  addEventListener('managerlanguagechange',()=>{window.managerTranslate?.(heading);window.managerTranslate?.(panel);if(schedule)renderSchedules();});
  form.onsubmit = async event => {
    event.preventDefault();
    if (!schedule) return;
    const values = Object.fromEntries(new FormData(form));
    const {serviceDate, direction, geo, ...fields} = values;
    if ('otherGate' in fields) {
      fields.gate = fields.otherGate.trim();
      delete fields.otherGate;
    }
    fields.operatingDays = Array.from(fields.operatingDays, Number).sort();
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach(button => { button.disabled = true; });
    status.textContent = '';
    try {
      const action = event.submitter.value;
      const id = selectedId;
      const result = await request('/' + action, {id, create:id === null, direction, geo, revision:schedule.revision, fields, serviceDate});
      if (action === 'save') await load(result.id || id);
      preview.replaceChildren();
      for (const flight of result.flights) {
        const row = preview.insertRow();
        for (const cell of [flight.flightNumber, flight.direction === 'arrival' ? t('到着','Arrival') : t('出発','Departure'),
                            flight.destination, flight.time, flight.gate || '—']) row.insertCell().textContent = cell;
      }
      status.textContent = (action === 'save' ? t('保存しました。適用開始 ','Saved. Effective from ') + result.effective + '. ' : '') +
        serviceDate + t(' のプレビュー · ',' preview · ') + result.flights.length + t('便',' flights');
    } catch (error) {
      status.textContent = error.message;
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  };
})();
