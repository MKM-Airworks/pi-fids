import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from pifids.store import Store
from pifids.paired_cutover import PairedCutover,SOURCE,TARGET
from pifids.security import write_private

class PairTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name);self.store=Store(self.r/'manager.sqlite');self.engine=PairedCutover(self.store)
  self.users={'admin':{'active':True}};write_private(self.r/'lan-auth.users.json',self.users)
  self.archive=self.r/'backup.zip';self.archive.write_bytes(b'test archive')
  self.config={'mode':'paired-inplace','sourceTransport':'worker-v1','sourceHost':SOURCE,'targetHost':TARGET,'displays':[{'host':'192.168.0.206','displayId':'win10-departure-01','username':'msuzuki'},{'host':'192.168.0.159','displayId':'lab-display-02','username':'mkmadmin'}]}
  worker=patch('pifids.worker_bridge.bridge');self.worker=worker.start().return_value;self.addCleanup(worker.stop);self.worker.online.return_value=True
  for k in ['sshExecutable','identityFile','knownHostsFile']:
   p=self.r/k;p.write_text('fixture');self.config[k]=str(p)
  write_private(self.r/'cutover-control.json',self.config)
 def ready(self):write_private(self.r/'cutover-preflight.json',{'activated':False})
 def test_configuration_never_promotes_or_changes_users(self):
  self.engine.remote=Mock(side_effect=AssertionError('No remote changes'))
  self.assertEqual(self.engine.status()['phase'],'idle');self.assertFalse(self.engine.status()['ready']);self.engine.remote.assert_not_called();self.assertEqual(json.loads((self.r/'lan-auth.users.json').read_text()),self.users)
  self.config['targetHost']='192.168.0.229';write_private(self.r/'cutover-control.json',self.config);self.assertFalse(self.engine.status()['configured'])
 def test_preflight_checks_tokens_and_does_not_switch(self):
  folder=self.r/'inbox';(folder/'prepared-abc').mkdir(parents=True);write_private(folder/'prepared-abc/manager-auth.json',{'terminals':{'win10-departure-01':'hash1','lab-display-02':'hash2'}})
  snap={'sha256':'abc','flights':6,'images':58}
  self.engine.remote=Mock(side_effect=[{'fenced':False},{'online':True,'source':'http://'+SOURCE+':8805','displays':[{'host':'192.168.0.206','displayId':'win10-departure-01','tokenHash':'hash1','online':True},{'host':'192.168.0.159','displayId':'lab-display-02','tokenHash':'hash2','online':True}]}])
  with patch('pifids.paired_cutover.HandoverInbox') as inbox:
   inbox.return_value.root=folder;inbox.return_value.fetch.return_value=snap
   result=self.engine.preflight()
  self.assertFalse(result['activated']);self.assertFalse(result['displayConnectionsChanged']);self.assertTrue(self.engine.status()['ready']);self.assertEqual([c.args[1] for c in self.engine.remote.call_args_list],['cutover-status','display-status']);self.assertEqual(self.engine.state()['phase'],'idle')
 def run_promotion(self,fail=False):
  self.ready();self.calls=[];self.current='http://'+SOURCE+':8805'
  def remote(kind,command,archive=None,output=None):
   self.calls.append(command)
   if command=='cutover-export':output.write_bytes(b'archive');return
   if command=='display-to-standby':
    if fail:raise ValueError('One display unavailable')
    self.current='http://'+TARGET+':8805'
   if command=='display-to-02':self.current='http://'+SOURCE+':8805'
   return {'online':True,'source':self.current,'fenced':False}
  self.engine.remote=Mock(side_effect=remote);self.engine._stage=Mock(return_value=self.r/'staged')
  def install(folder):write_private(self.r/'lan-auth.users.json',self.users)
  self.engine._install=Mock(side_effect=install)
  with patch('pifids.paired_cutover.export_archive',return_value=self.archive):
   if fail:
    with self.assertRaises(ValueError):self.engine.promote({'username':'admin','role':'admin'})
   else:self.engine.promote({'username':'admin','role':'admin'})
 def test_explicit_promotion_and_return_transfer_latest_data(self):
  self.run_promotion();self.assertEqual(self.engine.state()['phase'],'active');self.assertEqual(self.calls[:3],['display-status','cutover-fence','cutover-export']);self.assertIn('display-to-standby',self.calls)
  with patch('pifids.paired_cutover.export_archive',return_value=self.archive) as export:
   self.engine.return_to_source({'username':'admin','role':'admin'});self.assertTrue(export.called)
  self.assertEqual(self.engine.state()['phase'],'returned');self.assertLess(self.calls.index('cutover-import'),len(self.calls)-1);self.assertEqual(self.current,'http://'+SOURCE+':8805');self.assertTrue(json.loads((self.r/'lan-auth.users.json').read_text())['admin']['active'])
 def test_failed_promotion_restores_source_and_cannot_import_stale_standby(self):
  self.run_promotion(fail=True);self.assertEqual(self.engine.state()['phase'],'failed');self.assertFalse(self.engine.state()['installed']);self.assertEqual(self.current,'http://'+SOURCE+':8805');self.assertIn('cutover-unfence',self.calls)
  self.engine.return_to_source({'username':'admin','role':'admin'});self.assertNotIn('cutover-import',self.calls)
 def test_emergency_operation_is_not_silently_enabled(self):
  self.engine.remote=Mock()
  with self.assertRaises(ValueError):self.engine.emergency_promote({},'a'*64,True,True)
  self.engine.remote.assert_not_called()

if __name__=='__main__':unittest.main()
