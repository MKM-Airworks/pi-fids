"""Dedicated, authenticated Windows broker for expiring maintenance Wi-Fi sessions."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import threading
import time


class SupportError(ValueError):
    pass


class WindowsNetwork:
    def __init__(self, config):
        self.interface = config['interface']
        self.cli = str(Path(os.environ['ProgramFiles'])/'Tailscale/tailscale.exe')
        self.netsh = str(Path(os.environ['SystemRoot'])/'System32/netsh.exe')
        self.powershell = str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe')

    def run(self, args, timeout=20):
        result = subprocess.run(args, capture_output=True, encoding='utf-8-sig', errors='replace',
                                timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise SupportError('NETWORK_OPERATION_FAILED')
        return result.stdout

    def service(self, start):
        verb = 'Start-Service' if start else 'Stop-Service'
        self.run([self.powershell, '-NoProfile', '-NonInteractive', '-Command',
                  "$ErrorActionPreference='Stop';"+verb+" -Name Tailscale -ErrorAction Stop"], 30)

    def service_running(self):
        sc = str(Path(os.environ['SystemRoot'])/'System32/sc.exe')
        return any('STATE' in line and ': 4 ' in line for line in self.run([sc, 'query', 'Tailscale']).splitlines())

    def connected_profile(self):
        # NLM connection names avoid WLAN location permission on Windows 11.
        # Profiles configured for support must retain their default network name.
        script = ("[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new();"
                  "$ProgressPreference='SilentlyContinue';"
                  "$p=Get-NetConnectionProfile -ErrorAction Stop | "
                  "Where-Object InterfaceAlias -eq '"+self.interface.replace("'", "''")+"';"
                  "@($p | Select-Object -ExpandProperty Name) | ConvertTo-Json -Compress")
        raw = self.run([self.powershell, '-NoProfile', '-NonInteractive', '-Command', script])
        names = json.loads(raw) if raw.strip() else []
        if isinstance(names, str):
            names = [names]
        if len(names) > 1:
            raise SupportError('AMBIGUOUS_WIFI_NETWORK')
        return names[0] if names else None

    def connect(self, profile):
        self.run([self.netsh, 'wlan', 'connect', 'name='+profile, 'interface='+self.interface])
        until = time.monotonic()+30
        while time.monotonic() < until:
            if self.connected_profile() == profile:
                return
            time.sleep(1)
        raise SupportError('WIFI_NOT_CONNECTED')

    def disconnect(self, profile):
        # Only disconnect the dedicated interface when it still has our profile.
        if self.connected_profile() == profile:
            self.run([self.netsh, 'wlan', 'disconnect', 'interface='+self.interface])
            if self.connected_profile() == profile:
                raise SupportError('WIFI_DISCONNECT_FAILED')

    def resume(self):
        self.service(True)
        self.run([self.cli, 'up', '--accept-dns=false', '--accept-routes=false', '--unattended=true', '--timeout=60s'], 65)
        # The CLI can finish before the control connection reports Self.Online.
        until = time.monotonic()+15
        while time.monotonic() < until:
            if self.tailnet_online():
                return
            time.sleep(1)
        raise SupportError('TAILNET_NOT_READY')

    def tailnet_online(self):
        try:
            raw = json.loads(self.run([self.cli, 'status', '--json'], 8))
            return raw.get('BackendState') == 'Running' and raw.get('Self', {}).get('Online') is True
        except (ValueError, OSError, subprocess.SubprocessError):
            return False

    def stop(self):
        self.service(False)


class SupportBroker:
    def __init__(self, config, state_path, network, clock=time.time, monotonic=time.monotonic):
        self.config, self.path, self.network = config, Path(state_path), network
        self.clock, self.monotonic = clock, monotonic
        self.lock = threading.RLock()
        self.deadline = None
        self.last_error = None
        self.session = json.loads(self.path.read_text()) if self.path.exists() else None
        profiles = config.get('profiles')
        if (not isinstance(config.get('interface'), str) or not config['interface']
                or not isinstance(profiles, list) or not 1 <= len(profiles) <= 5
                or any(not isinstance(p, str) or not 1 <= len(p) <= 128 or any(ord(c)<32 for c in p) for p in profiles)):
            raise ValueError('Invalid support configuration')

    def persist(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        with temporary.open('w', encoding='utf-8') as output:
            json.dump(self.session, output)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(self.path)

    def startup(self):
        # A reboot/restart never resumes consent from a previous session.
        return self.end()

    def end(self):
        with self.lock:
            failures = []
            try:
                self.network.stop()
            except (ValueError, OSError, subprocess.SubprocessError):
                failures.append('tailscale')
            if self.session:
                try:
                    self.network.disconnect(self.session['profile'])
                except (ValueError, OSError, subprocess.SubprocessError):
                    failures.append('wifi')
            if failures:
                self.last_error = 'CLEANUP_PENDING'
                raise SupportError(self.last_error)
            self.session, self.deadline, self.last_error = None, None, None
            self.persist()

    def tick(self):
        with self.lock:
            if self.last_error == 'CLEANUP_PENDING':
                return self.end()
            if self.session and (self.clock() >= self.session['expiresAt']
                    or (self.deadline is not None and self.monotonic() >= self.deadline)):
                self.end()
            elif self.session is None and self.network.service_running():
                # The Windows tray app cannot reopen access outside a consent window.
                self.end()

    def status(self):
        self.tick()
        with self.lock:
            remaining = max(0, int(min(self.session['expiresAt']-self.clock(),
                self.deadline-self.monotonic() if self.deadline is not None else 0))) if self.session else 0
            online = self.network.tailnet_online()
            return {'timed': True, 'available': True, 'active': bool(self.session),
                    'unmanaged': online and not bool(self.session),
                    'state': 'connected' if online else 'disconnected',
                    'maxMinutes': 480,
                    'extendableMinutes': 480-self.session.get('minutes',480) if self.session else 0,
                    'remainingSeconds': remaining, 'expiresAt': self.session['expiresAt'] if self.session else None,
                    'profiles': self.config['profiles'], 'error': self.last_error, 'canReconnect': False}

    def extend(self, minutes, expected):
        if type(minutes) is not int or minutes not in (15, 30, 60, 120, 240, 480):
            raise SupportError('INVALID_REQUEST')
        with self.lock:
            self.tick()
            old = self.session
            if (not old or self.deadline is None or type(expected) not in (int, float)
                    or old['expiresAt'] != expected or old.get('minutes',480) + minutes > 480
                    or self.clock() >= expected or self.monotonic() >= self.deadline):
                raise SupportError('STALE_OR_LIMIT')
            deadline = self.deadline
            self.session = dict(old, expiresAt=expected+minutes*60, minutes=old['minutes']+minutes)
            self.deadline += minutes*60
            try:
                self.persist()
            except Exception:
                self.session, self.deadline = old, deadline
                raise
            return self.status()

    def start(self, profile, minutes):
        if not isinstance(profile, str) or profile not in self.config['profiles'] or type(minutes) is not int or not (5 <= minutes <= 60 or minutes in (120, 240, 480)):
            raise SupportError('INVALID_REQUEST')
        with self.lock:
            self.tick()
            if self.session:
                raise SupportError('SESSION_ALREADY_ACTIVE')
            connected = self.network.connected_profile()
            if connected and connected != profile:
                raise SupportError('OTHER_WIFI_CONNECTED')
            self.session = {'profile': profile, 'minutes': minutes, 'expiresAt': self.clock()+minutes*60}
            self.deadline = self.monotonic()+minutes*60
            self.persist()  # Persist ownership BEFORE opening either connection.
            stage = 'WIFI'
            try:
                self.network.connect(profile)
                stage = 'TAILSCALE'
                self.network.resume()
            except (ValueError, OSError, subprocess.SubprocessError):
                self.end()
                raise SupportError(stage+'_START_FAILED') from None
            return self.status()


def make_handler(broker, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, data):
            body = json.dumps(data).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            value = self.headers.get('Authorization', '')
            if self.client_address[0] != '127.0.0.1' or not value.isascii() or not hmac.compare_digest(value, 'Bearer '+token):
                self.reply(401, {'error': 'Unauthorized'})
                return False
            if self.headers.get('Origin') or self.headers.get('Transfer-Encoding'):
                self.reply(403, {'error': 'Unsupported request'})
                return False
            return True

        def do_GET(self):
            if not self.authorized():
                return
            if self.path != '/status':
                return self.reply(404, {'error': 'Not found'})
            try:
                self.reply(200, broker.status())
            except (ValueError, OSError, subprocess.SubprocessError):
                self.reply(503, {'error': 'CLEANUP_PENDING'})

        def do_POST(self):
            if not self.authorized():
                return
            if self.path not in ('/start', '/extend', '/end'):
                return self.reply(404, {'error': 'Not found'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 2048 or self.headers.get('Content-Type') != 'application/json':
                    raise SupportError('INVALID_REQUEST')
                self.connection.settimeout(5)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise SupportError('INVALID_REQUEST')
                if self.path == '/extend':
                    if set(data) != {'minutes','expected'}:
                        raise SupportError('INVALID_REQUEST')
                    result = broker.extend(data['minutes'],data['expected'])
                elif self.path == '/start':
                    if set(data) != {'profile', 'minutes'}:
                        raise SupportError('INVALID_REQUEST')
                    result = broker.start(data['profile'], data['minutes'])
                else:
                    if data:
                        raise SupportError('INVALID_REQUEST')
                    # Windows can report a transient service/network transition.
                    # Wait for durable cleanup rather than reporting failure early.
                    for attempt in range(3):
                        try:
                            broker.end()
                            break
                        except SupportError as error:
                            if str(error) != 'CLEANUP_PENDING' or attempt == 2:
                                raise
                            time.sleep(1)
                    result = broker.status()
                self.reply(200, result)
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                self.reply(400, {'error': str(error) if isinstance(error, SupportError) else 'OPERATION_FAILED'})
    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    token = config['token']
    if not isinstance(token, str) or len(token) < 48 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError('Invalid helper token')
    broker = SupportBroker(config, args.config.with_name('session.json'), WindowsNetwork(config))
    try:
        broker.startup()
    except (ValueError, OSError, subprocess.SubprocessError):
        pass  # Durable ownership is retained and cleanup is retried by the watchdog.
    def watchdog():
        while True:
            try:
                broker.tick()
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            time.sleep(1)
    threading.Thread(target=watchdog, daemon=True).start()
    server = ThreadingHTTPServer(('127.0.0.1', 8803), make_handler(broker, token))
    server.daemon_threads = True
    try:
        server.serve_forever()
    finally:
        broker.end()


if __name__ == '__main__':
    main()
