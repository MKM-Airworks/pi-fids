"""Provision only. Never run a promote/return or alter display source settings."""
import ast,json,os,shutil,sys,datetime,tempfile
from pathlib import Path
role=sys.argv[1];stage=Path(__file__).parent
if role not in ('01','02','display'):raise ValueError('Unknown installation role')
root=Path('C:/Users/msmab/AppData/Local/MKM/PiFidsV2-Test') if role=='display' else Path.home()/'AppData/Local/MKM/PiFidsManager'
data=root/'data';backup=data/('pair-config-before-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'));backup.mkdir()
def save(path):
 if path.exists():
  dst=backup/('authorized_keys' if str(path).startswith('C:\\ProgramData') or path.name=='administrators_authorized_keys' else str(path.relative_to(root)));dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dst)
def put(path,body):
 save(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.pair-pending');tmp.write_bytes(body);tmp.replace(path)
def config(path,value):put(path,json.dumps(value,indent=2).encode())
def keyline(pub,command):return 'restrict,from="192.168.0.157",command="'+command+'" '+(stage/pub).read_text().strip()
def authorize(lines):
 p=Path('C:/ProgramData/ssh/administrators_authorized_keys');old=p.read_text(encoding='utf-8-sig') if p.exists() else ''
 new=old.rstrip()+'\n'
 for line in lines:
  if line.split('ssh-ed25519 ')[1].split()[0] not in old:new+=line+'\n'
 put(p,new.encode())
if role in ('01','02'):
 for f in ('paired_cutover.py','cutover_peer.py','pinned_ssh.py','handover_transport.py'):
  body=(stage/f).read_bytes();ast.parse(body);put(root/'v2/pifids'/f,body)
 p=root/'v2/pifids/lan.py';body=p.read_text(encoding='utf-8-sig');old='    live_cutover=LiveCutover(store)'
 if old in body:
  body=body.replace(old,"    from .paired_cutover import PairedCutover\n    pair_path=Path(store.path).parent/'cutover-control.json'\n    paired=pair_path.is_file() and json.loads(pair_path.read_text(encoding='utf-8-sig')).get('mode')=='paired-inplace'\n    live_cutover=PairedCutover(store) if paired else LiveCutover(store)")
  ast.parse(body);put(p,body.encode())
 else:assert 'PairedCutover(store) if paired else LiveCutover(store)' in body
 put(root/'v2/pifids/static/switchover.js',(stage/'switchover.js').read_bytes())
 if role=='01':
  keys=data/'paired-control';ssh='C:/Windows/System32/OpenSSH/ssh.exe';put(keys/'known_hosts',(stage/'known_hosts').read_bytes())
  common={'sshExecutable':ssh,'knownHostsFile':str(keys/'known_hosts')}
  config(data/'cutover-control.json',{'mode':'paired-inplace','sourceHost':'192.168.0.75','targetHost':'192.168.0.157','displays':[{'host':'192.168.0.206','displayId':'win10-departure-01','username':'msuzuki'},{'host':'192.168.0.159','displayId':'lab-display-02','username':'mkmadmin'}],'identityFile':str(keys/'control'),**common})
  config(data/'handover-source.json',{'host':'192.168.0.75','username':'mkmadmin','sourceHost':'ROR-FIDS-02','identityFile':str(keys/'export'),'transport':'chunks-v1',**common})
  config(data/'handover-schedule.json',{'enabled':False,'intervalSeconds':3600})
  secret=json.loads((keys/'peer-secret.json').read_text())['key']
  config(data/'cutover-listener.json',{'host':'192.168.0.157','source':'192.168.0.75','port':8811,'key':secret})
 else:
  secret=json.loads((stage/'peer-secret.json').read_text())['key'];config(data/'cutover-peer.json',{'url':'http://192.168.0.157:8811','key':secret})
  p=data/'Cutover-Source-Pair.py';put(p,(stage/'Pair-Archive-Dispatcher.py').read_bytes());put(data/'Cutover-Source-Backend.py',(stage/'Cutover-Source.py').read_bytes())
  python=str(root/'runtime/python.exe').replace('\\','/');command=python+' '+str(p).replace('\\','/')
  export=command+' export'
  authorize([keyline('control.pub',command),keyline('export.pub',export)])
else:
 p=data/'Cutover-Display-Pair.py';put(p,(stage/'Cutover-Windows-Display.py').read_bytes());ast.parse(p.read_bytes())
 command=str(root/'runtime/python.exe').replace('\\','/')+' '+str(p).replace('\\','/')
 authorize([keyline('control.pub',command)])
print(json.dumps({'role':role,'backup':str(backup),'configured':True,'promoted':False,'displaySourceChanged':False}))
