"""Pinned, noninteractive SSH backup pull. Source key is export-only."""
import hashlib
import ipaddress
import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .backup import MAX_BYTES
from .security import write_private


def settings(directory):
    config=json.loads((Path(directory)/'handover-source.json').read_text())
    ipaddress.ip_address(config['host'])
    from .ror_devices import IPS, SSH_USER
    if SSH_USER:
        if config['host']!=IPS['01'] or config['sourceHost']!='ROR-FIDS-01' or config['username']!=SSH_USER:
            raise ValueError('Unsupported source identity')
    elif config['username']!='mkmadmin' or config['sourceHost']!='ROR-FIDS-02':
        raise ValueError('Unsupported source identity')
    if config.get('transport')=='http-backup-v1':return config
    for field in ('sshExecutable','identityFile','knownHostsFile'):
        if not Path(config[field]).is_absolute() or not Path(config[field]).is_file():
            raise ValueError('SSH setup is incomplete')
    return config


def fetch(directory, airport):
    from .handover import HandoverInbox
    directory=Path(directory);config=settings(directory)
    generation=uuid.uuid4().hex
    target=directory/'handover-generations'/generation
    target.mkdir(parents=True,mode=0o700)
    archive=target/'manager-backup.zip'
    if config.get('transport')=='http-backup-v1':
        from .http_snapshot import download
        download(directory,archive)
    else:
        args=[config['sshExecutable'],'-T','-o','BatchMode=yes','-o','IdentitiesOnly=yes',
              '-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
              '-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2',
              '-o','UserKnownHostsFile='+config['knownHostsFile'],
              '-i',config['identityFile'],config['username']+'@'+config['host'],'pifids-export']
        from .pinned_ssh import run,fetch_archive
        if config.get('transport')=='chunks-v1':fetch_archive(args,directory=target,output=archive,max_bytes=MAX_BYTES)
        else:run(args,directory=target,output=archive,max_bytes=MAX_BYTES,timeout=120)
    receipt={'sourceHost':config['sourceHost'],'airport':airport,
             'receivedAt':datetime.now(timezone.utc).isoformat(),
             'sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}
    write_private(target/'receipt.json',receipt)
    inbox=HandoverInbox(directory/'manager.sqlite',airport,root=target)
    result=inbox.prepare()
    # Publish a new verified generation only after full validation; prior data survives failures.
    write_private(directory/'handover-current.json',{'generation':generation})
    prune(directory)
    return result


def prune(directory):
    import shutil,re
    root=Path(directory)/'handover-generations'
    if not root.exists():return
    folders=sorted([p for p in root.iterdir() if p.is_dir() and re.fullmatch('[a-f0-9]{32}',p.name)],key=lambda p:p.stat().st_mtime,reverse=True)
    verified=[p for p in folders if (p/'verified.json').exists()]
    failed=[p for p in folders if not (p/'verified.json').exists()]
    try:current=json.loads((Path(directory)/'handover-current.json').read_text())['generation']
    except (OSError,ValueError,KeyError):current=None
    for old in verified[24:]+failed[2:]:
        if old.name!=current:
            try:shutil.rmtree(old)
            except OSError:pass
