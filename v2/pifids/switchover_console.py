"""Admin console for isolated, local switchover rehearsals.

Live transport/receiver provisioning is intentionally unavailable. Enabling the
rehearsal creates local copies and a synthetic receiver, never contacts a peer.
"""
import hashlib
import json
import shutil
import sqlite3
import threading
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

from .security import Security, write_private
from .store import Store, validate
from .switchover import Switchover


class ConsoleSwitchover:
    def __init__(self, store, security):
        self.store, self.security = store, security
        self.root = Path(store.path).parent / 'switchover-rehearsals'
        self.lock = threading.Lock()
        self.flow = Switchover(self.root / 'job.json', {step: self.step for step in (
            'validate_target', 'snapshot', 'restore_target', 'verify_target',
            'switch_displays', 'verify_displays')})

    def enabled(self):
        try:
            return json.loads(Path(self.store.path).with_name('switchover-console.json').read_text()) == {'mode': 'rehearsal'}
        except (OSError, ValueError):
            return False

    def status(self):
        return {'mode': 'rehearsal' if self.enabled() else 'not-configured',
                'liveSwitchAvailable': False, 'job': self.flow.status()}

    def start(self):
        if not self.enabled():
            raise ValueError('Switchover is not configured')
        with self.lock:
            self.flow.start('local-snapshot', 'isolated-local-target',
                            self.security.config()['airport'], ['switchover-trial-display'])
            return self.status()

    def advance(self, identifier):
        if not self.enabled():
            raise ValueError('Switchover is not configured')
        with self.lock:
            if identifier != self.flow.status().get('id'):
                raise ValueError('Switchover ID mismatch')
            self.flow.advance()
            return self.status()

    @staticmethod
    def snapshot(source, target):
        pending = target.with_suffix('.pending')
        pending.unlink(missing_ok=True)
        with closing(sqlite3.connect(str(source))) as src, closing(sqlite3.connect(str(pending))) as dst:
            src.backup(dst)
        with closing(sqlite3.connect(str(pending))) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Snapshot integrity failed')
        pending.replace(target)

    @staticmethod
    def signature(store, airport):
        state = store.read(airport)
        return hashlib.sha256(json.dumps({'version': state['version'], 'flights': [validate(f,state['timezone']) for f in state['flights']]},
                                          sort_keys=True).encode()).hexdigest()

    def step(self, job):
        from .receiver import ReceiverStore, sync_once
        from .lan import feed_handler
        folder = self.root / job['id']
        folder.mkdir(parents=True, exist_ok=True)
        step, airport = job['step'], job['airport']
        snapshot, target = folder / 'snapshot.sqlite', folder / 'target.sqlite'
        if step == 'validate_target':
            if airport != self.security.config()['airport']:
                raise ValueError('Airport mismatch')
            if shutil.disk_usage(folder).free < max(64*1024*1024, Path(self.store.path).stat().st_size*5):
                raise ValueError('Insufficient free space')
        elif step == 'snapshot':
            self.snapshot(self.store.path, snapshot)
        elif step == 'restore_target':
            self.snapshot(snapshot, target)
        elif step == 'verify_target':
            if self.signature(Store(snapshot), airport) != self.signature(Store(target), airport):
                raise ValueError('Restored publication mismatch')
        elif step == 'switch_displays':
            # The credential and display exist only in the isolated target copy.
            auth = self.security.config().copy()
            auth['terminals'] = {}
            write_private(folder/'auth.json', auth)
            target_security = Security(folder/'auth.json')
            connection, _ = target_security.issue_connection(job['displays'][0], 'http://127.0.0.1', replace=True)
            target_store = Store(target)
            class QuietFeed(feed_handler(target_store, target_security)):
                def log_message(self, *args): pass
            server = ThreadingHTTPServer(('127.0.0.1', 0), QuietFeed)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                receiver = ReceiverStore(folder/'receiver.sqlite')
                sync_once(receiver, 'http://127.0.0.1:'+str(server.server_port), airport,
                          job['displays'][0], connection['token'])
            finally:
                server.shutdown(); server.server_close(); thread.join()
        elif step == 'verify_displays':
            receiver = ReceiverStore(folder/'receiver.sqlite')
            if self.signature(Store(target), airport) != self.signature(receiver, airport):
                raise ValueError('Receiver publication mismatch')
            # Every referenced image must have reached the actual test receiver.
            state = Store(target).feed(airport, job['displays'][0])
            control = state['control']
            refs = [control.get('logo'), control.get('image'), (control.get('board') or {}).get('logo'),
                    (control.get('signage') or {}).get('defaultImage')]
            refs += [f.get('airlineLogo') for f in state['flights']]
            refs += [item.get('logo') for item in state.get('airlineNames', {}).values()]
            for digest in filter(None, refs):
                if receiver.asset(airport, digest) != Store(target).asset(airport, digest):
                    raise ValueError('Receiver image mismatch')
            return {'verified': True, 'acknowledgedDisplays': job['displays']}
        return {'verified': True}
