import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from pifids.store import Store,DraftConflict
from pifids.seasonal_csv import parse,preview,import_draft
from pifids.daily import DailySchedules
HEADER='carrier,number,movement,origin,destination,geo,validFrom,validTo,daysText,time,sta,codeshares\n'
CSV=HEADER+'UA,158,DEP,ROR,GUM,INTL,2026-10-01,2026-10-31,1234567,02:05,,\nUA,157,ARR,GUM,ROR,INTL,2026-10-01,2026-10-31,1234567,,00:50,\n'
class CsvTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'manager.sqlite');self.store.configure_site('ROR','Pacific/Palau')
        self.data={'airport':'ROR','csv':CSV,'serviceDate':'2026-10-05','expectedDraftRevision':0}
    def test_bom_direction_and_preview_do_not_write(self):
        result=preview(self.store,{**self.data,'csv':'\ufeff'+CSV})
        self.assertEqual(result['scheduleCount'],2)
        self.assertEqual([(r['flightNumber'],r['destination'],r['time']) for r in result['flights']],[('UA157','GUM','00:50'),('UA158','GUM','02:05')])
        self.assertTrue(all(row['geo']=='INTL' for row in result['flights']))
        self.assertEqual(self.store.read('ROR')['draft'],[])
    def test_wrong_scope_bad_time_days_and_overlap_rejected(self):
        for raw in [CSV.replace(',ROR,',',SHI,'),CSV.replace('02:05','24:05'),CSV.replace('1234567','11'),CSV+CSV.splitlines()[1]+'\n',CSV.replace('2026-10-31','2026-09-30')]:
            with self.assertRaises(ValueError):parse(raw,'ROR','Pacific/Palau')
    def test_conflict_atomicity_and_local_audit(self):
        self.store.add({'airport':'ROR','flightNumber':'LOCAL','destination':'GUM','serviceDate':'2026-10-05','time':'12:00'})
        with self.assertRaises(DraftConflict):import_draft(self.store,self.data)
        self.assertEqual(len(self.store.read('ROR')['draft']),1)
        import_draft(self.store,{**self.data,'expectedDraftRevision':self.store.read('ROR')['draftRevision']})
        self.assertEqual(len(self.store.read('ROR')['draft']),3)
        self.assertEqual(self.store.read('ROR')['flights'],[])
        self.assertEqual(self.store.audit_records('ROR')[0]['source'],'CSV seasonal schedule')
    def test_offline_previous_evening_and_midnight_generation(self):
        import_draft(self.store,self.data);self.store.publish('ROR')
        with self.store.connect() as db:db.execute('INSERT INTO board_settings VALUES (?,?,?)',('ROR','display',json.dumps({'departureShowMinutes':360})))
        daily=DailySchedules(self.store)
        # Manager horizon is independent of the passenger board's six-hour window.
        for instant, expected in [('00:49:59', []), ('00:50:00', ['UA157']),
                                   ('02:04:59', ['UA157']), ('02:05:00', ['UA157','UA158'])]:
            daily.step(datetime.fromisoformat('2026-10-05T'+instant+'+09:00'))
            rows=self.store.read('ROR')['flights']
            self.assertEqual(sorted(r['flightNumber'] for r in rows if r['serviceDate']=='2026-10-07'),expected)
        daily.step(datetime.fromisoformat('2026-10-06T00:00:00+09:00'))
        rows=self.store.read('ROR')['flights']
        self.assertEqual({r['serviceDate'] for r in rows},{'2026-10-06','2026-10-07'})
        self.assertEqual(len(rows),4)

    def test_add_preview_save_edit_and_rollover(self):
        from pifids.seasonal_editor import SeasonalEditor
        import_draft(self.store, self.data)
        editor = SeasonalEditor(self.store, 'ROR', None)
        editor._day = lambda: '2026-10-06'
        fields = dict(flightNumber='UA159', origin='GUM', destination='ROR',
                      validFrom='2026-10-06', validTo='2026-10-31', operatingDays=[2],
                      scheduledTime='07:20', weeksText='')
        payload = dict(create=True, direction='arrival', geo='INTL', fields=fields,
                       serviceDate='2026-10-06', revision=editor.listing()['revision'])
        before = self.store.read('ROR')
        self.assertEqual(len(editor.change(payload, save=False)['flights']), 3)
        self.assertEqual(len(editor.listing()['flights']), 2)
        key = editor.change(payload, save=True)['id']
        with self.assertRaises(DraftConflict):
            editor.change(payload, save=True)
        state = editor.listing()
        with self.assertRaisesRegex(ValueError, '重複'):
            editor.change(dict(payload, revision=state['revision']), save=True)
        editor.change(dict(payload, create=False, id=key, revision=state['revision'],
                           fields=dict(fields, scheduledTime='09:30')), save=True)
        self.assertEqual(self.store.read('ROR')['draft'], before['draft'])
        self.assertEqual(self.store.read('ROR')['flights'], before['flights'])
        with self.store.connect() as db:
            source, body = editor.source_body(db)
            self.assertEqual(len(editor.for_rollover(db, body, '2026-10-05', True)['flights']), 2)
            future = editor.for_rollover(db, body, '2026-10-06', True)
        from pifids.upstream import project
        added = next(row for row in project(future, '2026-10-06') if row['flightNumber']=='UA159')
        self.assertEqual((added['time'], added['direction'], added['geo']), ('09:30', 'arrival', 'INTL'))
        self.assertFalse(any(r['flightNumber']=='UA159' for r in project(future, '2026-10-07')))

    def test_seasonal_cache_survives_validated_backup_restore(self):
        from pifids.security import Security,write_private,password_hash
        from pifids.backup import Backups,inspect_archive
        import_draft(self.store,self.data);self.store.publish('ROR');DailySchedules(self.store)
        root=Path(self.temp.name);salt='01'*16;auth=root/'auth.json'
        write_private(auth,{'airport':'ROR','timezone':'Pacific/Palau','username':'admin','salt':salt,'passwordHash':password_hash('synthetic-password',salt),'terminals':{}})
        backups=Backups(self.store,Security(auth));result=backups.create();folder=root/'restored'
        inspect_archive(backups.path(result['id']),'ROR',folder)
        restored=Store(folder/'manager.sqlite');DailySchedules(restored).step(datetime.fromisoformat('2026-10-06T00:00:00+09:00'))
        self.assertEqual({r['serviceDate'] for r in restored.read('ROR')['flights']},{'2026-10-06','2026-10-07'})

    def test_reimport_keeps_prepared_future_operator_changes(self):
        import_draft(self.store,self.data);self.store.publish('ROR')
        with self.store.connect() as db:db.execute('INSERT INTO board_settings VALUES (?,?,?)',('ROR','display',json.dumps({'departureShowMinutes':360})))
        DailySchedules(self.store).step(datetime.fromisoformat('2026-10-05T20:05:00+09:00'))
        current=self.store.read('ROR');future=next(r for r in current['draft'] if r['serviceDate']=='2026-10-06')
        self.store.change_flight({**future,'gate':'7','expectedDraftRevision':current['draftRevision']})
        import_draft(self.store,{**self.data,'expectedDraftRevision':self.store.read('ROR')['draftRevision']})
        self.assertEqual(next(r for r in self.store.read('ROR')['draft'] if r['serviceDate']=='2026-10-06')['gate'],'7')
