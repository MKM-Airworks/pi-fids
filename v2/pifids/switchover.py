"""Durable manual switchover workflow; transport adapters are provisioned separately.

No discovery, SSH credentials, operating-system commands or automatic failover are
implemented here. Completion requires explicit acknowledgement from every display.
"""
import copy
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .security import write_private

STEPS = ('validate_target', 'snapshot', 'restore_target', 'verify_target',
         'switch_displays', 'verify_displays')


class Switchover:
    def __init__(self, path, actions):
        self.path = Path(path)
        self.actions = actions
        self.lock = threading.Lock()

    def status(self):
        import json
        if not self.path.exists():
            return {'state': 'idle'}
        return json.loads(self.path.read_text(encoding='utf-8'))

    def _save(self, job):
        job['updatedAt'] = datetime.now(timezone.utc).isoformat()
        write_private(self.path, job)

    def start(self, source, target, airport, displays):
        from .sites import airport_code
        airport_code(airport)
        if not source or not target or source == target:
            raise ValueError('Distinct configured managers are required')
        if not isinstance(displays, list) or not displays or any(not isinstance(x,str) or not x for x in displays) or len(set(displays)) != len(displays):
            raise ValueError('Unique registered displays are required')
        with self.lock:
            if self.status()['state'] not in ('idle', 'complete'):
                raise ValueError('Resume the existing switchover first')
            job = {'id': str(uuid4()), 'source': source, 'target': target,
                   'airport': airport, 'displays': list(displays),
                   'state': 'ready', 'completed': [], 'results': {}}
            self._save(job)
        return self.status()

    def advance(self):
        """Run one idempotent adapter step, preserving failures for explicit retry.

        Adapters must use job.id as an idempotency key and reconcile external
        state after a process interruption. Results must contain no credentials.
        This component never stops the source manager.
        """
        if not self.lock.acquire(blocking=False):
            raise ValueError('Switchover is already running')
        try:
            job = self.status()
            if job['state'] in ('idle', 'complete'):
                raise ValueError('No pending switchover')
            step = STEPS[len(job['completed'])]
            job.update(state='running', step=step)
            job.pop('error', None)
            self._save(job)
            try:
                action = self.actions.get(step)
                if action is None:
                    raise ValueError('Switchover adapter is not configured')
                result = action(copy.deepcopy(job))
                if not isinstance(result, dict) or result.get('verified') is not True:
                    raise ValueError('Step did not provide verified evidence')
                if step == 'verify_displays':
                    acknowledgements = result.get('acknowledgedDisplays')
                    if not isinstance(acknowledgements,list) or set(acknowledgements) != set(job['displays']):
                        raise ValueError('Not all displays acknowledged the target')
                # Persist only a small allowlist, never arbitrary adapter output.
                job['results'][step] = {'verified': True}
                if step == 'verify_displays':
                    job['results'][step]['acknowledgedDisplays'] = list(acknowledgements)
                job['completed'].append(step)
                job['state'] = 'complete' if len(job['completed']) == len(STEPS) else 'ready'
            except Exception:
                job['state'] = 'failed'
                # Adapter exceptions may include credentials or upstream bodies.
                job['error'] = 'Step failed; inspect the configured adapter before retrying'
            self._save(job)
            return self.status()
        finally:
            self.lock.release()
