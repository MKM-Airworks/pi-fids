import unittest
from unittest.mock import patch
import test_ror_spare as test25
from pifids import ror_switch as r, ror_switch as one

class Cases(test25.Spare):
 def setUp(self):
    super().setUp()
    self.reload_primary()
 def reload_primary(self):
    self.a=one.RorSwitch(self.a.store,'01')
    self.a.rpc=self.b.dispatch
    self.b.rpc=self.a.dispatch
 def reload_both(self):
    self.b=r.RorSwitch(self.b.store,'02')
    self.reload_primary()
 def roles(self,x,y):
    self.assertEqual((r.role(self.a.db),r.role(self.b.db)),(x,y))
 def arm(self):
    self.b.execute('arm','')
    self.roles('standby','standby')
    self.assertTrue(self.a.hold() and self.b.hold())
    self.assertEqual(set(self.src.values()),{'01'})
 def take(self):
    with patch.object(r.socket,'create_connection',side_effect=OSError):
        self.b.execute('simulate',self.b.state['run'])
    self.roles('standby','primary')
    self.assertEqual(set(self.src.values()),{'02'})
 def finish(self):
    self.b.execute('recover','')
    self.roles('primary','standby')
    self.assertEqual(set(self.src.values()),{'01'})
    self.assertFalse(self.a.hold() or self.b.hold())
    self.assertEqual(len(self.b.state['done']),24)
 def test_drill(self):
    self.arm()
    self.reload_both()
    self.take()
    self.reload_both()
    self.finish()
 def test_abort(self):
    self.arm()
    self.b.execute('abort','')
    self.roles('primary','standby')
    self.assertFalse(self.a.hold() or self.b.hold())
 def test_ack_lost(self):
    def rpc(op,**args):
        ans=self.a.dispatch(op,**args)
        if op=='demote':raise TimeoutError()
        return ans
    self.b.rpc=rpc
    with self.assertRaises(TimeoutError):self.b.execute('arm','')
    self.reload_both()
    self.b.execute('abort','')
    self.roles('primary','standby')
 def test_still_connected(self):
    self.arm()
    with patch.object(r.socket,'create_connection'):
        with self.assertRaisesRegex(ValueError,'reachable'):self.b.execute('simulate',self.b.state['run'])
    self.roles('standby','standby')
 def test_missing_confirmation(self):
    self.arm()
    with self.assertRaisesRegex(ValueError,'isolation'):self.b.submit('simulate',self.b.state['rev'],'admin')
 def test_early_recover(self):
    self.test_emergency()
    with self.assertRaises(ValueError):self.b.execute('recover','')
    self.assertEqual(set(self.src.values()),{'02'})
 def test_data_changed(self):
    self.arm()
    self.take()
    with self.a.store.connect() as db:db.execute("update state set version=version+1 where airport='ROR'")
    with self.assertRaisesRegex(ValueError,'changed'):self.b.execute('recover','')
    self.roles('standby','primary')
 def test_silent(self):
    self.arm()
    self.take()
    self.off={'RORFCA14'}
    with self.assertRaisesRegex(ValueError,'terminals'):self.b.execute('recover','')
    self.roles('standby','primary')
    self.off.clear()
    self.finish()
 def test_during_move(self):
    self.arm()
    self.take()
    self.fail='RORFCA14'
    with self.assertRaises(ValueError):self.b.execute('recover','')
    self.assertTrue(self.a.hold() and self.b.hold())
    self.roles('primary','standby')
    self.reload_both()
    self.fail=None
    self.finish()
 def test_release_ack(self):
    self.arm()
    self.take()
    def rpc(op,**args):
        ans=self.a.dispatch(op,**args)
        if op=='release':raise TimeoutError()
        return ans
    self.b.rpc=rpc
    with self.assertRaises(TimeoutError):self.b.execute('recover','')
    self.reload_both()
    self.finish()
 def test_offline(self):
    self.test_emergency()
    self.assertNotIn('pair',self.b.console_status(False))
    code=self.b.console_status(True)['pair']
    rev=self.a.state['rev']
    with patch.object(self.a,'isolated_lan',side_effect=ValueError('isolation')):
        with self.assertRaisesRegex(ValueError,'isolation'):self.a.fence_local(rev,code,True,'admin')
    with patch.object(self.a,'isolated_lan'):
        with self.assertRaises(ValueError):self.a.fence_local(rev,code+'0',True,'admin')
        with patch.object(r.time,'time',return_value=r.time.time()+720):
            with self.assertRaises(ValueError):self.a.fence_local(rev,code,True,'admin')
        self.a.fence_local(rev,code,True,'admin')
    self.reload_both()
    self.roles('standby','primary')
    self.finish()
    with patch.object(self.a,'isolated_lan'):
        with self.assertRaises(ValueError):self.a.fence_local(self.a.state['rev'],code,True,'admin')
 def test_no_proxy(self):
    for name in ['simulate','recover','arm','abort','fence','retry']:
        with self.assertRaisesRegex(ValueError,'operation'):self.b.dispatch('action',action=name)
