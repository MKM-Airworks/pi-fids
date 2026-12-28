"""Fixed ROR inventory. No user-controlled host, executable or command."""
import concurrent.futures
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

IPS = {'01':'192.0.2.111', '02':'192.0.2.112'}
PILOT = 'RORFCA14'
PLAN = {'RORFAR01':'192.0.2.51'}
for prefix, numbers, offset in [('DE',range(1,4),60),('CA',range(1,15),10),('GE',range(1,7),40)]:
    for i in numbers:
        code = i*10+1 if prefix=='GE' else i
        PLAN[f'RORF{prefix}{code:02}'] = f'192.0.2.{offset+i}'

# RFC 5737 placeholders for offline tests only. Never infer a site's addresses.
SSH_USER = None
ARTWORK = {}
inventory = Path(__file__).with_name('ror-inventory.json')
if inventory.is_file():
    import ipaddress, re
    config = json.loads(inventory.read_text(encoding='utf-8-sig'))
    for kind in ('hd', 'full', 'old'):
        digest = config.get('artwork', {}).get(kind)
        if digest is not None:
            if not re.fullmatch('[a-f0-9]{64}', digest):
                raise ValueError('Invalid artwork digest')
            ARTWORK[kind] = digest
    managers, displays, user = config['managers'], config['displays'], config['sshUser']
    if set(managers) != set(IPS) or set(displays) != set(PLAN) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', user):
        raise ValueError('Invalid site inventory')
    addresses = list(managers.values()) + list(displays.values())
    if len(set(addresses)) != len(addresses) or any(str(ipaddress.IPv4Address(x)) != x for x in addresses):
        raise ValueError('Invalid site addresses')
    IPS, PLAN, SSH_USER = managers, {k: displays[k] for k in PLAN}, user

def check_ntp(target):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(4)
        s.connect((IPS[target],123))
        s.send(b'\x23'+bytes(47))
        p=s.recv(512)
    if len(p)<48 or p[0]>>6==3 or not 1<=p[1]<=15 or (p[0]&7)!=4:
        raise ValueError('NTP')
    if abs(int.from_bytes(p[40:44],'big')-2208988800-time.time())>5:
        raise ValueError('NTP')

class NoReply(Exception):
    pass

def connection_timeout(t,err):
    prefix='ssh: connect to host '+PLAN[t]+' port 2222: '
    return err.strip() in {prefix+x for x in ('Connection timed out','No route to host','Host is down')}

def request(t,command):
    if command not in ('display-status','display-to-01','display-to-02','display-recover-02'):
        raise ValueError('operation')
    if not SSH_USER:raise ValueError('Missing site inventory')
    key=Path.home()/'.ssh'/'ror_dvc_cutover'
    hosts=Path(__file__).with_name('ror_known_hosts')
    args=[str(Path(os.environ['SystemRoot'])/'System32/OpenSSH/ssh.exe'),
          '-F','none','-T','-p','2222','-i',str(key),'-o','BatchMode=yes',
          '-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
          '-o','UserKnownHostsFile='+str(hosts),'-o','GlobalKnownHostsFile='+str(hosts),
          '-o','ConnectTimeout=6','-o','ServerAliveInterval=4','-o','ServerAliveCountMax=3',
          SSH_USER+'@'+PLAN[t],command]
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'response'
        with (out.parent/'err').open('wb') as err, out.open('wb') as stream, subprocess.Popen(args,stdin=subprocess.DEVNULL,
                stdout=stream,stderr=err,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0) as proc:
            try:
                end=time.monotonic()+(20 if command=='display-status' else 155)
                while proc.poll() is None and time.monotonic()<end:
                    time.sleep(.35)
                    raw=out.read_bytes()
                    if len(raw)>65536: raise ValueError('response')
                    if command!='display-status' and b'SUCCESS:' in raw and raw.rstrip().endswith(b'}'):
                        break
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=8)
        if command=='display-status':
            if proc.returncode==255 and not out.stat().st_size and connection_timeout(t,(out.parent/'err').read_text(errors='replace')):
                raise NoReply(t)
            if proc.returncode!=0:raise ValueError('status')
            data=json.loads(out.read_bytes())
            if data.get('displayId')!=t:raise ValueError('identity')
            return data

def matches(s,target):
    ip=IPS[target]
    return (s.get('online') is True and 0<=float(s.get('ageSeconds',99))<15
            and s.get('source')=='http://'+ip+':8805'
            and s.get('ntpSource','').split(',')[0].strip()==ip
            and s.get('manager',{}).get('host')=='ROR-FIDS-'+target
            and s.get('manager',{}).get('role')=='primary')

def device(t,target,move=False,emergency=False):
    try:
        try:s=request(t,'display-status')
        except NoReply:
            try:s=request(t,'display-status')
            except NoReply:return None
        if target=='return-check':
            return any(s.get('source')=='http://'+ip+':8805' and s.get('ntpSource','').split(',')[0].strip()==ip for ip in IPS.values())
        if matches(s,target):return True
        other='01' if target=='02' else '02'
        if not move or s.get('source')!='http://'+IPS[other]+':8805':return False
        if not s.get('online') and not emergency:return False
        request(t,'display-recover-02' if emergency else 'display-to-'+target)
        for _ in range(3):
            if matches(request(t,'display-status'),target):return True
            time.sleep(2)
    except Exception:
        return False
    return False

def batch(ids,target,progress,move=False,emergency=False):
    done=[]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for i in range(0,len(ids),3):
            group=ids[i:i+3]
            results=list(pool.map(lambda t:device(t,target,move,emergency),group))
            done.extend(t for t,ok in zip(group,results) if ok)
            skip=getattr(progress,'skip',None)
            silent=[t for t,v in zip(group,results) if v is None and skip and not emergency]
            if silent:skip(silent)
            failed=[t for t in group if t not in done and t not in silent]
            progress(done,failed)
            if move and failed:break
    return done

def capable():
    def ready(t):
        try:return request(t,'display-status').get('offlineRecovery')=='ROR-02-v1'
        except Exception:return False
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        return [t for t,ok in zip(PLAN,pool.map(ready,PLAN)) if ok]
