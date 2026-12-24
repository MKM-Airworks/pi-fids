import secrets
import json,tempfile,shutil,hashlib,unittest,time,threading,os
from pathlib import Path
from unittest.mock import patch
from pifids import ror_switch as r,registry
from pifids.security import Security,write_private
from pifids.backup import Backups
from pifids.ror_devices import matches,PLAN
from pifids.store import Store
from datetime import datetime,timezone
class Trial(unittest.TestCase):
 def setUp(self):
    tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
    pair_key=secrets.token_hex(32)
    terminal_ids={t:secrets.token_hex(32) for t in PLAN}
    def setup(num,role):
        d=Path(tmp.name)/num
        store=Store(d/'manager.sqlite')
        registry.init(store)
        with store.connect() as db:
            db.executemany("insert into terminals values('ROR',?,?)",[(t,t) for t in PLAN])
            db.executemany("insert into displays values('ROR',?,'board','',1)",[(t,) for t in PLAN])
        write_private(d/'lan-auth.json',dict(airport='ROR',username='admin',salt=secrets.token_hex(16),passwordHash=secrets.token_hex(32),terminals=terminal_ids))
        write_private(d/'manager-identity.json',{'role':role})
        write_private(d/'cutover-staging/ROR-20261219/site.json',dict(displays=PLAN))
        write_private(d/'ror-panel-key.json',dict(key=pair_key))
        return r.RorSwitch(store,num)
    a=self.a=setup('01','primary');b=self.b=setup('02','standby')
    self.src={t:'01' for t in PLAN}
    self.fail=None
    def batch(ids,target,progress,move,emergency):
        if move:
            assert r.role((a if target=='01' else b).db)=='primary'
            assert r.role((b if target=='01' else a).db)=='standby' or emergency
            for t in ids:
                if t==self.fail:break
                self.src[t]=target
        done=[t for t in ids if target=='return-check' or self.src[t]==target]
        progress(done,[t for t in ids if t not in done])
        return done
    def fetch():
        bk=Backups(a.store,Security(a.d/'lan-auth.json'))
        file=bk.path(bk.create()['id'])
        root=b.inbox.root;root.mkdir(exist_ok=True)
        shutil.copy(file,root/'manager-backup.zip')
        write_private(root/'receipt.json',dict(airport='ROR',sourceHost='ROR-FIDS-01',receivedAt=datetime.now(timezone.utc).isoformat(),sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
        return b.inbox.prepare()
    b.inbox.fetch=fetch
    b.rpc=a.dispatch
    a.rpc=b.dispatch
    for m in [patch.object(r,'capable',lambda:list(PLAN)),patch.object(r,'batch',batch),patch.object(r,'check_ntp',lambda _:None)]:
        m.start();self.addCleanup(m.stop)
 def test_roundtrip(self):
    a,b=self.a,self.b
    old=r.stamp(b.db)
    b.execute('check','')
    b.execute('switch','')
    self.assertEqual(b.state['phase'],'pilot')
    self.assertEqual(list(self.src.values()).count('02'),1)
    self.assertTrue(a.hold() and b.hold())
    self.assertNotEqual(b.feed_store().path,b.store.path)
    self.assertEqual(b.feed_store().feed('ROR',r.PILOT)['control']['displayId'],r.PILOT)
    b.execute('continue','')
    self.assertEqual(set(self.src.values()),{'02'})
    b.execute('return','')
    self.assertEqual(set(self.src.values()),{'01'})
    self.assertEqual(old,r.stamp(b.db))
    self.assertFalse(a.hold() or b.hold())
 def test_stop_partial(self):
    self.b.execute('switch','')
    self.fail='RORFCA01'
    self.b.run('continue','')
    self.assertEqual(self.b.state['error'],'terminals')
    self.fail=None
    self.b.execute('return','')
    self.assertFalse(self.a.hold())
 def test_stale(self):
    with self.assertRaises(ValueError):self.b.submit('switch','expired','admin')
    with self.assertRaises(ValueError):self.b.submit('continue','start','admin')
    with self.assertRaises(ValueError):self.b.submit('emergency','start','admin')
    with self.assertRaises(ValueError):self.a.submit('emergency','start','admin')
 def test_failure_before_switch(self):
    self.b.inbox.fetch=lambda:None
    self.b.run('switch','')
    self.assertFalse(self.a.hold() or self.b.hold())
    self.assertEqual(r.role(self.a.db),'primary')
 def test_emergency(self):
    sha=self.b.inbox.fetch()['sha256']
    with patch.object(r.socket,'create_connection',side_effect=OSError):
        self.b.execute('emergency',sha)
    self.assertEqual(self.b.state['phase'],'emergency')
    self.assertNotIn('return',self.b.allowed('emergency'))
 def test_online_source_refused(self):
    sha=self.b.inbox.fetch()['sha256']
    with patch.object(r.socket,'create_connection'):
        with self.assertRaisesRegex(ValueError,'reachable'):self.b.execute('emergency',sha)
    self.assertEqual(r.role(self.b.db),'standby')
 def test_legacy_emergency_refused(self):
    sha=self.b.inbox.fetch()['sha256']
    with self.assertRaisesRegex(ValueError,'DVC update required'):
        self.b.submit('emergency',self.b.state['rev'],'admin',sha,True,True)
    self.assertEqual(r.role(self.b.db),'standby')
 def test_changed_source_blocks_return(self):
    self.b.execute('switch','')
    with self.a.store.connect() as db:
        db.execute("update state set version=version+1 where airport='ROR'")
    with self.assertRaisesRegex(ValueError,'changed'):self.b.execute('return','')
    self.assertEqual(r.role(self.b.db),'primary')
    self.assertEqual(r.role(self.a.db),'standby')
 def test_restart_during_pilot(self):
    self.b.execute('switch','')
    resume=r.RorSwitch(self.b.store,'02')
    resume.rpc=self.a.dispatch
    self.assertEqual(resume.state['phase'],'pilot')
    self.assertEqual(r.stamp(Path(resume.feed_store().path)),r.stamp(self.a.db))
    resume.execute('return','')
    self.assertFalse(resume.hold())
 def test_bad_generation(self):
    self.b.inbox.fetch()
    with self.assertRaisesRegex(ValueError,'generation'):self.b.stage('negative',secrets.token_hex(32))
 def test_dvc_validation(self):
    s=dict(online=True,ageSeconds=1,source='http://192.0.2.112:8805',ntpSource='192.0.2.112,0x8',manager=dict(host='ROR-FIDS-02',role='primary'))
    self.assertTrue(matches(s,'02'))
    for change in [dict(ageSeconds=23),dict(online=False),dict(ntpSource='192.0.2.111,0x8'),dict(manager=dict(host='ROR-FIDS-02',role='standby'))]:
        self.assertFalse(matches(dict(s,**change),'02'))
if __name__=='__main__' :unittest.main()
