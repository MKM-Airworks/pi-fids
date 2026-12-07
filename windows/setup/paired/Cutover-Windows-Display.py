"""Forced SSH command. Fixed approved sources, no arbitrary commands or origins."""
import json,os,sys,time,subprocess,sqlite3,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
from datetime import datetime
from contextlib import closing
R=Path('C:/Users/msmab/AppData/Local/MKM/PiFidsV2-Test');CONNECTION=R/'data/connection.json'
SOURCES={'display-to-standby':('http://192.168.0.157:8805','ROR-FIDS-01'),'display-to-02':('http://192.168.0.75:8805','ROR-FIDS-02')}
cmd=os.environ.get('SSH_ORIGINAL_COMMAND','')
if cmd not in (*SOURCES,'display-status','display-ntp-standby','display-ntp-02'):sys.exit(64)
def status():
 c=json.loads(CONNECTION.read_text(encoding='utf-8-sig'))
 with urlopen('http://127.0.0.1:8802/api/receiver-status',timeout=5) as r:health=json.load(r)
 with urlopen('http://127.0.0.1:8802/api/state?airport=ROR',timeout=5) as r:state=json.load(r)
 return {'source':c['source'],'online':health['online'],'ageSeconds':health['ageSeconds'],'identity':state.get('managerIdentity'), 'displayId':c['displayId'],'tokenHash':hashlib.sha256(c['token'].encode()).hexdigest(),'version':state['version'],'flights':len(state['flights']),'ntpSource':subprocess.check_output(['w32tm.exe','/query','/source'],timeout=8).decode(errors='replace').strip()}
def ps(code):
 import base64
 subprocess.run(['powershell.exe','-NoProfile','-EncodedCommand',base64.b64encode(code.encode('utf-16le')).decode()],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
def apply(origin):
 ps(r"""$ErrorActionPreference='Stop'; Stop-ScheduledTask -TaskName 'MKM-PiFidsV2-Display'; Get-CimInstance Win32_Process | Where-Object {$_.Name -in @('python.exe','pythonw.exe') -and ($_.CommandLine -like '*C:\Users\msmab\Run-Fids-Display.pyw*' -or $_.CommandLine -like '*C:\Users\msmab\AppData\Local\MKM\PiFidsV2-Test*--port 8802*')} | ForEach-Object {Stop-Process -Id $_.ProcessId -Force}""")
 c=json.loads(CONNECTION.read_text(encoding='utf-8-sig'));c['source']=origin
 tmp=CONNECTION.with_suffix('.cutover-pending');tmp.write_text(json.dumps(c));tmp.replace(CONNECTION)
 # Explicit approved-source transition. Preserve all cached flights/images while
 # releasing revision comparisons from the previously trusted source.
 with closing(sqlite3.connect(str(R/'data/receiver.sqlite'))) as db:
  db.execute('BEGIN IMMEDIATE');db.execute("UPDATE state SET version=0 WHERE airport='ROR'");db.execute("UPDATE displays SET version=0 WHERE airport='ROR'");db.commit()
 ps("Start-ScheduledTask -TaskName 'MKM-PiFidsV2-Display'")
if cmd in ('display-ntp-standby','display-ntp-02'):
 host='192.168.0.157' if cmd.endswith('standby') else '192.168.0.75'
 ps("$ErrorActionPreference='Stop'; Set-Service W32Time -StartupType Automatic; Start-Service W32Time; w32tm /config /manualpeerlist:'"+host+",0x8' /syncfromflags:manual /update; if($LASTEXITCODE -ne 0){throw 'NTP configuration failed'}; w32tm /resync /rediscover | Out-Null")
 for attempt in range(4):
  p=subprocess.run(['w32tm.exe','/resync','/rediscover'],capture_output=True,timeout=15)
  source=subprocess.check_output(['w32tm.exe','/query','/source'],timeout=8).decode(errors='replace').strip()
  if p.returncode==0 and host in source:print(json.dumps({'ntpSource':source,'synchronized':True}));sys.exit()
  time.sleep(1)
 raise RuntimeError('NTP synchronization not confirmed')
if cmd=='display-status':print(json.dumps(status()));sys.exit()
c=json.loads(CONNECTION.read_text(encoding='utf-8-sig'));origin,host=SOURCES[cmd]
if c['source'] not in [x[0] for x in SOURCES.values()]:sys.exit(65)
# Verify the proposed source with the existing terminal token before changing anything.
u=origin+'/api/feed?airport=ROR&displayId='+c['displayId']
with urlopen(Request(u,headers={'Authorization':'Bearer '+c['token']}),timeout=8) as r:feed=json.load(r)
if feed.get('airport')!='ROR' or feed.get('managerIdentity',{}).get('host')!=host:sys.exit(66)
backup=R/'data/backups'/('button-cutover-'+datetime.now().strftime('%Y%m%d-%H%M%S'));backup.mkdir(parents=True)
(backup/'connection.json').write_bytes(CONNECTION.read_bytes())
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
 raise RuntimeError('Target reception not confirmed')
except Exception:
 if previous!=origin:apply(previous)
 raise
