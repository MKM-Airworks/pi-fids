"""Authenticated loopback-only Windows clock correction helper for Pi-FIDS."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import threading


def utc_stamp(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('Invalid UTC timestamp')
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0 or not 2000 <= stamp.year <= 2100:
        raise ValueError('Use a UTC timestamp between 2000 and 2100')
    return stamp.astimezone(timezone.utc)


class WindowsClock:
    def __init__(self):
        self.lock = threading.Lock()
        self.advapi = ctypes.WinDLL('advapi32', use_last_error=True)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)

        class LUID(ctypes.Structure):
            _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]

        class TOKEN_PRIVILEGES(ctypes.Structure):
            _fields_ = [('PrivilegeCount', wintypes.DWORD), ('Luid', LUID), ('Attributes', wintypes.DWORD)]

        self.kernel.GetCurrentProcess.restype = wintypes.HANDLE
        self.advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        self.advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(LUID)]
        self.advapi.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES), wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        token = wintypes.HANDLE()
        if not self.advapi.OpenProcessToken(self.kernel.GetCurrentProcess(), 0x20 | 0x8, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            privileges = TOKEN_PRIVILEGES()
            privileges.PrivilegeCount = 1
            if not self.advapi.LookupPrivilegeValueW(None, 'SeSystemtimePrivilege', ctypes.byref(privileges.Luid)):
                raise ctypes.WinError(ctypes.get_last_error())
            privileges.Attributes = 2
            ctypes.set_last_error(0)
            if not self.advapi.AdjustTokenPrivileges(token, False, ctypes.byref(privileges), 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
            if ctypes.get_last_error():
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.kernel.CloseHandle(token)

    def status(self):
        import winreg
        class SERVICE_STATUS(ctypes.Structure):
            _fields_ = [(name, wintypes.DWORD) for name in ('type', 'state', 'controls', 'exit', 'specificExit', 'checkpoint', 'waitHint')]
        self.advapi.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        self.advapi.OpenSCManagerW.restype = wintypes.HANDLE
        self.advapi.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
        self.advapi.OpenServiceW.restype = wintypes.HANDLE
        self.advapi.QueryServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(SERVICE_STATUS)]
        self.advapi.CloseServiceHandle.argtypes = [wintypes.HANDLE]
        manager = self.advapi.OpenSCManagerW(None, None, 1)
        if not manager:
            raise ctypes.WinError(ctypes.get_last_error())
        service = None
        try:
            service = self.advapi.OpenServiceW(manager, 'W32Time', 4)
            state = SERVICE_STATUS()
            if not service or not self.advapi.QueryServiceStatus(service, ctypes.byref(state)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            if service:
                self.advapi.CloseServiceHandle(service)
            self.advapi.CloseServiceHandle(manager)
        key = r'SYSTEM\CurrentControlSet\Services\W32Time'
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key + r'\Parameters') as k:
            kind = winreg.QueryValueEx(k, 'Type')[0]
            peer = winreg.QueryValueEx(k, 'NtpServer')[0]
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key + r'\TimeProviders\NtpServer') as k:
            enabled = bool(winreg.QueryValueEx(k, 'Enabled')[0])
        return dict(serviceStatus={1:'Stopped',2:'StartPending',3:'StopPending',4:'Running'}.get(state.state,'Other'),
                    configuredTimeType=kind, configuredPeer=peer, ntpServerEnabled=enabled,
                    canSetSystemTime=True, helperVersion='20261129.1', utcNow=datetime.now(timezone.utc).isoformat())

    def set_utc(self, stamp):
        class SYSTEMTIME(ctypes.Structure):
            _fields_ = [(name, wintypes.WORD) for name in ('year','month','dayOfWeek','day','hour','minute','second','milliseconds')]
        self.kernel.SetSystemTime.argtypes = [ctypes.POINTER(SYSTEMTIME)]
        value = SYSTEMTIME(stamp.year,stamp.month,0,stamp.day,stamp.hour,stamp.minute,stamp.second,stamp.microsecond//1000)
        with self.lock:
            if not self.kernel.SetSystemTime(ctypes.byref(value)):
                raise ctypes.WinError(ctypes.get_last_error())
        logging.info('OS clock correction completed: %s', stamp.isoformat())
        return {'ok':True, 'utcNow':datetime.now(timezone.utc).isoformat()}


def make_handler(clock, token):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'PiFidsClock/1'
        def log_message(self, *args):
            pass

        def send_json(self, code, value):
            body = json.dumps(value).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            auth = self.headers.get('Authorization', '')
            if self.client_address[0] != '127.0.0.1' or not auth.isascii() or not hmac.compare_digest(auth, 'Bearer '+token):
                self.send_json(401, {'error':'Unauthorized'})
                return False
            if self.headers.get('Origin') or self.headers.get('Transfer-Encoding'):
                self.send_json(403, {'error':'Unsupported request'})
                return False
            return True

        def do_GET(self):
            if not self.authorized():return
            if self.path != '/status':return self.send_json(404, {'error':'Not found'})
            try:self.send_json(200, clock.status())
            except Exception:
                logging.exception('Clock status failed')
                self.send_json(503, {'error':'Clock status unavailable'})

        def do_POST(self):
            if not self.authorized():return
            if self.path != '/set':return self.send_json(404, {'error':'Not found'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 2048 or self.headers.get('Content-Type') != 'application/json':
                    raise ValueError('Invalid body')
                self.connection.settimeout(5)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or set(data) != {'utcNow'}:raise ValueError('Invalid fields')
                stamp = utc_stamp(data['utcNow'])
            except (ValueError, TypeError, OSError):
                return self.send_json(400, {'error':'Invalid UTC timestamp request'})
            try:self.send_json(200, clock.set_utc(stamp))
            except Exception:
                logging.exception('OS clock correction failed')
                self.send_json(503, {'error':'OS clock correction failed'})
    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    token = config['token']
    if not isinstance(token,str) or len(token)<48 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError('Invalid helper token')
    if config.get('baseUrl') != 'http://127.0.0.1:8801':raise ValueError('Unexpected endpoint')
    logging.basicConfig(filename=str(args.config.parent/'clock-helper.log'),level=logging.INFO)
    server = ThreadingHTTPServer(('127.0.0.1',8801),make_handler(WindowsClock(), token))
    server.daemon_threads = True
    logging.info('Clock helper started on IPv4 loopback')
    server.serve_forever()


if __name__ == '__main__':main()
