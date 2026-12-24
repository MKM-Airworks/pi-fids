from test_ror_panel import Trial,registry,write_private,r,PLAN
from pifids import ror_devices as d
from unittest.mock import patch
import json,hashlib
class Spare(Trial):
 def setUp(self):
    super().setUp()
    self.off=set()
    self.bad=set()
    def mock(t,target,move=False,emergency=False):
        if t in self.off:return None
        if t in self.bad:return False
        if target=='return-check':return True
        if move:
            if t==self.fail:return False
            self.src[t]=target
        return self.src[t]==target
    for m in [patch.object(r,'batch',d.batch),patch.object(d,'device',mock)]:
        m.start();self.addCleanup(m.stop)
 def test_missing_pilot(self):
    self.off={'RORFCA14'}
    self.b.execute('switch','')
    self.assertEqual(self.b.state['pilotId'],'RORFCA01')
    self.b.execute('continue','')
    self.assertEqual(list(self.src.values()).count('02'),23)
    self.assertEqual(self.b.state['skipped'],['RORFCA14'])
    self.b.execute('return','')
    self.assertEqual(self.b.state['step'],'partial')
    self.assertEqual(set(self.src.values()),{'01'})
 def test_none(self):
    self.off=set(PLAN)
    with self.assertRaisesRegex(ValueError,'terminals'):self.b.execute('switch','')
    self.assertEqual(r.role(self.a.db),'primary')
 def test_midway(self):
    self.b.execute('switch','')
    self.off={'RORFCA06'}
    self.b.execute('continue','')
    self.assertEqual(self.b.state['skipped'],['RORFCA06'])
    self.off.clear()
    self.b.execute('return','')
    self.assertEqual(self.b.state['skipped'],[])
 def test_bad(self):
    self.bad={'RORFCA01'}
    with self.assertRaisesRegex(ValueError,'terminals'):self.b.execute('switch','')
 def test_strict(self):
    self.off={'RORFCA14'}
    with self.assertRaisesRegex(ValueError,'terminals'):self.b.devices('02',list(PLAN),True,True)
 def add(self,name):
    registry.save_terminal(self.a.store,dict(airport='ROR',displayId=name,name=name,usage='signage'))
    path=self.a.d/'lan-auth.json'
    cfg=json.loads(path.read_bytes())
    cfg['terminals'][name]=hashlib.sha256(name.encode()).hexdigest()
    write_private(path,cfg)
 def test_spare_offline(self):
    self.add('RORFSPRE')
    self.test_roundtrip()
    self.assertEqual(len(self.src),24)
 def test_unexpected(self):
    self.add('RORFSPRE')
    self.add('UNKNOWN')
    with self.assertRaisesRegex(ValueError,'inventory'):self.b.execute('switch','')
 def test_missing(self):
    self.add('RORFSPRE')
    with self.a.store.connect() as db:db.execute("delete from terminals where display_id='RORFCA14'")
    with self.assertRaisesRegex(ValueError,'inventory'):self.b.execute('switch','')

import unittest
class Status(unittest.TestCase):
 def test_only_timeout(self):
    prefix='ssh: connect to host 192.0.2.24 port 2222: '
    self.assertTrue(d.connection_timeout('RORFCA14',prefix+'Connection timed out\r\n'))
    for msg in ['Permission denied','Host key verification failed',prefix+'Connection refused','']:
        self.assertFalse(d.connection_timeout('RORFCA14',msg))
    with patch.object(d,'request',side_effect=d.NoReply) as check:
        self.assertIsNone(d.device('RORFCA14','01'))
        self.assertEqual(check.call_count,2)
    with patch.object(d,'request',side_effect=ValueError('identity')):
        self.assertIs(d.device('RORFCA14','01'),False)
 def test_uncertain_after_command(self):
    with patch.object(d,'request',side_effect=[dict(source='http://192.0.2.111:8805',online=True),None,d.NoReply()]):
        self.assertIs(d.device('RORFCA14','02',True),False)
