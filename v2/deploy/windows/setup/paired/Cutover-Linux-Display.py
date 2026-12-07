"""Forced SSH commands for the provisioned Ubuntu display; no shell access."""
import hashlib,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
from urllib.request import Request,urlopen
from datetime import datetime,timezone
R=Path.home()/'.local/share/pi-fids-display';P=R/'data/connection.json'
SOURCES={'display-to-standby':('http://192.168.0.157:8805','ROR-FIDS-01'),'display-to-02':('http://192.168.0.75:8805','ROR-FIDS-02')}
cmd=os.environ.get('SSH_ORIGINAL_COMMAND','')
if cmd not in (*SOURCES,'display-status','display-ntp-standby','display-ntp-02'):sys.exit(64)
def local(path):
 with urlopen('http://127.0.0.1:8801'+path,timeout=5) as r:return json.load(r)
def ntp():return subprocess.check_output(['timedatectl','show-timesync','--property=ServerName','--value'],timeout=8).decode().strip()
def status():
 c=json.loads(P.read_text());h=local('/api/receiver-status');s=local('/api/state?airport=ROR')
 return {'source':c['source'],'online':h['online'],'ageSeconds':h['ageSeconds'],'identity':s.get('managerIdentity'),'version':s['version'],'flights':len(s['flights']),'ntpSource':ntp(),'displayId':c['displayId'],'tokenHash':hashlib.sha256(c['token'].encode()).hexdigest()}
def apply(origin):
 subprocess.run(['systemctl','--user','stop','pi-fids-display.service'],check=True,timeout=20)
 try:
  c=json.loads(P.read_text());c['source']=origin;t=P.with_suffix('.pending');t.write_text(json.dumps(c));t.chmod(0o600);t.replace(P)
  with sqlite3.connect(R/'data/receiver.sqlite') as db:
   db.execute('BEGIN IMMEDIATE');db.execute("UPDATE state SET version=0 WHERE airport='ROR'");db.execute("UPDATE displays SET version=0 WHERE airport='ROR'")
 finally:subprocess.run(['systemctl','--user','start','pi-fids-display.service'],check=True,timeout=20)
if cmd=='display-status':print(json.dumps(status()));sys.exit()
if cmd.startswith('display-ntp-'):
 host='192.168.0.157' if cmd.endswith('standby') else '192.168.0.75'
 subprocess.run(['sudo','-n','/usr/local/sbin/pifids-cutover-ntp',host],check=True,stdout=subprocess.DEVNULL,timeout=30)
 deadline=time.monotonic()+45
 while time.monotonic()<deadline:
  if ntp()==host and subprocess.check_output(['timedatectl','show','--property=NTPSynchronized','--value'],timeout=5).decode().strip()=='yes':print(json.dumps({'ntpSource':host,'synchronized':True}));sys.exit()
  time.sleep(1)
 raise RuntimeError('NTP synchronization not confirmed')
c=json.loads(P.read_text());origin,host=SOURCES[cmd]
if c['source'] not in [v[0] for v in SOURCES.values()]:sys.exit(65)
u=origin+'/api/feed?airport=ROR&displayId='+c['displayId']
with urlopen(Request(u,headers={'Authorization':'Bearer '+c['token']}),timeout=8) as r:f=json.load(r)
if f.get('managerIdentity',{}).get('host')!=host or f.get('airport')!='ROR':sys.exit(66)
b=R/'data/backups'/('button-cutover-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'));b.mkdir(parents=True);(b/'connection.json').write_bytes(P.read_bytes());(b/'connection.json').chmod(0o600)
previous=c['source']
try:
 if previous!=origin:apply(origin)
 deadline=time.monotonic()+60
 while time.monotonic()<deadline:
  try:
   s=status()
   if s['online'] and s['source']==origin and (s['identity'] or {}).get('host')==host:print(json.dumps(s));sys.exit()
  except Exception:pass
  time.sleep(1)
 raise RuntimeError('Reception not confirmed')
except Exception:
 if previous!=origin:apply(previous)
 raise
