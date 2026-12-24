from deploy.windows.support_helper import SupportBroker, SupportError
from unittest.mock import Mock
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

class Test(unittest.TestCase):
 def setUp(self):
    tmp=TemporaryDirectory(); self.addCleanup(tmp.cleanup)
    self.t=100.0
    self.m=10.0
    self.net=Mock()
    self.net.connected_profile.return_value=None
    self.net.service_running.return_value=False
    self.net.tailnet_online.return_value=True
    self.b=SupportBroker(dict(interface='wifi',profiles=['test']),Path(tmp.name)/'session.json',self.net,lambda:self.t,lambda:self.m)
 def test_options(self):
    for n in (15,30,60,120,240,480):
        self.assertEqual(self.b.start('test',n)['remainingSeconds'],n*60)
        self.b.end()
    for n in (0,481,True,240.0,10080):
        self.assertRaises(SupportError,self.b.start,'test',n)
 def test_extend(self):
    s=self.b.start('test',120)
    self.t+=100;self.m+=100
    r=self.b.extend(240,s['expiresAt'])
    self.assertEqual(r['remainingSeconds'],360*60-100)
    self.assertRaises(SupportError,self.b.extend,30,s['expiresAt'])
    r=self.b.extend(120,r['expiresAt'])
    self.assertEqual(r['extendableMinutes'],0)
    self.assertRaises(SupportError,self.b.extend,15,r['expiresAt'])
    self.net.stop.assert_not_called()
    self.net.disconnect.assert_not_called()
    self.net.resume.assert_called_once()
    self.t=r['expiresAt'];self.b.tick()
    self.net.stop.assert_called_once()
    self.net.disconnect.assert_called_once_with('test')
    self.assertRaises(SupportError,self.b.extend,15,r['expiresAt'])
 def test_monotonic(self):
    s=self.b.start('test',30)
    self.t-=3600;self.m+=1800
    self.assertRaises(SupportError,self.b.extend,30,s['expiresAt'])
    self.assertIsNone(self.b.session)
 def test_persist(self):
    s=self.b.start('test',60)
    self.b.persist=Mock(side_effect=OSError)
    self.assertRaises(OSError,self.b.extend,30,s['expiresAt'])
    self.assertEqual(self.b.status()['remainingSeconds'],3600)
 def test_reboot(self):
    self.b.start('test',480)
    self.b.startup()
    self.assertFalse(self.b.status()['active'])
    self.net.disconnect.assert_called_once()
if __name__=='__main__':unittest.main()
