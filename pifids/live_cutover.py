"""Administrator-triggered, reversible handover for provisioned Windows managers."""
import json
import re
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.request import urlopen
from .security import write_private
from .backup import inspect_archive,MAX_BYTES
from .handover import HandoverInbox
from .cutover_common import export_archive


def approved_active_folder(root):
    root=Path(root).resolve()
    state=json.loads((root/'data/live-cutover-state.json').read_text())
    if state['phase'] not in ('promoting','emergency-promoting','active','returning','needs-attention'):return None
    active=Path(state['activeFolder']).resolve()
    if active.parent.parent!=(root/'data/active-handovers').resolve() or active.name!='manager':raise ValueError('Invalid active folder')
    return active


class LiveCutover:
    def __init__(self,store):
        self.directory=Path(store.path).parent
        self.store=store
        self.lock=threading.Lock()
        self.state_path=self.directory/'live-cutover-state.json'

    def config(self):
        c=json.loads((self.directory/'cutover-control.json').read_text())
        if c['sourceHost']!='192.168.0.75' or c['displayHost']!='192.168.0.206' or c['targetHost']!='192.168.0.229':raise ValueError('Unprovisioned topology')
        return c

    def state(self):
        return json.loads(self.state_path.read_text()) if self.state_path.exists() else {'phase':'idle'}

    def save(self,state):
        write_private(self.state_path,state)

    def status(self):
        state=self.state()
        return {'configured':(self.directory/'cutover-control.json').is_file(),
                'phase':state['phase'],'targetActive':state['phase'] in ('active','returning','needs-attention','emergency-promoting'),
                'display':state.get('display'),'lastError':state.get('lastError'),
                'clockSource':state.get('clockSource','ROR-FIDS-02'),'emergency':state.get('emergency',False),'backupCreatedAt':state.get('backupCreatedAt')}

    def remote(self,kind,command,archive=None,output=None):
        c=self.config()
        allowed={'source':('cutover-status','cutover-fence','cutover-export','cutover-unfence','cutover-import'),
                 'display':('display-status','display-to-standby','display-to-02','display-ntp-standby','display-ntp-02')}
        if command not in allowed[kind]:raise ValueError('Unsupported operation')
        host=c['sourceHost'] if kind=='source' else c['displayHost']
        user='mkmadmin' if kind=='source' else 'msuzuki'
        args=[c['sshExecutable'],'-T','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
              '-o','ConnectTimeout=10','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2',
              '-o','UserKnownHostsFile='+c['knownHostsFile'],'-i',c['identityFile'],user+'@'+host,command]
        with archive.open('rb') if archive else open(__import__('os').devnull,'rb') as incoming:
            if output:
                with output.open('wb') as out:
                    result=subprocess.run(args,stdin=incoming,stdout=out,stderr=subprocess.PIPE,timeout=100)
                if result.returncode or not 0<output.stat().st_size<=MAX_BYTES:raise ValueError('Snapshot transfer failed')
                return None
            result=subprocess.run(args,stdin=incoming,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=100)
        if result.returncode or len(result.stdout)>16384:raise ValueError('Remote operation failed')
        return json.loads(result.stdout)

    def audit(self,actor,action,state):
        with self.store.as_actor(actor):self.store.record_audit('ROR',action,state.get('id',''),None,{'phase':state['phase'],'display':state.get('display')})

    def task(self,action):
        subprocess.run(['schtasks.exe','/'+action,'/TN','MKM-PiFids-Active-Handover'],check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)

    def start_target(self):
        self.task('Run')
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            try:
                with urlopen('http://127.0.0.1:8820/login',timeout=2) as response:
                    if response.status==200:return
            except Exception:time.sleep(0.5)
        raise ValueError('Active manager startup not confirmed')

    def promote(self,actor):
        if not self.lock.acquire(blocking=False):raise ValueError('Cutover already running')
        state=self.state()
        try:
            if state['phase']=='active':return self.status()
            if state['phase'] not in ('idle','returned','failed'):raise ValueError('Return to 02 before another promotion')
            self.config()
            self.remote('display','display-status')
            state={'phase':'promoting','id':uuid.uuid4().hex};self.save(state)
            self.audit(actor,'cutover.promote.start',state)
            self.remote('source','cutover-fence')
            folder=self.directory/'active-handovers'/state['id'];folder.mkdir(parents=True)
            archive=folder/'source.zip';self.remote('source','cutover-export',output=archive)
            active=folder/'manager';inspect_archive(archive,'ROR',active)
            write_private(active/'manager-identity.json',{'role':'primary'})
            write_private(active/'site.json',{'airport':'ROR','timezone':'Pacific/Palau','lanAddress':'192.168.0.229'})
            state['activeFolder']=str(active);self.save(state)
            self.start_target()
            self.remote('display','display-ntp-standby');state['clockSource']='MSUZUKI';self.save(state)
            state['display']=self.remote('display','display-to-standby')
            if not state['display']['online'] or state['display']['source']!='http://192.168.0.229:8805':raise ValueError('Display acknowledgement missing')
            state['phase']='active';self.save(state)
            write_private(self.directory/'manager-identity.json',{'role':'primary'})
            self.audit(actor,'cutover.promote.complete',state)
            return self.status()
        except Exception:
            # Never stop a possible active target until the display is back on 02.
            if state.get('phase')=='promoting':
                try:
                    self.remote('display','display-ntp-02')
                    state['display']=self.remote('display','display-to-02')
                    self.remote('source','cutover-unfence')
                    try:self.task('End')
                    except Exception:pass
                    state['phase']='failed'
                except Exception:state['phase']='needs-attention'
                state['lastError']='Promotion interrupted; check status or return to 02';self.save(state)
            raise ValueError('Promotion was not completed; refresh cutover status') from None
        finally:self.lock.release()

    def emergency_promote(self,actor,backup_sha,isolated,loss_acknowledged):
        if isolated is not True or loss_acknowledged is not True:
            raise ValueError('Confirm physical isolation and snapshot data-loss boundary')
        if not isinstance(backup_sha,str) or not re.fullmatch('[a-f0-9]{64}',backup_sha):
            raise ValueError('Confirm the displayed verified snapshot')
        if not self.lock.acquire(blocking=False):raise ValueError('Cutover already running')
        state=self.state();started=False
        try:
            if state['phase']=='active' and state.get('emergency'):return self.status()
            retry=state.get('emergency') and state['phase'] in ('needs-attention','emergency-promoting')
            if not retry:
                if state['phase'] not in ('idle','returned','failed'):raise ValueError('Another cutover is pending')
                inbox=HandoverInbox(self.directory/'manager.sqlite','ROR')
                selected=inbox.root
                info=HandoverInbox(self.directory/'manager.sqlite','ROR',root=selected).prepare()
                if info['sha256']!=backup_sha:raise ValueError('Snapshot changed; review its timestamp again')
                state={'phase':'emergency-promoting','id':uuid.uuid4().hex,'emergency':True,
                       'backupSha':backup_sha,'backupCreatedAt':info['backupCreatedAt'],
                       'receivedAt':info['receivedAt'],'sourceIsolationConfirmed':True}
                self.save(state);started=True;self.audit(actor,'cutover.emergency.start',state)
                folder=self.directory/'active-handovers'/state['id'];folder.mkdir(parents=True)
                active=folder/'manager';inspect_archive(selected/'manager-backup.zip','ROR',active)
                write_private(active/'manager-identity.json',{'role':'primary'})
                write_private(active/'site.json',{'airport':'ROR','timezone':'Pacific/Palau','lanAddress':'192.168.0.229'})
                state['activeFolder']=str(active);self.save(state)
            elif state.get('backupSha')!=backup_sha:
                raise ValueError('Resume with the original confirmed snapshot')
            started=True
            # Deliberately no source-manager calls: isolation is a human precondition.
            self.start_target()
            clock=self.remote('display','display-ntp-standby')
            if '192.168.0.229' not in clock.get('ntpSource',''):raise ValueError('Standby NTP not confirmed')
            state['clockSource']='MSUZUKI';self.save(state)
            state['display']=self.remote('display','display-to-standby')
            if not state['display']['online'] or state['display']['source']!='http://192.168.0.229:8805':raise ValueError('Display acknowledgement missing')
            state['phase']='active';state.pop('lastError',None);self.save(state)
            write_private(self.directory/'manager-identity.json',{'role':'primary'})
            self.audit(actor,'cutover.emergency.complete',state)
            return self.status()
        except Exception:
            if started:
                state['phase']='needs-attention' if state.get('activeFolder') else 'failed';state['lastError']='Emergency handover incomplete; target retained. Review status and retry.';self.save(state)
            raise ValueError('Emergency handover was not confirmed; source manager was not contacted') from None
        finally:self.lock.release()

    def return_to_source(self,actor):
        if not self.lock.acquire(blocking=False):raise ValueError('Cutover already running')
        state=self.state()
        try:
            if state['phase'] in ('idle','returned'):return self.status()
            self.config();self.remote('source','cutover-status')
            state['phase']='returning';self.save(state)
            self.audit(actor,'cutover.return.start',state)
            active=Path(state['activeFolder']) if state.get('activeFolder') else None
            if active and active.exists():
                users_path=active/'manager-auth.users.json'
                if 'targetUsers' not in state:
                    state['targetUsers']=json.loads(users_path.read_text());self.save(state)
                write_private(users_path,{k:{**v,'active':False} for k,v in state['targetUsers'].items()})
                if not state.get('sourceImported'):
                    if not state.get('returnArchive'):
                        state['returnArchive']=str(export_archive(active,'manager-auth.json',state['targetUsers']));self.save(state)
                    self.remote('source','cutover-fence')
                    self.remote('source','cutover-import',archive=Path(state['returnArchive']))
                    state['sourceImported']=True;self.save(state)
            else:self.remote('source','cutover-unfence')
            self.remote('display','display-ntp-02');state['clockSource']='ROR-FIDS-02';self.save(state)
            state['display']=self.remote('display','display-to-02')
            if not state['display']['online'] or state['display']['source']!='http://192.168.0.75:8805':raise ValueError('Return acknowledgement missing')
            self.task('End')
            state['phase']='returned';state.pop('targetUsers',None);state.pop('lastError',None);self.save(state)
            write_private(self.directory/'manager-identity.json',{'role':'standby'})
            self.audit(actor,'cutover.return.complete',state)
            return self.status()
        except Exception:
            if state['phase']=='returning':
                state['phase']='needs-attention';state['lastError']='Return interrupted; retry return to 02';self.save(state)
            raise ValueError('Return is not confirmed; target service has been retained') from None
        finally:self.lock.release()
