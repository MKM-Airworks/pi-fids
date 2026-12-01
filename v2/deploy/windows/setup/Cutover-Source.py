"""Forced SSH control command for a single preconfigured ROR source manager."""
import json,os,sys,tempfile,sqlite3,hashlib
from pathlib import Path
from contextlib import closing
ROOT=Path('C:/Users/mkmadmin/AppData/Local/MKM/PiFidsManager')
sys.path.insert(0,str(ROOT/'v2'))
from pifids.security import write_private
from pifids.backup import inspect_archive, MAX_BYTES
from pifids.store import Store
from pifids.cutover_common import export_archive
D=ROOT/'data';STATE=D/'cutover-source-state.json';USERS=D/'lan-auth.users.json';ROLE=D/'manager-identity.json'
cmd=os.environ.get('SSH_ORIGINAL_COMMAND','')
if cmd not in ('cutover-status','cutover-fence','cutover-export','cutover-unfence','cutover-import'):sys.exit(64)
state=json.loads(STATE.read_text()) if STATE.exists() else {'fenced':False}
def audit(action):
 s=Store(D/'manager.sqlite')
 with s.as_actor({'username':'cutover-control','role':'admin'}):s.record_audit('ROR',action,'ROR-FIDS-02',None,{'fenced':state['fenced']})
def unfence():
 if state['fenced']:
  write_private(USERS,state['users']);write_private(ROLE,{'role':'primary'})
  state['fenced']=False;write_private(STATE,state)
if cmd=='cutover-status':print(json.dumps({'host':'ROR-FIDS-02','fenced':state['fenced']}))
elif cmd=='cutover-fence':
 if not state['fenced']:
  state={**state,'fenced':True,'users':json.loads(USERS.read_text(encoding='utf-8-sig'))}
  write_private(STATE,state)
  write_private(USERS,{k:{**v,'active':False} for k,v in state['users'].items()})
  write_private(ROLE,{'role':'standby'})
 audit('cutover.fence');print('{"fenced":true}')
elif cmd=='cutover-unfence':
 unfence();audit('cutover.unfence');print('{"fenced":false}')
elif cmd=='cutover-export':
 if not state['fenced']:sys.exit(65)
 archive=export_archive(D,'lan-auth.json',state['users'])
 try:
  with archive.open('rb') as f:
   while True:
    chunk=f.read(65536)
    if not chunk:break
    sys.stdout.buffer.write(chunk)
  sys.stdout.buffer.flush()
 finally:archive.unlink(missing_ok=True)
elif cmd=='cutover-import':
 if not state['fenced']:sys.exit(65)
 with tempfile.TemporaryDirectory(dir=D) as temporary:
  t=Path(temporary);p=t/'return.zip';size=0
  with p.open('wb') as f:
   while True:
    chunk=sys.stdin.buffer.read(65536)
    if not chunk:break
    size+=len(chunk)
    if size>MAX_BYTES:sys.exit(67)
    f.write(chunk)
  digest=hashlib.sha256(p.read_bytes()).hexdigest()
  if state.get('lastImport')==digest:
   unfence();print(json.dumps({'host':'ROR-FIDS-02','fenced':False,'replayed':True}));sys.exit()
  recovered=t/'recovered';info=inspect_archive(p,'ROR',recovered)
  prior=export_archive(D,'lan-auth.json',state['users'])
  state['preReturnBackup']=str(prior);write_private(STATE,state)
  # Back up into the live SQLite database through SQLite's locking protocol.
  with closing(sqlite3.connect(str(recovered/'manager.sqlite'))) as src, closing(sqlite3.connect(str(D/'manager.sqlite'))) as dst:src.backup(dst)
  write_private(D/'lan-auth.json',json.loads((recovered/'manager-auth.json').read_bytes()))
  state['users']=json.loads((recovered/'manager-auth.users.json').read_bytes());state['lastImport']=digest;write_private(STATE,state)
  unfence();audit('cutover.return-import')
  print(json.dumps({'host':'ROR-FIDS-02','fenced':False,'flights':info['flights'],'images':info['images']}))
