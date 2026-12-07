import io,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from pifids.cutover_peer import start_listener,signature
from pifids.worker_bridge import reply_tag
class Server:
 def __init__(self,addr,handler):self.handler=handler
 def serve_forever(self):pass
class Tests(unittest.TestCase):
 def make(self,d):
  key='ab'*32;Path(d,'cutover-listener.json').write_text(json.dumps({'host':'192.168.0.157','source':'192.168.0.75','port':8811,'key':key}))
  with patch('pifids.cutover_peer.ThreadingHTTPServer',Server):s=start_listener(d,None)
  return s.handler,key
 def request(self,handler,key,source='192.168.0.75',signed=True,nonce='a'*32):
  h=handler.__new__(handler);h.client_address=(source,123);h.command='GET';h.path='/worker/poll';stamp=str(int(time.time()));h.headers={'X-PiFids-Time':stamp,'X-PiFids-Nonce':nonce}
  if signed:h.headers['X-PiFids-Signature']=signature(key,'GET',h.path,stamp,nonce,b'')
  h.rfile=io.BytesIO();h.wfile=io.BytesIO();h.connection=type('C',(),{'settimeout':lambda *a:None})();h.send_response=lambda status:setattr(h,'status',status);h.sent={};h.send_header=lambda k,v:h.sent.update({k:v});h.end_headers=lambda:None;h.handle_request();return h
 def test_unsigned_and_wrong_source_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   h,key=self.make(d)
   self.assertEqual(self.request(h,key,signed=False).status,403);self.assertEqual(self.request(h,key,source='192.168.0.90').status,403)
 def test_authenticated_reply_and_nonce_replay(self):
  with tempfile.TemporaryDirectory() as d:
   h,key=self.make(d);r=self.request(h,key);self.assertEqual(r.status,200);self.assertEqual(r.sent['X-PiFids-Reply'],reply_tag(key,'a'*32,r.wfile.getvalue()));self.assertEqual(self.request(h,key).status,403)
if __name__=='__main__':unittest.main()
