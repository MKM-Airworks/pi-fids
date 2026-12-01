import json
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from pifids.manager_network import validate_listener
from pifids.live_cutover import approved_active_folder, LiveCutover
from pifids.handover_schedule import HandoverSchedule
from pifids.cutover_peer import signature, start_listener, PeerClient

class Guards(unittest.TestCase):
    def test_lan_requires_private_interface_auth_and_exact_subnet(self):
        validate_listener('192.168.0.75','192.168.0.0/24',8806,True)
        for host,net,port,auth in [('0.0.0.0','0.0.0.0/0',8806,True),('8.8.8.8','8.8.8.0/24',8806,True),('192.168.0.75','192.168.1.0/24',8806,True),('192.168.0.75','192.168.0.0/24',8806,False),('192.168.0.75','192.168.0.0/24',80,True)]:
            with self.assertRaises(ValueError): validate_listener(host,net,port,auth)

    def test_emergency_startup_requires_contained_active_folder(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);(r/'data').mkdir();p=r/'data/live-cutover-state.json'
            active=r/'data/active-handovers/job/manager'
            for phase in ('promoting','emergency-promoting','active','needs-attention'):
                p.write_text(json.dumps({'phase':phase,'activeFolder':str(active)}))
                self.assertEqual(approved_active_folder(r),active.resolve())
            p.write_text(json.dumps({'phase':'returned','activeFolder':str(active)}))
            self.assertIsNone(approved_active_folder(r))
            p.write_text(json.dumps({'phase':'active','activeFolder':str(r/'outside/manager')}))
            with self.assertRaises(ValueError):approved_active_folder(r)

    def test_emergency_confirmation_precedes_any_source_access(self):
        with tempfile.TemporaryDirectory() as t:
            engine=LiveCutover(SimpleNamespace(path=Path(t)/'manager.sqlite'))
            engine.remote=Mock(side_effect=AssertionError('No source contact'))
            for isolated,loss in [(False,True),(True,False),(False,False)]:
                with self.assertRaises(ValueError):engine.emergency_promote({},'a'*64,isolated,loss)
            engine.remote.assert_not_called()

    def test_hourly_schedule_fetches_only_while_standby_and_unlocked(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t);(d/'handover-schedule.json').write_text(json.dumps({'enabled':True,'intervalSeconds':3600}))
            inbox=SimpleNamespace(directory=d,fetch=Mock())
            engine=SimpleNamespace(lock=threading.Lock(),state=Mock(return_value={'phase':'returned'}))
            scheduler=HandoverSchedule(inbox,engine);self.assertEqual(scheduler.config()['intervalSeconds'],3600)
            scheduler.tick();inbox.fetch.assert_called_once()
            engine.state.return_value={'phase':'active'};scheduler.tick();inbox.fetch.assert_called_once()
            engine.state.return_value={'phase':'returned'};engine.lock.acquire();scheduler.tick();engine.lock.release();inbox.fetch.assert_called_once()
            (d/'handover-schedule.json').write_text('{}');scheduler.tick();inbox.fetch.assert_called_once()

    def test_peer_is_opt_in_and_signature_binds_payload(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(PeerClient(t).configured());self.assertIsNone(start_listener(t,None))
        key='a'*64
        a=signature(key,'POST','/promote','123','b'*32,b'{"username":"admin"}')
        self.assertNotEqual(a,signature(key,'POST','/promote','123','b'*32,b'{}'))
        self.assertNotEqual(a,signature(key,'GET','/status','123','b'*32,b'{"username":"admin"}'))

if __name__=='__main__':unittest.main()
