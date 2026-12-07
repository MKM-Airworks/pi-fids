"""Explicit 02 -> 01 handover and 01 -> 02 return using installed managers.

Configuration/preflight never fences editing or changes a display connection.
Only explicit promote/return methods can perform a handover.
"""
import json
import sqlite3
import subprocess
import tempfile
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from .live_cutover import LiveCutover
from .security import write_private
from .backup import inspect_archive, MAX_BYTES
from .cutover_common import export_archive
from .handover import HandoverInbox

SOURCE='192.168.0.75'
TARGET='192.168.0.157'
DISPLAYS={'192.168.0.206':'win10-departure-01','192.168.0.159':'lab-display-02'}

class PairedCutover(LiveCutover):
    def config(self):
        c=json.loads((self.directory/'cutover-control.json').read_text(encoding='utf-8-sig'))
        if c.get('mode')!='paired-inplace' or c.get('sourceHost')!=SOURCE or c.get('targetHost')!=TARGET:
            raise ValueError('Unprovisioned manager pair')
        items=c.get('displays',[])
        if {x.get('host'):x.get('displayId') for x in items}!=DISPLAYS or len(items)!=len(DISPLAYS):
            raise ValueError('Incomplete display pair')
        for x in items:
            if x.get('username')!=('msuzuki' if x['host']=='192.168.0.206' else 'mkmadmin'):raise ValueError('Unexpected display account')
        for key in ('sshExecutable','identityFile','knownHostsFile'):
            if not Path(c[key]).is_absolute() or not Path(c[key]).is_file():raise ValueError('SSH setup is incomplete')
        return c

    def status(self):
        state=self.state()
        try:self.config();configured=True
        except (OSError,ValueError,KeyError):configured=False
        checked=self.directory/'cutover-preflight.json'
        from .worker_bridge import bridge
        worker_online=bridge(self.directory).online()
        try:worker_mode=self.config().get('sourceTransport')=='worker-v1'
        except Exception:worker_mode=False
        return {'configured':configured,'phase':state['phase'],
                'targetActive':state['phase'] in ('active','returning','needs-attention','promoting'),
                'display':state.get('display'),'lastError':state.get('lastError'),
                'clockSource':state.get('clockSource','ROR-FIDS-02'),
                'emergency':False,'emergencyAvailable':False,'inPlace':True,
                'preflightVerified':checked.is_file(),'sourceTransport':'worker-v1' if worker_mode else 'legacy-ssh','sourceWorkerOnline':worker_online,
                'ready':configured and worker_mode and worker_online and checked.is_file() and state['phase'] in ('idle','returned','failed'),
                'activeConsole':'http://'+TARGET+':8806/',
                'returnAvailable':state['phase'] in ('active','returning','needs-attention')}

    def _remote_one(self,host,user,command,archive=None,output=None):
        c=self.config()
        if host==SOURCE:
            if c.get('sourceTransport')!='worker-v1':raise ValueError('SSH source control disabled')
            from .worker_bridge import bridge
            return bridge(self.directory).call(command,archive=archive,output=output)
        args=[c['sshExecutable'],'-T','-o','BatchMode=yes','-o','IdentitiesOnly=yes',
              '-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
              '-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2',
              '-o','UserKnownHostsFile='+c['knownHostsFile'],'-i',c['identityFile'],user+'@'+host,command]
        from .pinned_ssh import run,fetch_archive,send_archive
        if command=='cutover-export' and output:
            fetch_archive(args,directory=self.directory,output=output,max_bytes=MAX_BYTES);return None
        if command=='cutover-import' and archive:
            return send_archive(args,directory=self.directory,archive=archive,max_bytes=MAX_BYTES)
        result=run(args,directory=self.directory,incoming=archive,output=output,max_bytes=MAX_BYTES if output else 16384)
        return None if output else json.loads(result)

    def remote(self,kind,command,archive=None,output=None):
        c=self.config()
        if kind=='source':
            if command not in ('cutover-status','cutover-fence','cutover-export','cutover-unfence','cutover-import'):raise ValueError('Unsupported source operation')
            return self._remote_one(SOURCE,'mkmadmin',command,archive,output)
        if kind!='display' or command not in ('display-status','display-to-standby','display-to-02','display-ntp-standby','display-ntp-02'):raise ValueError('Unsupported display operation')
        results=[]
        for d in c['displays']:
            value=self._remote_one(d['host'],d['username'],command)
            results.append({'host':d['host'],**value})
        if command.startswith('display-ntp-'):
            expected=TARGET if command.endswith('standby') else SOURCE
            if not all(v.get('synchronized') and expected in v.get('ntpSource','') for v in results):raise ValueError('Display time source not confirmed')
            return {'synchronized':True,'ntpSource':expected,'displays':results}
        expected='http://'+(TARGET if command=='display-to-standby' else SOURCE)+':8805'
        if command!='display-status' and not all(v.get('online') and v.get('source')==expected for v in results):raise ValueError('Not all displays acknowledged the source')
        return {'online':all(v.get('online') for v in results),'source':results[0].get('source') if all(v.get('source')==results[0].get('source') for v in results) else 'mixed','displays':results}

    def preflight(self):
        if not self.lock.acquire(blocking=False):raise ValueError('Handover is busy')
        try:
            if self.state()['phase'] not in ('idle','returned','failed'):raise ValueError('Cannot prepare an active handover')
            c=self.config();source=self.remote('source','cutover-status')
            if source.get('fenced'):raise ValueError('Source is already fenced')
            displays=self.remote('display','display-status')
            if not displays['online'] or displays['source']!='http://'+SOURCE+':8805':raise ValueError('Displays are not receiving from 02')
            inbox=HandoverInbox(self.store.path,'ROR');snapshot=inbox.fetch();folder=inbox.root/('prepared-'+snapshot['sha256'])
            auth=json.loads((folder/'manager-auth.json').read_text())
            for d in displays['displays']:
                if d.get('tokenHash')!=auth['terminals'].get(d.get('displayId')):raise ValueError('Display token does not match the transferable configuration')
            report={'verifiedAt':datetime.now(timezone.utc).isoformat(),'sourceHost':'ROR-FIDS-02','targetHost':'ROR-FIDS-01',
                    'snapshotSha256':snapshot['sha256'],'flights':snapshot['flights'],'images':snapshot['images'],
                    'displays':[{'host':d['host'],'displayId':d['displayId'],'online':d['online']} for d in displays['displays']],
                    'activated':False,'sourceFenced':False,'displayConnectionsChanged':False}
            write_private(self.directory/'cutover-preflight.json',report)
            return report
        finally:self.lock.release()

    def _fence_local(self,state):
        users=self.directory/'lan-auth.users.json'
        if 'localUsers' not in state:state['localUsers']=json.loads(users.read_text());self.save(state)
        write_private(users,{k:{**v,'active':False} for k,v in state['localUsers'].items()})

    def _install(self,folder,fenced=False):
        # Site address, helper secrets, and application files remain local to 01.
        users=json.loads((folder/'manager-auth.users.json').read_text())
        with closing(sqlite3.connect(str(folder/'manager.sqlite'))) as src,closing(sqlite3.connect(str(self.store.path))) as dst:src.backup(dst)
        write_private(self.directory/'lan-auth.json',json.loads((folder/'manager-auth.json').read_text()))
        write_private(self.directory/'lan-auth.users.json',{k:{**v,'active':False} for k,v in users.items()} if fenced else users)

    def _stage(self,archive,folder):
        inspect_archive(archive,'ROR',folder)
        return folder

    def promote(self,actor):
        if not self.lock.acquire(blocking=False):raise ValueError('Cutover already running')
        state=self.state()
        try:
            if state['phase']=='active':return self.status()
            if not self.status()['ready']:raise ValueError('Complete read-only preflight before switching')
            displays=self.remote('display','display-status')
            if not displays['online'] or displays['source']!='http://'+SOURCE+':8805':raise ValueError('Displays are not on 02')
            state={'phase':'promoting','id':uuid.uuid4().hex};self.save(state);self.audit(actor,'cutover.promote.start',state)
            folder=self.directory/'paired-handovers'/state['id'];folder.mkdir(parents=True)
            state['localBackup']=str(export_archive(self.directory,'lan-auth.json'));self.save(state)
            self.remote('source','cutover-fence');state['sourceFenced']=True;self.save(state)
            archive=folder/'source.zip';self.remote('source','cutover-export',output=archive)
            staged=self._stage(archive,folder/'source');self._fence_local(state);state['installStarted']=True;self.save(state);self._install(staged)
            state['installed']=True;self.save(state)
            write_private(self.directory/'manager-identity.json',{'role':'primary'})
            self.remote('display','display-ntp-standby');state['clockSource']='ROR-FIDS-01';self.save(state)
            state['display']=self.remote('display','display-to-standby')
            state['phase']='active';state.pop('localUsers',None);self.save(state);self.audit(actor,'cutover.promote.complete',state)
            return self.status()
        except Exception:
            if state.get('phase')=='promoting':
                try:
                    self.remote('display','display-ntp-02');state['display']=self.remote('display','display-to-02')
                    if state.get('installStarted'):
                        self._fence_local(state);staged=self._stage(Path(state['localBackup']),self.directory/'paired-handovers'/state['id']/'rollback');self._install(staged)
                    elif state.get('localUsers'):write_private(self.directory/'lan-auth.users.json',state['localUsers'])
                    self.remote('source','cutover-unfence');write_private(self.directory/'manager-identity.json',{'role':'standby'});state['installed']=False;state['installStarted']=False;state.pop('localUsers',None);state['phase']='failed'
                except Exception:state['phase']='needs-attention'
                state['lastError']='Handover incomplete; inspect both displays before retrying';self.save(state)
            raise ValueError('Handover not completed; check status') from None
        finally:self.lock.release()

    def return_to_source(self,actor):
        if not self.lock.acquire(blocking=False):raise ValueError('Cutover already running')
        state=self.state()
        try:
            if state['phase'] in ('idle','returned'):return self.status()
            if not state.get('installed'):
                if state['phase']=='failed':return self.status()
                self.remote('display','display-ntp-02');state['display']=self.remote('display','display-to-02')
                if state.get('installStarted'):
                    staged=self._stage(Path(state['localBackup']),self.directory/'paired-handovers'/state['id']/'return-rollback');self._install(staged)
                elif state.get('localUsers'):write_private(self.directory/'lan-auth.users.json',state['localUsers'])
                self.remote('source','cutover-unfence');write_private(self.directory/'manager-identity.json',{'role':'standby'})
                state['phase']='returned';state.pop('localUsers',None);state.pop('lastError',None);self.save(state);return self.status()
            self.config();self.remote('source','cutover-status');state['phase']='returning';self.save(state);self.audit(actor,'cutover.return.start',state)
            self._fence_local(state)
            if not state.get('returnArchive'):state['returnArchive']=str(export_archive(self.directory,'lan-auth.json',state['localUsers']));self.save(state)
            self.remote('source','cutover-fence');self.remote('source','cutover-import',archive=Path(state['returnArchive']))
            state['sourceImported']=True;self.save(state)
            self.remote('display','display-ntp-02');state['clockSource']='ROR-FIDS-02';self.save(state)
            state['display']=self.remote('display','display-to-02')
            # The standby console remains accessible after return; imported records stay for reference.
            write_private(self.directory/'lan-auth.users.json',state['localUsers']);write_private(self.directory/'manager-identity.json',{'role':'standby'})
            state['phase']='returned';state.pop('localUsers',None);state.pop('lastError',None);self.save(state);self.audit(actor,'cutover.return.complete',state)
            return self.status()
        except Exception:
            if state.get('phase')=='returning':state['phase']='needs-attention';state['lastError']='Return incomplete; 01 retained for recovery';self.save(state)
            raise ValueError('Return not confirmed; inspect status before retrying') from None
        finally:self.lock.release()

    def emergency_promote(self,*args,**kwargs):
        raise ValueError('Emergency takeover is not enabled for this manager pair')
