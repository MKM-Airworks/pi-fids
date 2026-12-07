import io,json,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from pifids.http_snapshot import download
class Response(io.BytesIO):
 def __exit__(self,*args):self.close()
class Server:
 def __init__(self,bad=False):
  self.calls=[];self.info={'id':'a'*32,'createdAt':'2026-12-06T00:00:00+00:00','files':{'x':{'sha256':'abc'}}};b=io.BytesIO()
  with zipfile.ZipFile(b,'w') as z:z.writestr('manifest.json',json.dumps({**self.info,'files':{} if bad else self.info['files']}))
  self.body=b.getvalue()
 def open(self,req,timeout):
  url=req if isinstance(req,str) else req.full_url;self.calls.append(url)
  return Response(json.dumps(self.info).encode() if url.endswith('/create') else self.body if '/download?' in url else b'{}')
class Tests(unittest.TestCase):
 def test_download_only_calls_backup_endpoints_and_logs_out(self):
  s=Server()
  with tempfile.TemporaryDirectory() as t,patch('pifids.http_snapshot.session',return_value=s):
   p=Path(t)/'a.zip';result=download(t,p);self.assertEqual(p.read_bytes(),s.body);self.assertEqual(result['transport'],'http-backup-v1')
  self.assertTrue(s.calls[-1].endswith('/logout'));self.assertEqual(len(s.calls),3)
 def test_manifest_mismatch_rejected(self):
  s=Server(True)
  with tempfile.TemporaryDirectory() as t,patch('pifids.http_snapshot.session',return_value=s):
   with self.assertRaisesRegex(ValueError,'identity'):download(t,Path(t)/'a.zip')
  self.assertTrue(s.calls[-1].endswith('/logout'))
 def test_size_bound_before_any_restore(self):
  s=Server()
  with tempfile.TemporaryDirectory() as t,patch('pifids.http_snapshot.session',return_value=s),patch('pifids.http_snapshot.MAX_BYTES',1):
   with self.assertRaisesRegex(ValueError,'large'):download(t,Path(t)/'a.zip')
if __name__=='__main__':unittest.main()
