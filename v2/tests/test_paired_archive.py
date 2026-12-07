import base64,hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from pifids.pinned_ssh import fetch_archive,send_archive
class ArchiveTests(unittest.TestCase):
 def test_chunk_download_checks_offsets_full_digest_and_cleans_transfer(self):
  data=bytes(range(256))*1000;calls=[]
  def query(args,command,**kw):
   calls.append(command);p=command.split()
   if p[0]=='pair-export-start':return {'id':'a'*32,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
   if p[0]=='pair-export-read':o=int(p[2]);return {'offset':o,'body':base64.b64encode(data[o:o+65536]).decode()}
   return {'ok':True}
  with tempfile.TemporaryDirectory() as t,patch('pifids.pinned_ssh.archive_query',side_effect=query):
   p=Path(t)/'archive';fetch_archive(['ssh','old'],directory=t,output=p,max_bytes=1000000);self.assertEqual(p.read_bytes(),data)
  self.assertEqual(calls[-1],'pair-export-end '+'a'*32);self.assertEqual(sum(x.startswith('pair-export-read') for x in calls),4)
 def test_corrupt_download_is_rejected_before_restore(self):
  def query(args,command,**kw):
   if command=='pair-export-start':return {'id':'b'*32,'bytes':1,'sha256':hashlib.sha256(b'x').hexdigest()}
   return {'offset':0,'body':base64.b64encode(b'y').decode()}
  with tempfile.TemporaryDirectory() as t,patch('pifids.pinned_ssh.archive_query',side_effect=query):
   with self.assertRaisesRegex(ValueError,'checksum'):fetch_archive(['ssh','old'],directory=t,output=Path(t)/'archive',max_bytes=100)
 def test_upload_preserves_bytes_and_only_finishes_after_all_chunks(self):
  data=bytes(range(256))*1000;received=bytearray();calls=[]
  def query(args,command,**kw):
   p=command.split();calls.append(p[0])
   if p[0]=='pair-import-start':self.assertEqual(int(p[1]),len(data));self.assertEqual(p[2],hashlib.sha256(data).hexdigest());return {'id':'c'*32}
   if p[0]=='pair-import-write':self.assertEqual(int(p[2]),len(received));part=base64.b64decode(Path(kw['incoming']).read_bytes(),validate=True);self.assertLessEqual(len(part),65536);received.extend(part);return {'offset':len(received)}
   self.assertEqual(bytes(received),data);return {'imported':True}
  with tempfile.TemporaryDirectory() as t,patch('pifids.pinned_ssh.archive_query',side_effect=query):
   p=Path(t)/'archive';p.write_bytes(data);self.assertTrue(send_archive(['ssh','old'],directory=t,archive=p,max_bytes=1000000)['imported'])
  self.assertEqual(calls[-1],'pair-import-finish')

 def test_parallel_download_reassembles_chunks_in_order(self):
  data=bytes(range(251))*1000
  def query(args,command,**kw):
   p=command.split()
   if p[0]=='pair-export-start':return {'id':'d'*32,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'chunkBytes':8192}
   if p[0]=='pair-export-read':
    o=int(p[2]);return {'offset':o,'body':base64.b64encode(data[o:o+8192]).decode()}
   return {'ok':True}
  with tempfile.TemporaryDirectory() as t,patch('pifids.pinned_ssh.archive_query',side_effect=query):
   p=Path(t)/'archive';fetch_archive(['ssh','old'],directory=t,output=p,max_bytes=1000000);self.assertEqual(p.read_bytes(),data)
