"""Bounded authenticated snapshot pull; no SSH or live restore."""
import base64,ctypes,hashlib,http.cookiejar,io,json,os,re,zipfile
from pathlib import Path
from urllib.request import Request,build_opener,HTTPCookieProcessor,ProxyHandler
from .os_clock import NoRedirect
from .backup import MAX_BYTES
ORIGIN='http://192.168.0.75:8806'

from .ror_devices import IPS, SSH_USER
SOURCE='ROR-FIDS-02'
if SSH_USER:
 ORIGIN='http://'+IPS['01']+':8806'
 SOURCE='ROR-FIDS-01'

def protect(body,decode=False):
 if os.name!='nt':raise ValueError('Windows credential protection required')
 class Blob(ctypes.Structure):_fields_=[('size',ctypes.c_ulong),('data',ctypes.POINTER(ctypes.c_ubyte))]
 buf=ctypes.create_string_buffer(body);src=Blob(len(body),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
 fn=ctypes.windll.crypt32.CryptUnprotectData if decode else ctypes.windll.crypt32.CryptProtectData
 if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)):raise OSError('Credential protection failed')
 try:return ctypes.string_at(out.data,out.size)
 finally:ctypes.windll.kernel32.LocalFree(out.data)

def session(directory):
 credential=json.loads(protect((Path(directory)/'snapshot-http.dpapi').read_bytes(),True))
 o=build_opener(ProxyHandler({}),NoRedirect(),HTTPCookieProcessor(http.cookiejar.CookieJar()))
 req=Request(ORIGIN+'/api/login',data=json.dumps(credential).encode(),headers={'Content-Type':'application/json'})
 with o.open(req,timeout=15) as r:r.read(4096)
 return o

def download(directory,output):
 o=session(directory)
 try:
  with o.open(Request(ORIGIN+'/api/backups/create',data=b'{"airport":"ROR"}',headers={'Content-Type':'application/json'}),timeout=60) as r:info=json.loads(r.read(65537))
  identifier=info['id']
  if not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('Invalid backup identifier')
  with o.open(ORIGIN+'/api/backups/download?id='+identifier,timeout=60) as r,Path(output).open('wb') as f:
   total=0
   while True:
    body=r.read(65536)
    if not body:break
    total+=len(body)
    if total>MAX_BYTES:raise ValueError('Snapshot too large')
    f.write(body)
  with zipfile.ZipFile(output) as z:manifest=json.loads(z.read('manifest.json'))
  if manifest.get('files')!=info.get('files') or manifest.get('createdAt')!=info.get('createdAt'):raise ValueError('Snapshot identity mismatch')
 finally:
  try:o.open(Request(ORIGIN+'/api/logout',data=b'{}',headers={'Content-Type':'application/json'}),timeout=5).close()
  except Exception:pass
 return {'sourceHost':SOURCE,'transport':'http-backup-v1','sourceBackupId':identifier}
