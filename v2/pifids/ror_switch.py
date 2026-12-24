"""ROR 01 primary / 02 coordinator. Keep the ordinary standby DB untouched."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import threading
import time
import uuid
from contextlib import closing,contextmanager
from datetime import datetime
from urllib.request import Request,build_opener,ProxyHandler

from .backup import inspect_archive
from .cutover_peer import signature
from .handover import HandoverInbox
from .manager_identity import identity
from .os_clock import NoRedirect
from .ror_devices import SSH_USER,PLAN,IPS,PILOT,batch,check_ntp,capable
from .security import write_private
from .store import Store

API='/api/ror-switch'
LINK=API+'/peer'
def require(ok,message):
 if not ok:raise ValueError(message)
def fingerprint(path):
 out={}
 with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
  db.execute('begin')
  for name,sql in db.execute("select name,sql from sqlite_master where type='table' and name not like 'sqlite_%' order by name"):
   if name in ('clock_state','audit_log'):continue
   require(name.replace('_','').isalnum(),'Unexpected table')
   cols=[r[1] for r in db.execute('pragma table_info("'+name+'")')]
   keep=[i for i,n in enumerate(cols) if not(name=='daily_rollover' and n=='checked_at')]
   def atom(v):return ['blob',hashlib.sha256(v).hexdigest()] if isinstance(v,bytes) else ['value',v]
   rows=sorted(json.dumps([atom(row[i]) for i in keep],sort_keys=True) for row in db.execute('select * from "'+name+'"'))
   out[name]=hashlib.sha256(json.dumps([sql,rows]).encode()).hexdigest()
 return out


def stamp(path):
    return hashlib.sha256(json.dumps(fingerprint(path),sort_keys=True).encode()).hexdigest()

def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

def role(db):
    return identity(db)['role']

def local_number():
    return {f'ROR-FIDS-{k}':k for k in IPS}.get(socket.gethostname().upper())

@contextmanager
def sync_lock(directory):
    if os.name!='nt':
        yield
        return
    import msvcrt
    with (directory/'ror-maintenance.lock').open('a+b') as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

class RorSwitch:
    def __init__(self,store,number):
        self.store=store
        self.db=Path(store.path)
        self.d=self.db.parent
        self.number=number
        self.peer='02' if number=='01' else '01'
        self.inbox=HandoverInbox(self.db,'ROR')
        self.statefile=self.d/'ror-panel.json'
        self.lock=threading.RLock()
        self.writes=threading.RLock()
        self.busy=False
        self.seen={}
        self.state=read(self.statefile) if self.statefile.exists() else dict(phase='idle',rev='start')
        self.overlay=None
        if self.state.get('overlay'):
            try:self.load_overlay()
            except Exception:self.save(error='snapshot')

    def load_overlay(self):
        file=self.d/'ror-panel'/self.state['run']/'manager.sqlite'
        require(file.is_file() and stamp(file)==self.state['digest'],'snapshot')
        self.overlay=Store(file)

    def save(self,**fields):
        with self.lock:
            new=dict(self.state,**fields)
            new.update(rev=uuid.uuid4().hex,updated=int(time.time()))
            write_private(self.statefile,new)
            self.state=new

    def hold(self):
        return self.state['phase']!='idle' or self.busy

    def set_role(self,value):
        write_private(self.d/'manager-identity.json',{'role':value})
        require(role(self.db)==value,'role')

    def key(self):
        key=read(self.d/'ror-panel-key.json')['key']
        require(len(bytes.fromhex(key))==32,'key')
        return key

    def rpc(self,op,**args):
        nonce=secrets.token_hex(20)
        stamp_s=str(int(time.time()))
        body=json.dumps(dict(op=op,args=args,to=self.peer)).encode()
        key=self.key()
        headers={'Content-Type':'application/json','X-Ror-Time':stamp_s,'X-Ror-Nonce':nonce,
                 'X-Ror-Mac':signature(key,'POST',LINK,stamp_s,nonce,body)}
        req=Request('http://'+IPS[self.peer]+':8806'+LINK,data=body,headers=headers)
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=18) as r:
            raw=r.read(32768)
            require(hmac.compare_digest(r.headers.get('X-Ror-Reply',''),signature(key,'REPLY',LINK,stamp_s,nonce,raw)),'peer')
            return json.loads(raw)

    def receive(self,h):
        try:
            require(h.client_address[0]==IPS[self.peer] and h.server.server_address==(IPS[self.number],8806),'peer')
            size=int(h.headers['Content-Length'])
            require(0<size<=2048,'size')
            body=h.rfile.read(size)
            ts=h.headers['X-Ror-Time']
            nonce=h.headers['X-Ror-Nonce']
            key=self.key()
            require(len(nonce)==40 and abs(time.time()-int(ts))<30,'time')
            require(hmac.compare_digest(h.headers['X-Ror-Mac'],signature(key,'POST',LINK,ts,nonce,body)),'mac')
            msg=json.loads(body)
            require(msg['to']==self.number,'target')
            with self.lock:
                self.seen={k:v for k,v in self.seen.items() if v>time.time()}
                require(nonce not in self.seen,'duplicate')
                self.seen[nonce]=time.time()+65
            result=self.dispatch(msg['op'],**msg['args'])
            raw=json.dumps(result).encode()
            h.send_response(200)
            h.send_header('Content-Type','application/json')
            h.send_header('Cache-Control','no-store')
            h.send_header('X-Ror-Reply',signature(key,'REPLY',LINK,ts,nonce,raw))
            h.send_header('Content-Length',str(len(raw)))
            h.end_headers()
            h.wfile.write(raw)
        except Exception:
            h.send(409,{'error':'Peer action unavailable'})

    def dispatch(self,op,**args):
        if self.number=='02':
            if op=='status':return self.status()
            require(op=='action' and args['action'] in ('check','switch','continue','return','cancel'),'operation')
            return self.submit(**args)
        with self.writes:
            run=args['run']
            phase=self.state['phase']
            same=run==self.state.get('run')
            if op=='return_check':
                require(same and phase in ('locked','standby','returning') and stamp(self.db)==args['digest'],'changed')
            elif op=='check':
                require(phase=='idle' and role(self.db)=='primary','not idle')
            elif op=='freeze':
                require(phase=='idle' and role(self.db)=='primary','not idle')
                self.save(phase='locked',run=run)
            elif op=='demote':
                require(same and phase=='locked' and stamp(self.db)==args['digest'],'changed')
                self.set_role('standby')
                self.save(phase='standby')
            elif op=='restore':
                require(same and phase in ('locked','standby','returning'),'run')
                require(stamp(self.db)==args['digest'],'source changed')
                self.set_role('primary')
                self.save(phase='returning')
            elif op=='release':
                require(role(self.db)=='primary' and ((same and phase in ('locked','returning')) or phase=='idle'),'release')
                self.save(phase='idle')
            else:raise ValueError('operation')
            return {'role':role(self.db),'phase':self.state['phase'],'digest':stamp(self.db)}

    def recovery_code(self,run,minute,digest):
        payload=f'ROR-fence-01-v1/{run}/{minute}/{digest}'.encode()
        tag=hmac.new(bytes.fromhex(self.key()),payload,'sha256').hexdigest()[:24]
        return f'{run}-{minute}-{tag}'

    def console_status(self,local):
        result=self.status()
        if local and self.number=='01' and result['phase']=='unreachable':
            result.update(localPhase=self.state['phase'],rev=self.state['rev'])
        if (local and self.number=='02' and result['phase']=='emergency'
                and not result.get('drill') and not result['busy'] and result.get('step')=='complete'
                and role(self.db)=='primary' and self.overlay is not None):
            result['pair']=self.recovery_code(self.state['run'],int(time.time()//60),self.state['digest'])
        return result

    def isolated_lan(self):
        # Refuse missing adapters, ambiguous state and command errors.
        import subprocess
        probe="""$ErrorActionPreference='Stop'
$a=@(Get-NetIPAddress -AddressFamily IPv4 -IPAddress __PRIMARY_IP__)
if($a.Count -ne 1){exit 2}
$n=Get-NetAdapter -InterfaceIndex $a[0].InterfaceIndex
if($n.Status -ne 'Disconnected'){exit 3}
exit 0""".replace('__PRIMARY_IP__',IPS['01'])
        require(os.name=='nt' and subprocess.run(['powershell.exe','-NoProfile','-NonInteractive',
            '-Command',probe],capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW).returncode==0,'isolation')

    def fence_local(self,rev,code,confirmed,actor):
        with self.writes,self.lock,sync_lock(self.d):
            require(self.number=='01' and confirmed is True and rev==self.state['rev'],'isolation')
            run,minute,_=code.strip().split('-')
            require(uuid.UUID(hex=run).hex==run and 0<=int(time.time()//60)-int(minute)<=10,'generation')
            digest=stamp(self.db)
            require(hmac.compare_digest(self.recovery_code(run,minute,digest),code.strip()),'changed')
            self.isolated_lan()
            if self.state['phase']=='idle':
                require(run!=self.state.get('run') and role(self.db)=='primary','role')
                self.dispatch('freeze',run=run)
            require(self.state['phase']=='locked' and self.state['run']==run,'phase')
            self.dispatch('demote',run=run,digest=digest)
            self.save(actor=actor,step='fenced')
            return {'accepted':True}

    def status(self):
        if self.number=='01':
            try:result=self.rpc('status')
            except Exception:return {'phase':'unreachable','number':'01','local':role(self.db),'busy':False}
        else:
            with self.lock:
                result={k:v for k,v in self.state.items() if k not in ('digest','run')}
                result['busy']=self.busy
            if result['phase']=='armed':result['exercise']=self.state['run']
            try:
                info=self.inbox.status()
                if info.get('state')=='verified':
                    result.update(snapshot=info['sha256'],saved=info['backupCreatedAt'])
            except Exception:pass
        return dict(result,number=self.number,local=role(self.db))

    def submit(self,action,rev,actor,sha='',isolated=False,loss=False):
        if self.number=='01':
            require(action!='emergency','02 only')
            return self.rpc('action',action=action,rev=rev,actor=actor)
        with self.lock:
            require(not self.busy and rev==self.state['rev'],'refresh')
            phase=self.state['phase']
            require(action in self.allowed(phase),'phase')
            if action=='simulate':
                require(isolated is True and loss is True and sha==self.state['run'],'isolation')
            if action=='continue':require(self.overlay is not None,'snapshot')
            if action=='emergency':
                require(len(self.state.get('emergencyReady',[]))==len(PLAN),'DVC update required')
                require(sha and sha==self.status().get('snapshot') and isolated is True and loss is True,'isolation')
            self.busy=True
            try:
                self.save(actor=actor,action=action,step='starting',error='',done=[],failed=[],total=0)
                threading.Thread(target=self.run,args=(action,sha),daemon=True).start()
            except Exception:
                self.busy=False
                raise
        return {'accepted':True}

    @staticmethod
    def allowed(phase):
        return {'idle':('check','switch','emergency','arm'),'pilot':('continue','return'),
                'active':('return',),'outbound':('return',),'returning':('return',),
                'preparing':('cancel',),'emergency':('retry','recover'),
                'arming':('abort',),'armed':('simulate','abort'),
                'recovering':('recover',),'unlocking':('recover',)}.get(phase,())

    def devices(self,target,ids,move=False,emergency=False):
        self.save(step=('move' if move else 'verify')+target,done=[],failed=[],total=len(ids))
        skipped=set()
        def progress(done,failed):
            fields=dict(done=list(done),failed=sorted(set(self.state['failed']+failed)))
            if not emergency:
                fields['skipped']=sorted((set(self.state.get('skipped',[]))-set(done))|skipped)
            self.save(**fields)
        if not emergency:progress.skip=skipped.update
        ok=batch(ids,target,progress,move,emergency)
        require(set(ok)|skipped==set(ids),'terminals')
        return list(ok)

    def pilot(self,ids):
        require(bool(ids),'terminals')
        return next((t for t in [PILOT]+sorted(t for t in PLAN if t.startswith('RORFCA'))+list(PLAN) if t in ids),None)

    def verified(self,target,ids):
        ok=self.devices(target,ids)
        require(bool(ok),'terminals')
        self.save(step='partial' if self.state.get('skipped') else 'complete')
        return ok

    def stage(self,run,sha=None):
        root=self.inbox.root
        package=root/'manager-backup.zip'
        receipt=read(root/'receipt.json')
        require(receipt['sourceHost']=='ROR-FIDS-01' and receipt['airport']=='ROR','source')
        require(hashlib.sha256(package.read_bytes()).hexdigest()==receipt['sha256'],'snapshot')
        if sha:require(sha==receipt['sha256'],'generation')
        target=self.d/'ror-panel'/run
        info=inspect_archive(package,'ROR',target)
        age=time.time()-datetime.fromisoformat(info['createdAt']).timestamp()
        require(-60<age<(86400 if sha else 300),'age')
        keys=read(target/'manager-auth.json')['terminals']
        local=read(self.d/'lan-auth.json')['terminals']
        require(all(keys[t]==local[t] for t in PLAN),'credentials')
        path=target/'manager.sqlite'
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            ids={r[0] for r in db.execute("select display_id from terminals where airport='ROR'")}
            require(ids in (set(PLAN),set(PLAN)|{'RORFSPRE'}),'inventory')
        value=stamp(path)
        self.overlay=Store(path)
        require(stamp(path)==value,'schema')
        self.save(digest=value,savedAt=info['createdAt'])
        return value

    def clear(self):
        self.save(phase='idle',overlay=False,drill=False,step='partial' if self.state.get('skipped') else 'complete')
        # The inactive snapshot is retained for diagnostic rollback.
        self.overlay=None

    def test(self):
        check_ntp('01')
        check_ntp('02')
        require(role(self.db)=='standby','role')
        require(read(self.d/'cutover-staging/ROR-20261219/site.json')['displays']==PLAN,'inventory')
        self.rpc('check',run='probe')
        self.save(skipped=[],pilotId='',eligible=[])
        ids=self.verified('01',list(PLAN))
        self.save(pilotId=self.pilot(ids),eligible=ids)

    def run(self,op,sha):
        try:
            with self.writes, sync_lock(self.d):
                self.execute(op,sha)
        except Exception as exc:
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in (
                'terminals','source','role','snapshot','age','credentials','inventory',
                'generation','NTP','changed','schema','reachable','stale','pilot') else 'operation'
            self.save(error=reason)
            if self.state['phase']=='preparing':
                try:self.cancel()
                except Exception:self.save(error='release')
        finally:
            with self.lock:self.busy=False

    def cancel(self):
        require(role(self.db)=='standby','role')
        self.rpc('release',run=self.state['run'])
        self.clear()

    def strict(self,target,move=False):
        ids=self.devices(target,list(PLAN),move)
        require(set(ids)==set(PLAN) and not self.state.get('skipped'),'terminals')

    def arm(self):
        # Only a planned exercise may fence 01 in advance.
        self.test()
        require(set(self.state['eligible'])==set(PLAN) and set(capable())==set(PLAN),'terminals')
        run=uuid.uuid4().hex
        self.save(phase='preparing',run=run,step='snapshot',drill=True)
        src=self.rpc('freeze',run=run)
        self.inbox.fetch()
        value=self.stage(run)
        require(value==src['digest'] and src['phase']=='locked','changed')
        self.strict('01')
        self.save(phase='arming',step='roles',overlay=True)
        peer=self.rpc('demote',run=run,digest=value)
        require(peer==dict(role='standby',phase='standby',digest=value),'changed')
        self.save(phase='armed',step='isolatable',pilotId='')

    def recover(self,abort):
        run=self.state['run']
        phase=self.state['phase']
        require(phase in (('arming','armed') if abort else ('emergency','recovering','unlocking')),'phase')
        value=self.state['digest']
        check_ntp('01')
        if phase!='unlocking':
            require(self.overlay is not None and stamp(Path(self.overlay.path))==value,'snapshot')
            peer=self.rpc('return_check',run=run,digest=value)
            require(peer['digest']==value,'changed')
            if phase=='emergency':
                require(peer['phase']=='standby' and peer['role']=='standby','role')
                require(role(self.db)=='primary','role')
                check_ntp('02')
                self.save(skipped=[])
                self.strict('02')
            elif abort:
                require(role(self.db)=='standby' and peer['phase'] in ('locked','standby'),'role')
            else:
                require((peer['phase']=='standby' and peer['role']=='standby') or
                        (role(self.db)=='standby' and peer['phase'] in ('returning','locked','standby')),'role')
            self.save(skipped=[])
            self.strict('return-check')
            self.save(phase='recovering',step='roles')
            self.set_role('standby')
            peer=self.rpc('restore',run=run,digest=value)
            require(peer==dict(phase='returning',role='primary',digest=value),'changed')
            self.strict('01',True)
            self.strict('01')
            self.save(phase='unlocking',step='release')
        require(role(self.db)=='standby','role')
        self.strict('01')
        peer=self.rpc('release',run=run)
        require(peer['phase']=='idle' and peer['role']=='primary','role')
        self.clear()

    def execute(self,op,sha):
        if op=='arm':return self.arm()
        if op in ('abort','recover'):return self.recover(op=='abort')
        if op=='check':
            self.test()
            self.save(emergencyReady=capable())
            return
        if op=='cancel':return self.cancel()
        if op=='switch':
            self.test()
            run=uuid.uuid4().hex
            self.save(phase='preparing',run=run,step='snapshot',done=[])
            src=self.rpc('freeze',run=run)
            self.inbox.fetch()
            value=self.stage(run)
            require(value==src['digest'],'changed')
            self.save(phase='outbound',step='roles',overlay=True)
            self.rpc('demote',run=run,digest=value)
            self.set_role('primary')
            available=list(self.state['eligible'])
            while available:
                pilot=self.pilot(available)
                self.save(pilotId=pilot)
                if self.devices('02',[pilot],True):break
                available.remove(pilot)
            require(bool(available),'terminals')
            self.save(eligible=available)
            self.save(phase='pilot',step='complete')
        elif op=='continue':
            require(role(self.db)=='primary','role')
            check_ntp('02')
            pilot=self.state['pilotId']
            ids=self.state['eligible']
            self.devices('02',[pilot])
            self.save(phase='outbound')
            self.devices('02',[t for t in ids if t!=pilot],True)
            self.verified('02',[t for t in ids if t not in self.state.get('skipped',[])])
            self.save(phase='active')
        elif op=='return':
            run=self.state['run']
            check_ntp('01')
            self.rpc('return_check',run=run,digest=self.state['digest'])
            ids=self.devices('return-check',list(PLAN))
            require(bool(ids),'terminals')
            self.save(phase='returning',step='roles')
            # Keep serving the same copy on 02 until the final readback from 01.
            self.set_role('standby')
            self.rpc('restore',run=run,digest=self.state['digest'])
            pilot=self.state.get('pilotId',PILOT)
            ordered=([pilot] if pilot in ids else [])+[t for t in ids if t!=pilot]
            moved=self.devices('01',ordered,True)
            self.verified('01',moved)
            self.save(phase='preparing',overlay=False)
            self.cancel()
        elif op in ('emergency','retry','simulate'):
            if op=='simulate':
                require(self.state['phase']=='armed' and role(self.db)=='standby','role')
                require(sha==self.state['run'],'generation')
                require(set(capable())==set(PLAN),'terminals')
            # No contact with 01 to fetch, change its state or resume replication.
            check_ntp('02')
            if op=='emergency':
                require(set(capable())==set(PLAN),'DVC update required')
                require(role(self.db)=='standby','role')
                self.save(run=uuid.uuid4().hex,step='snapshot',drill=False)
                self.stage(self.state['run'],sha)
            require(self.overlay is not None and stamp(Path(self.overlay.path))==self.state['digest'],'snapshot')
            for port in (8805,8806):
                try:s=socket.create_connection((IPS['01'],port),timeout=3)
                except OSError:continue
                s.close()
                raise ValueError('reachable')
            self.save(phase='emergency',overlay=True,skipped=[],pilotId='')
            self.set_role('primary')
            self.devices('02',list(PLAN),True,True)
            self.devices('02',list(PLAN),False,True)
            self.save(step='complete')
        else:raise ValueError('operation')

    def feed_store(self):
        if self.number=='02' and self.state.get('overlay'):
            require(self.overlay is not None,'snapshot')
            return self.overlay
        return self.store

def attach(store,security):
    number=local_number()
    if not SSH_USER or not number or security.config()['airport']!='ROR':return None
    if not (Path(store.path).parent/'ror-panel-key.json').is_file():return None
    if not hasattr(store,'ror_switch'):
        store.ror_switch=RorSwitch(store,number)
    return store.ror_switch
