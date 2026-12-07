"""Fixed SSH archive/control protocol; bounded chunks avoid Windows stream stalls."""
import base64,hashlib,io,json,os,re,runpy,sys,uuid
from pathlib import Path
D=Path('C:/Users/mkmadmin/AppData/Local/MKM/PiFidsManager/data');R=D.parent
sys.path.insert(0,str(R/'v2'))
from pifids.security import write_private
from pifids.backup import MAX_BYTES,Backups
from pifids.cutover_common import export_archive
from pifids.security import Security
from pifids.store import Store
role='export' if sys.argv[1:]==['export'] else 'control'
parts=os.environ.get('SSH_ORIGINAL_COMMAND','').split();cmd=parts[0] if parts else ''
T=D/'paired-archive-transfers';T.mkdir(exist_ok=True)
def response(value):print(json.dumps(value))
def fenced():
 p=D/'cutover-source-state.json';return json.loads(p.read_text()).get('fenced',False) if p.exists() else False
def record(identifier):
 if not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('Invalid transfer')
 p=T/(identifier+'.json');return p,json.loads(p.read_text())
def file_for(identifier):
 if not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('Invalid archive')
 return T/(identifier+'.zip')
try:
 if cmd in ('cutover-status','cutover-fence','cutover-unfence') and role=='control' and len(parts)==1:
  runpy.run_path(str(D/'Cutover-Source-Backend.py'),run_name='__main__');sys.exit()
 if cmd=='pair-export-start' and len(parts)==1:
  if role=='export':
   if json.loads((D/'manager-identity.json').read_text()).get('role')!='primary' or fenced():raise ValueError('Source not primary')
   b=Backups(Store(D/'manager.sqlite'),Security(D/'lan-auth.json'));info=b.create();archive=b.path(info['id'])
  else:
   if not fenced():raise ValueError('Fence source before cutover export')
   state=json.loads((D/'cutover-source-state.json').read_text());archive=export_archive(D,'lan-auth.json',state['users'])
  identifier=uuid.uuid4().hex;p=file_for(identifier);archive.replace(p);info={'type':'export','bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()};write_private(T/(identifier+'.json'),info);response({'id':identifier,'bytes':info['bytes'],'sha256':info['sha256'],'chunkBytes':8192})
 elif cmd=='pair-export-read' and len(parts)==3:
  _,r=record(parts[1]);offset=int(parts[2]);p=file_for(parts[1]);assert r['type']=='export' and 0<=offset<r['bytes']<=MAX_BYTES
  with p.open('rb') as f:f.seek(offset);data=f.read(8192)
  response({'offset':offset,'body':base64.b64encode(data).decode()})
 elif cmd=='pair-export-end' and len(parts)==2:
  p,r=record(parts[1]);assert r['type']=='export';file_for(parts[1]).unlink(missing_ok=True);p.unlink();response({'ok':True})
 elif cmd=='pair-import-start' and len(parts)==3 and role=='control':
  assert fenced();size=int(parts[1]);sha=parts[2];assert 0<size<=MAX_BYTES and re.fullmatch('[a-f0-9]{64}',sha);identifier=uuid.uuid4().hex;file_for(identifier).write_bytes(b'');write_private(T/(identifier+'.json'),{'type':'import','bytes':size,'sha256':sha});response({'id':identifier})
 elif cmd=='pair-import-write' and len(parts)==3 and role=='control':
  assert fenced();p,r=record(parts[1]);f=file_for(parts[1]);offset=int(parts[2]);assert r['type']=='import' and offset==f.stat().st_size
  encoded=sys.stdin.buffer.read(90001);assert 0<len(encoded)<=90000;body=base64.b64decode(encoded,validate=True);assert 0<len(body)<=65536 and offset+len(body)<=r['bytes']
  with f.open('ab') as target:target.write(body)
  response({'offset':offset+len(body)})
 elif cmd=='pair-import-finish' and len(parts)==2 and role=='control':
  p,r=record(parts[1]);assert r['type']=='import'
  if r.get('complete'):response(r['result']);sys.exit()
  assert fenced();f=file_for(parts[1]);assert f.stat().st_size==r['bytes'] and hashlib.sha256(f.read_bytes()).hexdigest()==r['sha256']
  old=sys.stdin;original=os.environ['SSH_ORIGINAL_COMMAND'];os.environ['SSH_ORIGINAL_COMMAND']='cutover-import'
  out=io.StringIO();stdout=sys.stdout
  try:
   with f.open('rb') as raw:
    sys.stdin=io.TextIOWrapper(raw);sys.stdout=out
    try:runpy.run_path(str(D/'Cutover-Source-Backend.py'),run_name='__main__')
    except SystemExit as e:
     if e.code not in (None,0):raise
  finally:sys.stdin=old;sys.stdout=stdout;os.environ['SSH_ORIGINAL_COMMAND']=original
  r['complete']=True;r['result']=json.loads(out.getvalue());write_private(p,r);f.unlink(missing_ok=True);response(r['result'])
 else:raise ValueError('Unsupported operation')
except (ValueError,AssertionError,KeyError,OSError):
 print('Pair archive request rejected',file=sys.stderr);sys.exit(65)
