"""Read local Tailscale status and resume an already enrolled node."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def executable(name='tailscale.exe'):
    if sys.platform == 'win32':
        candidate=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Tailscale'/name
        return candidate if candidate.is_file() else None
    if name != 'tailscale.exe':return None
    found=shutil.which('tailscale')
    return Path(found) if found else None


def status():
    cli=executable()
    result={'installed':bool(cli),'state':'not-installed','host':'','canReconnect':False}
    if not cli:return result
    result['state']='unavailable'
    try:
        process=subprocess.run([str(cli),'status','--json'],capture_output=True,encoding='utf-8-sig',timeout=6,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if len(process.stdout)>2*1024*1024:return result
        raw=json.loads(process.stdout)
        state=raw.get('BackendState')
        result['state']={'Running':'connected','Stopped':'disconnected','NeedsLogin':'needs-login','NeedsMachineAuth':'needs-approval','Starting':'starting','NoState':'starting'}.get(state,'unavailable')
        own=raw.get('Self') or {}
        result['host']=str(own.get('HostName',''))[:255]
        if state=='Running' and own.get('Online') is False:result['state']='unavailable'
        result['canReconnect']=result['state']=='disconnected'
    except (OSError,ValueError,TypeError,AttributeError,subprocess.SubprocessError):
        pass
    return result


def reconnect():
    current=status()
    if current['state']=='connected':return current
    if current['state']!='disconnected':
        raise ValueError('MKM setup is required before this management PC can reconnect.')
    cli=executable()
    try:
        process=subprocess.run([str(cli),'up','--timeout=10s'],capture_output=True,timeout=12,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if process.returncode:raise ValueError('Tailscale reconnect failed. Contact MKM support.')
    except (OSError,subprocess.SubprocessError):
        raise ValueError('Tailscale reconnect failed. Contact MKM support.') from None
    return status()


class TimedSupport:
    def __init__(self, database):
        self.path = Path(database).parent/'remote-support-service.json'

    def request(self, path, data=None):
        from .os_clock import NoRedirect
        from urllib.request import Request, build_opener, ProxyHandler
        config = json.loads(self.path.read_text(encoding='utf-8-sig'))
        if config.get('baseUrl') != 'http://127.0.0.1:8803':
            raise ValueError('Unexpected remote support endpoint')
        token = config.get('token')
        if not isinstance(token,str) or len(token)<48 or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError('Invalid support helper credential')
        body = json.dumps(data).encode() if data is not None else None
        req = Request(config['baseUrl']+path, data=body, headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
        try:
            with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=100 if path=='/start' else 12) as response:
                raw = response.read(16385)
            if len(raw)>16384:raise ValueError()
            result=json.loads(raw)
            if not isinstance(result,dict):raise ValueError()
            return result
        except Exception:
            raise ValueError('Remote support operation failed. Check the local support service.') from None

    def status(self):
        if not self.path.exists():return status()
        try:return self.request('/status')
        except ValueError:return {'timed':True,'available':False,'active':False,'state':'unavailable','canReconnect':False,'profiles':[]}

    def start(self, profile, minutes):
        if not isinstance(profile,str) or type(minutes) is not int or not (5<=minutes<=60 or minutes in (120,240,480)):
            raise ValueError('Invalid maintenance network or duration')
        return self.request('/start',{'profile':profile,'minutes':minutes})

    def extend(self, minutes, expected):
        if type(minutes) is not int or not 15<=minutes<=480 or type(expected) not in (int,float):
            raise ValueError('Invalid extension')
        return self.request('/extend',{'minutes':minutes,'expected':expected})

    def end(self):return self.request('/end',{})
    def reconnect(self):
        if self.path.exists():raise ValueError('Select a network and a support duration.')
        return reconnect()
