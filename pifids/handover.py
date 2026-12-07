"""Receive a pinned-transport backup without activating it or changing displays."""
import hashlib
import json
import threading
from datetime import datetime,timezone
from pathlib import Path
from .backup import inspect_archive, MAX_BYTES
from .security import write_private


class HandoverInbox:
    def __init__(self, database, airport, root=None):
        self.directory = Path(database).parent
        self.explicit_root = Path(root) if root else None
        self.airport = airport
        self.lock = threading.Lock()

    @property
    def root(self):
        if self.explicit_root is not None:return self.explicit_root
        pointer=self.directory/'handover-current.json'
        if not pointer.exists():return self.directory/'handover-inbox'
        import re
        generation=json.loads(pointer.read_text(encoding='utf-8-sig'))['generation']
        if not isinstance(generation,str) or not re.fullmatch('[a-f0-9]{32}',generation):raise ValueError('Invalid received generation')
        return self.directory/'handover-generations'/generation

    def fetch(self):
        if not self.lock.acquire(blocking=False):raise ValueError('Transfer is already running')
        try:
            from .handover_transport import fetch
            from .security import write_private
            status_path=self.directory/'handover-fetch-status.json'
            previous=json.loads(status_path.read_text(encoding='utf-8-sig')) if status_path.exists() else {}
            attempt={**previous,'state':'fetching','lastAttemptAt':datetime.now(timezone.utc).isoformat()}
            write_private(status_path,attempt)
            try:
                result=fetch(self.directory,self.airport)
                write_private(status_path,{**attempt,'state':'ok','lastSuccessAt':result['receivedAt']})
                return result
            except Exception:
                write_private(status_path,{**attempt,'state':'failed'})
                from .handover_transport import prune
                prune(self.directory)
                raise
        finally:self.lock.release()

    def status(self):
        extra={}
        for name,key in [('handover-fetch-status.json','fetchStatus'),('handover-schedule.json','schedule')]:
            path=self.directory/name
            if path.exists():extra[key]=json.loads(path.read_text(encoding='utf-8-sig'))
        receipt = self.root/'receipt.json'
        if not receipt.is_file():
            return {**extra,'state':'empty','activationAvailable':False,'fetchConfigured':(self.directory/'handover-source.json').is_file()}
        info = json.loads(receipt.read_text(encoding='utf-8'))
        report = self.root/'verified.json'
        result = json.loads(report.read_text(encoding='utf-8-sig')) if report.exists() else {'state':'received'}
        return {**result,**extra,'sourceHost':info['sourceHost'],'receivedAt':info['receivedAt'],
                'sha256':info['sha256'],'activationAvailable':False,'fetchConfigured':(self.directory/'handover-source.json').is_file()}

    def prepare(self):
        with self.lock:
            receipt = json.loads((self.root/'receipt.json').read_text(encoding='utf-8'))
            if receipt.get('airport') != self.airport:
                raise ValueError('Airport mismatch')
            package = self.root/'manager-backup.zip'
            if package.stat().st_size > MAX_BYTES:
                raise ValueError('Backup is too large')
            digest = hashlib.sha256(package.read_bytes()).hexdigest()
            if digest != receipt.get('sha256'):
                raise ValueError('Transport checksum mismatch')
            folder = self.root/('prepared-'+digest)
            # Always validate the received archive; a previous result is not proof.
            info = inspect_archive(package,self.airport)
            if not folder.exists():
                inspect_archive(package,self.airport,folder)
            # Validate persisted copies again, not only the incoming archive.
            from .backup import validate_database, validate_auth
            from tempfile import TemporaryDirectory
            with TemporaryDirectory(dir=self.root) as temporary:
                counts = validate_database(folder/'manager.sqlite',Path(temporary),self.airport)
            validate_auth(json.loads((folder/'manager-auth.json').read_bytes()),
                          json.loads((folder/'manager-auth.users.json').read_bytes()),self.airport)
            result = {'state':'verified','airport':self.airport,'backupCreatedAt':info['createdAt'],
                      **counts,'users':info['users'],'activated':False,'feedEnabled':False,
                      'webCredentialIncluded':False,'osClockSecretsIncluded':False}
            write_private(self.root/'verified.json',result)
            return self.status()
