"""Preview and delete one local directory entry, without editing flight data."""
import hashlib
import json
import re

from . import airline_names, airport_names


def references(row, kind, code):
    if kind == 'airport':
        return code in (row.get('airport'), row.get('origin'), row.get('destination'))
    shares = row.get('codeshareFlights') or row.get('codeshares') or []
    if isinstance(shares, str):
        shares = re.split('[,;]', shares)
    numbers = [row.get('flightNumber', '')] + list(shares)
    return row.get('airlineCode') == code or any(
        re.fullmatch(re.escape(code) + r'[0-9]{1,5}[A-Z]?', n.replace(' ', '').upper())
        for n in numbers if isinstance(n, str))


def process(store, editor, data, apply):
    airport, kind, code = data.get('airport'), data.get('kind'), data.get('code')
    directory = {'airline': airline_names, 'airport': airport_names}.get(kind)
    if directory is None or not isinstance(code, str):
        raise ValueError('Invalid directory or code')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        entries = directory.read(db, airport)
        if code not in entries:
            raise ValueError('Code no longer registered')
        draft, published = db.execute('SELECT draft,published FROM state WHERE airport=?',
                                      (airport,)).fetchone()
        seasonal = []
        cached = db.execute('SELECT 1 FROM local_schedule_cache WHERE airport=?', (airport,)).fetchone()
        if not cached and editor.upstream:
            cached = db.execute('SELECT 1 FROM upstream_cache WHERE airport=?', (airport,)).fetchone()
        if cached:
            source, body = editor.source_body(db)
            merged, _ = editor.merged(db, source, body, editor._day(), strict=False)
            seasonal = merged['flights']
        groups = (json.loads(draft), json.loads(published), seasonal)
        usage = {label: sum(references(row, kind, code) for row in group)
                 for label, group in zip(('draft', 'published', 'seasonal'), groups)}
        signature = hashlib.sha256(json.dumps([airport, kind, code, entries[code], usage],
                                               sort_keys=True).encode()).hexdigest()
        if not apply:
            return {'preview': signature, 'usage': usage}
        if data.get('preview') != signature:
            raise ValueError('Entry or usage changed. Preview again.')
        old = entries.pop(code)
        directory.write(db, airport, entries)
        db.execute('UPDATE state SET version=version+1 WHERE airport=?', (airport,))
        store.audit(db, airport, kind+'.directory-delete', code, old, None)
        return {'ok': True}
