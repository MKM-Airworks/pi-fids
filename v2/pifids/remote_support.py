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
