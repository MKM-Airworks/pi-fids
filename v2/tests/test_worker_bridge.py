import json,threading,time,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from pifids.worker_bridge import Bridge,reply_tag
class Tests(unittest.TestCase):
 def test_offline_or_arbitrary_requests_cannot_run(self):
  b=Bridge()
  for command in ['shell','cutover-status']:
   with self.assertRaises(ValueError):b.call(command,timeout=.01)
  self.assertIsNone(b.job)
 def test_valid_result_requires_matching_id(self):
  b=Bridge();b.poll();out=[]
  t=threading.Thread(target=lambda:out.append(b.call('cutover-status',timeout=2)));t.start()
  while b.job is None:time.sleep(.001)
  self.assertFalse(b.accept({'id':'wrong','ok':True,'value':{}})['accepted'])
  self.assertTrue(b.accept({'id':b.job['id'],'ok':True,'value':{'fenced':False}})['accepted']);t.join();self.assertEqual(out,[{'fenced':False}]);self.assertIsNone(b.job)
 def test_timed_out_job_cleared_no_automatic_retry(self):
  b=Bridge();b.poll()
  with self.assertRaisesRegex(ValueError,'timed out'):b.call('cutover-status',timeout=.001)
  self.assertIsNone(b.poll()['job'])
 def test_reply_cannot_be_changed_or_replayed_with_another_nonce(self):
  key='ab'*32;a=reply_tag(key,'1'*32,b'{}')
  self.assertNotEqual(a,reply_tag(key,'2'*32,b'{}'));self.assertNotEqual(a,reply_tag(key,'1'*32,b'{"job":{}}'))
 def test_bad_export_digest_cannot_be_installed(self):
  import base64
  b=Bridge();b.poll()
  def finish():
   while b.job is None:time.sleep(.001)
   b.accept({'id':b.job['id'],'ok':True,'archive':base64.b64encode(b'x').decode(),'sha256':'0'*64})
  t=threading.Thread(target=finish);t.start()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.zip'
   with self.assertRaisesRegex(ValueError,'checksum'):b.call('cutover-export',output=p,timeout=2)
   self.assertFalse(p.exists())
  t.join()
if __name__=='__main__':unittest.main()
