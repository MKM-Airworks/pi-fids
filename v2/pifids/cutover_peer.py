"""Narrow signed primary-to-standby control; no credentials sent over the LAN."""
import hashlib
import hmac
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen


def signature(key, method, path, stamp, nonce, body):
    message='\n'.join((method,path,stamp,nonce,hashlib.sha256(body).hexdigest())).encode()
    return hmac.new(bytes.fromhex(key),message,hashlib.sha256).hexdigest()


class PeerClient:
    def __init__(self, directory):
        self.path=Path(directory)/'cutover-peer.json'

    def configured(self):return self.path.is_file()

    def request(self, action=None, actor=None):
        config=json.loads(self.path.read_text())
        if config['url'] not in ('http://192.168.0.229:8811','http://192.168.0.157:8811'):raise ValueError('Unprovisioned peer')
        path='/promote' if action=='promote' else '/status'
        if action not in (None,'promote'):raise ValueError('Unsupported peer action')
        method='POST' if action else 'GET'
        body=json.dumps({'username':actor['username']}).encode() if action else b''
        stamp=str(int(time.time()));nonce=secrets.token_hex(16)
        headers={'Content-Type':'application/json','X-PiFids-Time':stamp,'X-PiFids-Nonce':nonce,
                 'X-PiFids-Signature':signature(config['key'],method,path,stamp,nonce,body)}
        with urlopen(Request(config['url']+path,data=body if action else None,headers=headers,method=method),timeout=5) as response:
            return json.loads(response.read(16384))


def start_listener(directory, engine):
    path=Path(directory)/'cutover-listener.json'
    if not path.is_file():return None
    config=json.loads(path.read_text())
    if config['host'] not in ('192.168.0.229','192.168.0.157') or config['source']!='192.168.0.75' or config['port']!=8811:raise ValueError('Unprovisioned listener')
    from .worker_bridge import bridge,reply_tag
    from .backup import MAX_BYTES
    worker=bridge(directory)
    seen={};guard=threading.Lock();pending=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,value):
            body=json.dumps(value).encode();self.send_response(status)
            self.send_header('Content-Type','application/json');
            if self.path.startswith('/worker/'):
                self.send_header('X-PiFids-Reply',reply_tag(config['key'],self.headers.get('X-PiFids-Nonce',''),body))
            self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
        def handle_request(self):
            try:
                if self.client_address[0]!=config['source']:raise ValueError()
                length=int(self.headers.get('Content-Length','0'))
                if not 0<=length<=(MAX_BYTES*2 if self.path=='/worker/result' else 1024):raise ValueError()
                if (self.command,self.path) not in (('GET','/status'),('POST','/promote'),('GET','/worker/poll'),('POST','/worker/result')):raise ValueError()
                self.connection.settimeout(30);body=self.rfile.read(length)
                stamp=self.headers.get('X-PiFids-Time','');nonce=self.headers.get('X-PiFids-Nonce','')
                if abs(time.time()-int(stamp))>60 or len(nonce)!=32:raise ValueError()
                expected=signature(config['key'],self.command,self.path,stamp,nonce,body)
                if not hmac.compare_digest(expected,self.headers.get('X-PiFids-Signature','')):raise ValueError()
                with guard:
                    for old in list(seen):
                        if time.time()-seen[old]>120:del seen[old]
                    if nonce in seen:raise ValueError()
                    seen[nonce]=time.time()
            except (ValueError,TypeError):return self.reply(403,{'error':'Control request rejected'})
            if self.path=='/worker/poll':return self.reply(200,worker.poll())
            if self.path=='/worker/result':
                try:return self.reply(200,worker.accept(json.loads(body)))
                except (ValueError,TypeError):return self.reply(400,{'error':'Invalid worker result'})
            state=engine.status()
            if self.command=='GET':return self.reply(200,{'configured':True,'peerHost':'ROR-FIDS-01' if config['host']=='192.168.0.157' else 'MSUZUKI','phase':state['phase'],'clockSource':state['clockSource'],'ready':state.get('ready',state['configured'] and state['phase'] in ('idle','returned','failed')) and not pending.locked() and not engine.lock.locked()})
            try:
                actor=json.loads(body)
                if not isinstance(actor.get('username'),str) or not 1<=len(actor['username'])<=100:raise ValueError()
                if not state.get('ready',state['configured'] and state['phase'] in ('idle','returned','failed')):raise ValueError()
                if not pending.acquire(blocking=False):raise ValueError()
            except (ValueError,TypeError):return self.reply(409,{'error':'Standby not ready'})
            def run():
                try:
                    time.sleep(.5)
                    engine.promote({'username':actor['username'],'role':'admin'})
                except Exception:
                    __import__('logging').exception('Primary-requested cutover failed; inspect durable cutover state')
                finally:pending.release()
            threading.Thread(target=run,daemon=True).start()
            return self.reply(202,{'accepted':True,'peerHost':'ROR-FIDS-01' if config['host']=='192.168.0.157' else 'MSUZUKI'})
        do_GET=handle_request
        do_POST=handle_request
    server=ThreadingHTTPServer((config['host'],config['port']),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
