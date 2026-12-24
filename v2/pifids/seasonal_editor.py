"""Administrator overrides for saved seasonal schedules."""
import hashlib
import json
import uuid
from datetime import date, timedelta

from .seasonal_csv import init_tables, planned_gate
from .operating_weeks import overlap, validate_weeks
from .store import DraftConflict
from .upstream import SCOPE, contract, local_date, project, schema_check, verify

FIELDS = ('flightNumber', 'origin', 'destination', 'validFrom', 'validTo',
          'operatingDays', 'scheduledTime', 'weeksText')


def same_operation(a, b):
    if (a['flightNumber'], a['direction']) != (b['flightNumber'], b['direction']):
        return False
    start = date.fromisoformat(max(a['validFrom'], b['validFrom']))
    end = date.fromisoformat(min(a['validTo'], b['validTo']))
    return start <= end and overlap(a, b, start, end)


def init_editor_tables(store):
    init_tables(store)
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS seasonal_edits (
            source TEXT NOT NULL, flight_id TEXT NOT NULL, effective TEXT NOT NULL,
            base TEXT NOT NULL, changes TEXT NOT NULL,
            PRIMARY KEY (source, flight_id, effective))""")
        db.execute("""CREATE TABLE IF NOT EXISTS seasonal_deletions (
            airport TEXT NOT NULL, source TEXT NOT NULL, flight_id TEXT NOT NULL,
            effective TEXT NOT NULL, PRIMARY KEY (airport, source, flight_id))""")


class SeasonalEditor:
    def __init__(self, store, airport, upstream):
        self.store, self.airport, self.upstream = store, airport, upstream
        init_editor_tables(store)

    def source_body(self, db):
        csv = db.execute('SELECT body FROM local_schedule_cache WHERE airport=?',
                         (self.airport,)).fetchone()
        if csv:
            return 'CSV', json.loads(csv[0])
        if not self.upstream:
            raise ValueError('シーズンダイヤを先に取り込んでください。')
        cached = db.execute('SELECT manifest,body FROM upstream_cache WHERE airport=?',
                            (self.airport,)).fetchone()
        if not cached:
            raise ValueError('シーズンダイヤを先に取り込んでください。')
        return 'MKM Flight Web', verify(json.loads(cached[0]), cached[1],
                                        self.upstream.require_airport(self.airport))

    def _with_manual_coverage(self, source, body, flights):
        schedule = {**body, 'flights': flights}
        if self.airport == 'ROR' and source == 'CSV':
            schedule['coverage'] = {**body['coverage'], 'to': max(
                [body['coverage']['to']] + [row['validTo'] for row in flights])}
        return schedule

    def merged(self, db, source, body, day, strict=True):
        deleted = {row[0] for row in db.execute(
            'SELECT flight_id FROM seasonal_deletions WHERE airport=? AND source=? AND effective<=?',
            (self.airport, source, day))}
        edits = {}
        for key, base, changes in db.execute(
            'SELECT flight_id,base,changes FROM seasonal_edits '
            'WHERE source=? AND effective<=? ORDER BY effective', (source, day)
        ):
            if key not in deleted:
                edits[key] = (json.loads(base), json.loads(changes))
        flights, conflicts = [], []
        for flight in body['flights']:
            if flight['id'] in deleted:
                continue
            base, changes = edits.pop(flight['id'], ({}, {}))
            conflict = any(flight.get(key) not in (base.get(key), value)
                           for key, value in changes.items())
            if conflict:
                conflicts.append(flight['id'])
            flights.append({**flight, **changes})
        for key, (base, changes) in edits.items():
            if base is None:
                if any(same_operation(changes, other) for other in flights):
                    conflicts.append(key)
                flights.append(changes)
            elif changes:
                # ROR CSV re-import may assign a new ID to the corrected time.
                # Preserve the edit and only accept a single identical replacement.
                if (self.airport == 'ROR' and source == 'CSV' and key.startswith('csv-')
                        and base.get('id') == key and set(changes) == {'scheduledTime'}):
                    expected = {**base, **changes}
                    matches = [row for row in body['flights']
                               if row['id'] not in deleted and same_operation(expected, row)]
                    if len(matches) == 1:
                        row = matches[0]
                        if (row['id'] != key and row['id'].startswith('csv-')
                                and {**expected, 'id': row['id']} == row and row in flights):
                            continue
                conflicts.append(key)
        if strict and conflicts:
            raise DraftConflict('配信元の変更と競合しています。管理者がシーズンダイヤを確認してください。')
        return self._with_manual_coverage(source, body, flights), conflicts

    def for_rollover(self, db, body, day, csv):
        source = 'CSV' if csv else 'MKM Flight Web'
        return self.merged(db, source, body, day)[0]

    def _day(self):
        return (local_date(self.store.timezone(self.airport)) + timedelta(days=1)).isoformat()

    def _state(self, db):
        source, original = self.source_body(db)
        day = self._day()
        merged, conflicts = self.merged(db, source, original, day, strict=False)
        revision = hashlib.sha256(json.dumps(
            [original, merged, conflicts, day], sort_keys=True).encode()).hexdigest()
        return source, original, merged, day, conflicts, revision

    def listing(self):
        with self.store.connect() as db:
            source, original, merged, day, conflicts, revision = self._state(db)
        return dict(source=source, effective=day, coverage=merged['coverage'],
                    conflicts=conflicts, revision=revision, flights=merged['flights'])

    def delete(self, data):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            source, _, merged, day, _, revision = self._state(db)
            if data.get('revision') != revision:
                raise DraftConflict('Schedule changed. Reload and try again.')
            flight = next((row for row in merged['flights'] if row['id'] == data.get('id')), None)
            if flight is None:
                raise ValueError('Schedule row not found.')
            db.execute('INSERT INTO seasonal_deletions (airport,source,flight_id,effective) VALUES (?,?,?,?)',
                       (self.airport, source, flight['id'], day))
            self.store.audit(db, self.airport, 'schedule.seasonal-delete', flight['flightNumber'],
                             flight, {'effective': day, 'id': flight['id']}, source=source)
            return {'id': flight['id'], 'effective': day}


    def delete_period(self, data, *, apply):
        start, end = data.get('start'), data.get('end')
        if not all(isinstance(v, str) and date.fromisoformat(v).isoformat() == v for v in (start, end)) or start > end:
            raise ValueError('Select a valid start and end date.')
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
            source, _, merged, day, _, revision = self._state(db)
            if data.get('revision') != revision:
                raise DraftConflict('Schedule changed. Reload and preview again.')
            selected, crossing = [], []
            for row in merged['flights']:
                if start <= row['validFrom'] and row['validTo'] <= end:
                    selected.append(row)
                elif row['validFrom'] <= end and start <= row['validTo']:
                    crossing.append(row)
            signature = hashlib.sha256(json.dumps([self.airport, source, revision, start, end,
                [r['id'] for r in selected]]).encode()).hexdigest()
            if apply:
                if not selected or data.get('preview') != signature:
                    raise DraftConflict('Preview the selected period again.')
                db.executemany('INSERT INTO seasonal_deletions (airport,source,flight_id,effective) VALUES (?,?,?,?)',
                               [(self.airport, source, r['id'], day) for r in selected])
                self.store.audit(db, self.airport, 'schedule.seasonal-delete-period', start + ' / ' + end,
                                 selected, {'effective': day, 'count': len(selected)}, source=source)
                return {'count': len(selected), 'effective': day}
            return {'preview': signature, 'selected': selected, 'crossing': crossing,
                    'remaining': len(merged['flights']) - len(selected), 'effective': day,
                    'affectsFuture': any(r['validTo'] >= day for r in selected)}

    def change(self, data, *, save):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            source, original, merged, day, conflicts, revision = self._state(db)
            if data.get('revision') != revision:
                raise DraftConflict('ダイヤが変更されました。再読み込みしてください。')
            key = data.get('id')
            flight = next((r for r in original['flights'] if r['id'] == key), None)
            prior = next((r for r in merged['flights'] if r['id'] == key), None)
            fields = data.get('fields')
            creating = data.get('create') is True
            if creating and key is not None:
                raise ValueError('追加する便の指定が不正です。')
            if (not creating and prior is None) or not isinstance(fields, dict) or set(fields) - {'gate'} != set(FIELDS):
                raise ValueError('編集する便と項目を確認してください。')
            item_schema = contract({'product': 'pi-fids'}, 'release')['properties']['flights']['items']
            for field, value in fields.items():
                if field == 'gate':
                    direction = data.get('direction') if creating else prior['direction']
                    planned_gate(value, self.airport, direction)
                elif field == 'weeksText':
                    fields[field] = validate_weeks(value)
                else:
                    schema_check(value, item_schema['properties'][field])
            local = flight is None
            if creating:
                direction = data.get('direction')
                geo = data.get('geo', '')
                schema_check(direction, item_schema['properties']['direction'])
                schema_check(geo, item_schema['properties']['geo'])
                extends_csv = (self.airport == 'ROR' and source == 'CSV'
                               and fields['validTo'] > original['coverage']['to'])
                key = ('local-ext-' if extends_csv else 'local-') + uuid.uuid4().hex
                flight = dict(id=key, direction=direction, airlineCode=fields['flightNumber'][:2],
                              geo=geo, status='NA')
                if fields['validTo'] < day:
                    raise ValueError('適用終了日は次回の日次展開以降を指定してください。')
            elif local:
                flight = prior
            if not creating and 'gate' not in fields and 'gate' in prior:
                fields['gate'] = prior['gate']
            changed = {**flight, **fields}
            can_extend = local and self.airport == 'ROR' and source == 'CSV'
            if (not changed['flightNumber'].startswith(flight['airlineCode'])
                    or changed['origin' if flight['direction']=='departure' else 'destination'] != self.airport
                    or not original['coverage']['from'] <= changed['validFrom'] <= changed['validTo']
                    or (not can_extend and changed['validTo'] > merged['coverage']['to'])):
                raise ValueError('航空会社コード、空港またはダイヤの有効期間を確認してください。')
            if any(other['id'] != key and same_operation(other, changed) for other in merged['flights']):
                raise ValueError('同一便の運航日が重複しています。')
            flights = [changed if r['id'] == key else r for r in merged['flights']]
            if creating:
                flights.append(changed)
            candidate = self._with_manual_coverage(source, merged, flights)
            preview_date = data.get('serviceDate')
            if not isinstance(preview_date, str) or preview_date < day:
                raise ValueError('プレビュー日は適用開始日以降を指定してください。')
            rows = project(candidate, preview_date)
            if save:
                changes = {k:v for k,v in fields.items() if v != flight.get(k, '')}
                db.execute('INSERT OR REPLACE INTO seasonal_edits VALUES (?,?,?,?,?)',
                           (source, key, day, json.dumps(None if local else flight), json.dumps(changed if local else changes)))
                self.store.audit(db, self.airport, 'schedule.seasonal-add' if creating else 'schedule.seasonal-edit',
                                 changed['flightNumber'], prior,
                                 {'effective':day, 'flight':changed}, source=source)
            return dict(id=key, flights=rows, effective=day)
