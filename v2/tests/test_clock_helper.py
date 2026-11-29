import json
from http.server import ThreadingHTTPServer
import threading
import unittest
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'deploy/windows/setup'))
from clock_helper import make_handler

TOKEN='a'*64

class FakeClock:
    def __init__(self):self.changes=[]
    def status(self):return {'serviceStatus':'Running','canSetSystemTime':True}
    def set_utc(self,stamp):self.changes.append(stamp);return {'ok':True}

class ClockTests(unittest.TestCase):
    def setUp(self):
        self.clock=FakeClock()
        self.server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(self.clock,TOKEN))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def call(self,path,body=None,token=TOKEN,extra=None):
        headers={'Content-Type':'application/json'}
        if token is not None:headers['Authorization']='Bearer '+token
        headers.update(extra or {})
        request=Request(self.url+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
        try:
            with urlopen(request,timeout=2) as r:return r.status,json.load(r)
        except HTTPError as e:return e.code,json.load(e)
    def test_status_requires_valid_token(self):
        self.assertEqual(self.call('/status',token=None)[0],401)
        self.assertEqual(self.call('/status',token='wrong')[0],401)
        self.assertEqual(self.call('/status',token='é')[0],401)
        self.assertEqual(self.call('/status')[0],200)
    def test_time_change_requires_token_and_utc(self):
        valid={'utcNow':'2026-11-29T08:00:00+00:00'}
        self.assertEqual(self.call('/set',valid,token=None)[0],401)
        for value in ('2026-11-29T08:00:00','2026-11-29T08:00:00+09:00','not-a-date','1999-01-01T00:00:00Z'):
            self.assertEqual(self.call('/set',{'utcNow':value})[0],400)
        self.assertEqual(self.clock.changes,[])
        self.assertEqual(self.call('/set',valid)[0],200)
        self.assertEqual(len(self.clock.changes),1)
    def test_rejects_browser_origin_extra_fields_and_large_body(self):
        self.assertEqual(self.call('/set',{'utcNow':'2026-11-29T08:00:00Z'},extra={'Origin':'http://evil.test'})[0],403)
        self.assertEqual(self.call('/set',{'utcNow':'2026-11-29T08:00:00Z','command':'anything'})[0],400)
        self.assertEqual(self.call('/set',{'utcNow':'x'*3000})[0],400)
        self.assertEqual(self.call('/set',[])[0],400)
        self.assertEqual(self.call('/status?token=anything')[0],404)
        self.assertEqual(self.clock.changes,[])

if __name__=='__main__':unittest.main()
