"""Single fixed-operation bridge. 02 polls 01; no SSH or new port on 02."""
import base64,hashlib,hmac,json,secrets,threading,time,uuid
from pathlib import Path
from .backup import MAX_BYTES
ALLOWED={'cutover-status','cutover-fence','cutover-export','cutover-unfence','cutover-import','snapshot-diagnose'}
_bridges={};_lock=threading.Lock()
def bridge(directory):
 key=str(Path(directory).resolve())
 with _lock:return _bridges.setdefault(key,Bridge())
def reply_tag(key,nonce,body):return hmac.new(bytes.fromhex(key),(nonce+'\n'+hashlib.sha256(body).hexdigest()).encode(),hashlib.sha256).hexdigest()
class Bridge:
 def __init__(self):self.condition=threading.Condition();self.serial=threading.Lock();self.job=None;self.result=None;self.last_seen=0
 def online(self):return time.monotonic()-self.last_seen<15
 def poll(self):
  with self.condition:self.last_seen=time.monotonic();return {'job':self.job}
 def accept(self,value):
  with self.condition:
   self.last_seen=time.monotonic()
   if not self.job or value.get('id')!=self.job['id']:return {'accepted':False}
   if self.result is None:self.result=value;self.condition.notify_all()
   return {'accepted':True}
 def call(self,command,archive=None,output=None,timeout=150):
  if command not in ALLOWED:raise ValueError('Unsupported paired operation')
  if bool(archive)!=(command=='cutover-import') or bool(output)!=(command=='cutover-export'):raise ValueError('Invalid archive operation')
  with self.serial,self.condition:
   if not self.online():raise ValueError('02 worker is offline')
   job={'id':uuid.uuid4().hex,'command':command}
   if archive:
    p=Path(archive)
    if not 0<p.stat().st_size<=MAX_BYTES:raise ValueError('Invalid upload size')
    body=p.read_bytes();job.update(archive=base64.b64encode(body).decode(),sha256=hashlib.sha256(body).hexdigest())
   self.job=job;self.result=None;deadline=time.monotonic()+timeout
   try:
    while self.result is None:
     left=deadline-time.monotonic()
     if left<=0:raise ValueError('02 worker timed out; inspect durable state before retrying')
     self.condition.wait(left)
    v=self.result
    if not v.get('ok'):
     raise ValueError('02 worker operation failed: '+str(v.get('error','unspecified'))[:6000])
    if output:
     body=base64.b64decode(v['archive'],validate=True)
     if not 0<len(body)<=MAX_BYTES or hashlib.sha256(body).hexdigest()!=v['sha256']:raise ValueError('Snapshot checksum mismatch')
     Path(output).write_bytes(body);return None
    return v['value']
   finally:self.job=None;self.result=None
