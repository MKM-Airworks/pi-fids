"""Periodic pull of verified snapshots; never promotes a manager automatically."""
import json
import threading
import time
from pathlib import Path

class HandoverSchedule:
    def __init__(self,inbox,cutover):
        self.inbox,self.cutover=inbox,cutover
        self.stop=threading.Event()

    def config(self):
        try:
            value=json.loads((self.inbox.directory/'handover-schedule.json').read_text())
            interval=value['intervalSeconds']
            if type(interval) is not int or not 60<=interval<=86400:raise ValueError('Invalid interval')
            return {'enabled':value.get('enabled') is True,'intervalSeconds':interval}
        except (OSError,ValueError,KeyError):return {'enabled':False,'intervalSeconds':3600}

    def tick(self):
        if not self.config()['enabled']:return
        if not self.cutover.lock.acquire(blocking=False):return
        try:
            if self.cutover.state()['phase'] not in ('idle','returned','failed'):return
            try:self.inbox.fetch()
            except Exception:pass  # The inbox persists a sanitized failure state.
        finally:self.cutover.lock.release()

    def start(self):
        if not self.config()['enabled']:return
        try:
            if json.loads((self.inbox.directory/'handover-schedule.json').read_text()).get('executor')=='windows-task':return
        except (OSError,ValueError):pass
        def run():
            while not self.stop.is_set():
                self.tick()
                if self.stop.wait(self.config()['intervalSeconds']):break
        threading.Thread(target=run,name='Verified standby snapshot pull',daemon=True).start()
