"""Explicit local seasonal imports, separate from authenticated Web releases."""
import csv
import hashlib
import io
import json
import re
from datetime import date
from . import sites
from .store import DraftConflict
from .upstream import project
from .operating_weeks import overlap, validate_weeks

MAX_BYTES=128*1024
COLUMNS=('carrier','number','movement','origin','destination','geo','validFrom','validTo','daysText','time','sta','codeshares','weeksText','gate')
FIELDS=set(COLUMNS)
GUIDE_PREFIX='# '
GUIDE=(
    '# シーズンダイヤCSV / Seasonal schedule CSV',
    '# 正式な列見出しから読み込みます / Import starts at the schedule column headers.',
    '# 見出しを残し次の行から入力 / Keep the header and enter schedules beneath it.',
    '# carrier: 航空会社コード / airline code (HB). number: 便番号 / flight number (8235).',
    '# movement: DEP=出発/departure; ARR=到着/arrival. origin/destination: 空港3文字 / airport codes.',
    '# geo: DOM=国内/domestic; INTL=国際/international.',
    '# validFrom/validTo: YYYY-MM-DD. daysText: 1=月/Mon … 7=日/Sun (15=月・金/Mon and Fri).',
    '# time: 出発定刻 / STD; sta: 到着定刻 / STA. HH:MM. codeshares: 便名をセミコロンで区切る / separate flight numbers with semicolons.',
    '# weeksText: 月内の週（日曜始まり・月初を含む週が第1週） / Sunday-start calendar weeks; blank = every week.',
    '# gate: 出発便の予定ゲート（空欄可） / Optional departure gate. ROR: 1-6.',
    '# 入力例 / Example: HB,8235,ARR,HKG,ROR,INTL,2026-11-01,2026-11-30,15,,19:45,,135,',
    '# 入力例 / Example: HB,8236,DEP,ROR,HKG,INTL,2026-11-01,2026-11-30,3,20:45,,,24,1',
    '# 日付指定便は開始日と終了日を同じ日に / For a date-specific flight use the same start and end date.',
)


def planned_gate(value, airport, direction):
    if not isinstance(value, str) or len(value) > 20:
        raise ValueError('Invalid departure gate')
    if value and direction != 'departure':
        raise ValueError('Gate is for departures only')
    if value and airport == 'ROR' and value not in ('1','2','3','4','5','6'):
        raise ValueError('ROR departure gate must be 1 through 6')
    return value


def template():
    buffer=io.StringIO()
    for line in GUIDE:
        buffer.write(line+'\r\n')
    csv.writer(buffer).writerow(COLUMNS)
    return buffer.getvalue().encode('utf-8-sig')


def init_tables(store):
    with store.connect() as db:
        db.execute('CREATE TABLE IF NOT EXISTS local_schedule_cache (airport TEXT PRIMARY KEY,body TEXT NOT NULL,flight_ids TEXT NOT NULL,service_date TEXT NOT NULL,baseline TEXT NOT NULL)')

def parse(text,airport,zone):
    sites.airport_code(airport);sites.timezone_name(zone)
    if not isinstance(text,str) or not 0<len(text.encode('utf-8'))<=MAX_BYTES:raise ValueError('CSV must be UTF-8 and at most 128 KB')
    stream=io.StringIO(text.lstrip('\ufeff'), newline='')
    header_reader=csv.reader(stream)
    canonical={name.lower():name for name in COLUMNS}
    for fields in header_reader:
        fields=[canonical.get(field.strip().lower(),field) for field in fields]
        columns=set(fields)
        if FIELDS-{'weeksText','gate'} <= columns <= FIELDS and len(fields)==len(columns):
            break
    else:
        raise ValueError('Use the MKM Flight Web seasonal CSV columns')
    first_data=header_reader.line_num
    reader=csv.DictReader(stream,fieldnames=fields,strict=True)
    flights=[];groups={}
    try:
        for row in reader:
            if not any((value or '').strip() for key,value in row.items() if key is not None) and not any(value.strip() for value in row.get(None, [])):
                continue
            if len(flights)>=1000 or None in row or any(value is None for value in row.values()):raise ValueError('Invalid CSV row or too many schedules')
            row={key:value.strip() for key,value in row.items()}
            if row['geo'] not in ('','DOM','INTL'):raise ValueError('Geo must be DOM or INTL')
            direction={'DEP':'departure','ARR':'arrival'}.get(row['movement'])
            if not direction:raise ValueError('Movement must be DEP or ARR')
            gate = planned_gate(row.pop('gate', ''), airport, direction)
            for key in ('origin','destination'):sites.airport_code(row[key])
            if row['origin' if direction=='departure' else 'destination']!=airport:raise ValueError('CSV airport differs from installation')
            if not re.fullmatch('[A-Z0-9]{2,3}',row['carrier']) or not re.fullmatch('[0-9]{1,5}[A-Z]?',row['number']):raise ValueError('Invalid airline or flight number')
            start=date.fromisoformat(row['validFrom']);end=date.fromisoformat(row['validTo'])
            if start.isoformat()!=row['validFrom'] or end.isoformat()!=row['validTo'] or start>end:raise ValueError('Invalid schedule validity')
            if not re.fullmatch('[1-7]{1,7}',row['daysText']) or len(set(row['daysText']))!=len(row['daysText']):raise ValueError('Operating days must use 1 (Monday) through 7 (Sunday)')
            time=row['time'] if direction=='departure' else row['sta']
            if not re.fullmatch('(?:[01][0-9]|2[0-3]):[0-5][0-9]',time):raise ValueError('Invalid scheduled time')
            days=sorted(map(int,row['daysText']))
            weeks=validate_weeks(row.pop('weeksText',''))
            if weeks:row['weeksText']=weeks
            rule={'operatingDays':days,'weeksText':weeks}
            number=row['carrier']+row['number']
            for prior in groups.get((direction,number),[]):
                first=max(start,date.fromisoformat(prior['validFrom']));last=min(end,date.fromisoformat(prior['validTo']))
                if first<=last and overlap(rule,prior,first,last):raise ValueError('Overlapping schedules for '+number)
            flight={'id':'csv-'+hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()[:32],'flightNumber':number,'airlineCode':row['carrier'],'direction':direction,'origin':row['origin'],'destination':row['destination'],'validFrom':row['validFrom'],'validTo':row['validTo'],**rule,'scheduledTime':time,'status':'NA','timeStatus':'','boardingStatus':'','codeshares':row['codeshares'],'geo':row['geo']}
            if gate: flight['gate'] = gate
            flights.append(flight);groups.setdefault((direction,number),[]).append(flight)
    except (csv.Error,ValueError) as error:raise ValueError('CSV row '+str(first_data+reader.line_num)+': '+str(error)) from None
    if not flights:raise ValueError('CSV has no schedules')
    return {'organizationId':'local-csv','airportId':airport,'product':'pi-fids','stationAirport':airport,'timezone':zone,'coverage':{'from':min(r['validFrom'] for r in flights),'to':max(r['validTo'] for r in flights)},'flights':flights}

def merge_ror_months(previous, incoming):
    """Replace rows belonging to the incoming months; keep other service months."""
    if not previous:
        return incoming
    first = incoming['coverage']['from'][:7]
    last = incoming['coverage']['to'][:7]
    retained = []
    for row in previous['flights']:
        start, end = row['validFrom'][:7], row['validTo'][:7]
        if end < first or start > last:
            retained.append(row)
        elif start < first or end > last:
            raise ValueError('An existing schedule spans the replacement month. Review the CSV coverage.')
    flights = retained + incoming['flights']
    return {**incoming, 'flights': flights, 'coverage': {
        'from': min(row['validFrom'] for row in flights),
        'to': max(row['validTo'] for row in flights)}}


def restore_reimported_rows(db, airport, flights):
    """A committed ROR month import starts a new schedule for each resubmitted deleted row."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='seasonal_deletions'").fetchone():
        return 0
    removed = {row[0] for row in db.execute(
        "SELECT flight_id FROM seasonal_deletions WHERE airport=? AND source='CSV'", (airport,))}
    restored = [(airport, row['id']) for row in flights if row['id'] in removed]
    # Overrides on a deleted base row belong to its previous registration.
    db.executemany("DELETE FROM seasonal_edits WHERE source='CSV' AND flight_id=?",
                   [(key,) for _, key in restored])
    db.executemany("DELETE FROM seasonal_deletions WHERE airport=? AND source='CSV' AND flight_id=?", restored)
    return len(restored)


def reconcile_manual_extensions(db, airport, incoming):
    """Adopt an identical service pattern from CSV without duplicating the manual row."""
    from .seasonal_editor import same_operation
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='seasonal_edits'").fetchone():
        return
    latest = {}
    for key, effective, changes in db.execute("""
        SELECT e.flight_id, e.effective, e.changes FROM seasonal_edits e
        WHERE e.source='CSV' AND e.flight_id LIKE 'local-%'
          AND e.base='null'
          AND NOT EXISTS (SELECT 1 FROM seasonal_deletions d WHERE d.airport=?
              AND d.source=e.source AND d.flight_id=e.flight_id)
        ORDER BY e.effective""", (airport,)):
        latest[key] = effective, json.loads(changes)
    pattern = ('origin', 'destination', 'validFrom', 'validTo', 'operatingDays', 'weeksText', 'scheduledTime')
    for key, (effective, manual) in latest.items():
        matches = [r for r in incoming['flights'] if same_operation(r, manual)]
        if not matches:
            continue
        if len(matches) != 1 or any(matches[0].get(k) != manual.get(k) for k in pattern):
            raise ValueError('CSV overlaps manually added ' + manual['flightNumber'] +
                             '. Review the validity dates, days, route and time before importing.')
        db.execute('INSERT INTO seasonal_deletions VALUES (?,?,?,?)', (airport, 'CSV', key, effective))


def future_month(airport, body, zone):
    from .upstream import local_date
    return airport == 'ROR' and body['coverage']['from'][:7] > local_date(zone).isoformat()[:7]


def preview(store,data):
    airport=data.get('airport');store.read(airport)
    body=parse(data.get('csv'),airport,store.timezone(airport))
    day=data.get('serviceDate')
    if future_month(airport,body,store.timezone(airport)) and day and not body['coverage']['from'] <= day <= body['coverage']['to']:
        day=body['coverage']['from']
    flights=project(body,day)
    return {'previewDate':day,'coverage':body['coverage'],'scheduleCount':len(body['flights']),
            'arrivals':sum(f['direction']=='arrival' for f in body['flights']),
            'departures':sum(f['direction']=='departure' for f in body['flights']),
            'missingGates':sum(f['direction']=='departure' and not f.get('gate') for f in body['flights']),'flights':flights,'source':'CSV seasonal schedule',
            'seasonalOnly':future_month(airport,body,store.timezone(airport))}

def import_draft(store,data):
    airport=data.get('airport');store.read(airport);init_tables(store)
    body=parse(data.get('csv'),airport,store.timezone(airport));day=data.get('serviceDate');fresh=project(body,day)
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        draft,revision=db.execute('SELECT draft,draft_revision FROM state WHERE airport=?',(airport,)).fetchone()
        if data.get('expectedDraftRevision')!=revision:raise DraftConflict('Draft changed. Review it again before importing.')
        old=db.execute('SELECT flight_ids,service_date,baseline FROM local_schedule_cache WHERE airport=?',(airport,)).fetchone()
        if not old:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='upstream_imports'").fetchone()
            old=db.execute('SELECT flight_ids,service_date,baseline FROM upstream_imports WHERE airport=?',(airport,)).fetchone() if exists else None
        incoming_count = len(body['flights'])
        seasonal_only = future_month(airport, body, store.timezone(airport))
        if airport == 'ROR':
            cached = db.execute('SELECT body FROM local_schedule_cache WHERE airport=?', (airport,)).fetchone()
            if seasonal_only and not cached and old:
                raise ValueError('An active Web schedule is in use. Import its current CSV before staging a future CSV.')
            restore_reimported_rows(db, airport, body['flights'])
            reconcile_manual_extensions(db, airport, body)
            body = merge_ror_months(json.loads(cached[0]) if cached else None, body)
        if seasonal_only:
            from .upstream import local_date
            # The active day and its IDs/baseline belong to daily generation, not the preview date.
            db.execute("""INSERT INTO local_schedule_cache VALUES (?,?,?,?,?)
                       ON CONFLICT(airport) DO UPDATE SET body=excluded.body""",
                       (airport, json.dumps(body), '[]', local_date(store.timezone(airport)).isoformat(), '[]'))
            db.execute('UPDATE state SET draft_revision=draft_revision+1 WHERE airport=?', (airport,))
            store.audit(db,airport,'schedule.csv-stage',day,None,{'scheduleCount':incoming_count},source='CSV seasonal schedule')
            return {'ok':True,'scheduleCount':incoming_count,'seasonalOnly':True}
        ids=set(json.loads(old[0])) if old else set();rows=json.loads(draft)
        from .daily import carryovers,operation_key
        existing=[r for r in rows if r['id'] in ids]
        by_operation={operation_key(r):r for r in existing}
        baseline={operation_key(r):r for r in json.loads(old[2])} if old else {}
        future_days=sorted({r['serviceDate'] for r in existing if r['serviceDate']>day and body['coverage']['from']<=r['serviceDate']<=body['coverage']['to']})
        for future_day in future_days:
            fresh.extend(row for row in project(body,future_day) if (row['direction'],row['flightNumber'],row['serviceDate']) in by_operation)
        raw_baseline=json.loads(json.dumps(fresh))
        for row in fresh:
            prior=by_operation.get(operation_key(row),{})
            for key in ('airlineLogo','languages'):
                if key in prior:row[key]=prior[key]
            for key in ('estimatedTime','estimatedDate','actualTime','actualDate','gate','belt','remark','codeshareFlights'):
                if key in prior and prior[key]!=baseline.get(operation_key(row),{}).get(key):row[key]=prior[key]
        fresh=carryovers(db,airport,existing,day,store.timezone(airport))+fresh
        manual=[r for r in rows if r['id'] not in ids]
        if {(r['direction'],r['flightNumber'],r['serviceDate']) for r in manual}&{(r['direction'],r['flightNumber'],r['serviceDate']) for r in fresh}:raise DraftConflict('A local flight conflicts with the CSV schedule')
        if len(manual)+len(fresh)>100:raise ValueError('Current FIDS limit: 100 flights')
        db.execute('INSERT INTO local_schedule_cache VALUES (?,?,?,?,?) ON CONFLICT(airport) DO UPDATE SET body=excluded.body,flight_ids=excluded.flight_ids,service_date=excluded.service_date,baseline=excluded.baseline',(airport,json.dumps(body),json.dumps([r['id'] for r in fresh]),day,json.dumps(raw_baseline)))
        db.execute('UPDATE state SET draft=?,draft_revision=draft_revision+1 WHERE airport=?',(json.dumps(manual+fresh),airport))
        store.audit(db,airport,'schedule.csv-import',day,rows,manual+fresh,source='CSV seasonal schedule')
    return {'ok':True,'scheduleCount':incoming_count,'flightCount':len(fresh)}
