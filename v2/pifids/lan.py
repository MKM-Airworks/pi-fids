"""Separate read-only LAN feed; the management UI stays on localhost."""
import html as html_tools
import json
import logging
import threading
import time
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .__main__ import ROOT, handler
from .downloads import display_packages, serve_display_download
from .seasonal_editor import SeasonalEditor
from .seasonal_csv import template as seasonal_csv_template
from .store import DraftConflict
from . import remote_support
from .security import validate_source
from .manager_identity import banner as manager_identity_banner, identity as manager_identity


def manager_handler(store, security, upstream=None, os_clock=None, terminal_security=None, terminal_source=""):
    terminal_security = terminal_security or security
    if terminal_security.config()["airport"] != security.config()["airport"]:
        raise ValueError("Manager and terminal credentials airport must match")
    from .backup import Backups, MAX_BYTES, inspect_archive, private
    import sqlite3
    import zipfile
    import uuid
    import re
    support=remote_support.TimedSupport(store.path)
    backups=Backups(store,security,upstream)
    editor=SeasonalEditor(store,security.config()['airport'],upstream)
    from .switchover_console import ConsoleSwitchover
    switchover=ConsoleSwitchover(store,security)
    from .handover import HandoverInbox
    handover=HandoverInbox(store.path,security.config()['airport'])
    from .live_cutover import LiveCutover
    from .paired_cutover import PairedCutover
    pair_path=Path(store.path).parent/'cutover-control.json'
    paired=pair_path.is_file() and json.loads(pair_path.read_text(encoding='utf-8-sig')).get('mode')=='paired-inplace'
    live_cutover=PairedCutover(store) if paired else LiveCutover(store)
    from .cutover_peer import PeerClient, start_listener
    cutover_peer=PeerClient(Path(store.path).parent)
    peer_listener=start_listener(Path(store.path).parent,live_cutover)
    from .handover_schedule import HandoverSchedule
    HandoverSchedule(handover,live_cutover).start()
    from .ror_switch import attach,API,LINK
    panel=attach(store,security)
    class ManagerHandler(handler(store, upstream, os_clock)):
        def do_GET(self):
            path = urlparse(self.path).path
            if path == '/login':
                return self.send(200, (ROOT/'templates/login.html').read_bytes(), 'text/html; charset=utf-8')
            if path == '/api/session':
                return self.send(200, {'authenticated':security.session(self.headers), 'airport':security.config()['airport'], 'secured':True,'user':security.identity(self.headers),'setupRequired':security.setup_required()})
            if path in ('/static/seasonal.js','/static/seasonal.css'):
                name = path.rsplit('/',1)[-1]
                return self.send(200,(ROOT/'static'/name).read_bytes(),
                                 'text/css' if name.endswith('.css') else 'text/javascript')
            if path.startswith('/static/'):
                return super().do_GET()
            if path.startswith('/api/field-manual/'):
                if self.server.server_address != ('127.0.0.1', 8800) or self.client_address[0] != '127.0.0.1' or self.headers.get('Host') != '127.0.0.1:8800':
                    return self.send(403, {'error':'Open on the management PC'})
                key = path.removeprefix('/api/field-manual/')
                manuals = {'quick-ja': 'Pi-FIDS-Operator-Quick-Guide-ja-v1.5-A4-Landscape-Duplex.pdf', 'quick-en': 'Pi-FIDS-Operator-Quick-Guide-en-v1.5-A4-Landscape-Duplex.pdf', 'user-ja': 'User-ja.pdf', 'user-en': 'User-en.pdf', 'install-ja': 'Install-ja.pdf', 'install-en': 'Install-en.pdf', 'recovery-ja': 'Recovery-ja.pdf', 'recovery-en': 'Recovery-en.pdf'}
                if key not in manuals:
                    return self.send(404, {'error':'Unknown manual'})
                pdf = Path(store.path).parent.parent / 'field-manuals-20261221' / manuals[key]
                if not pdf.is_file():
                    return self.send(404, {'error':'Manual unavailable'})
                body = pdf.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', 'application/pdf')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('X-Frame-Options', 'DENY')
                self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Disposition', 'inline; filename="'+manuals[key]+'"')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if not security.session(self.headers):
                if path.startswith('/api/') or path == '/asset':
                    return self.send(401, {'error':'Please sign in on the management PC.'})
                self.send_response(303)
                self.send_header('Location', '/login')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                return
            identity=security.identity(self.headers)
            if panel and path==API:
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                return self.send(200,panel.console_status(self.server.server_address==('127.0.0.1',8800) and self.client_address[0]=='127.0.0.1' and self.headers.get('Host')=='127.0.0.1:8800'))
            if path == '/':
                html=(ROOT/'templates/manager.html').read_text(encoding='utf-8')
                html=html.replace('<!-- manager-identity -->',manager_identity_banner(store.path,terminal_source),1)
                if panel:
                    from .ror_devices import ARTWORK
                    attrs = ''.join(f' data-ror-{kind}="{digest}"' for kind, digest in ARTWORK.items())
                    html = html.replace('<body data-view="manager"', '<body data-view="manager"'+attrs, 1)
                style='<link rel="stylesheet" href="/static/manager.css">'
                html=html.replace(style,style+'<link rel="stylesheet" href="/static/seasonal.css">',1)
                html=html.replace('<h2>便の管理</h2>','<h2>当日便の管理</h2>',1)
                if terminal_source:
                    url = html_tools.escape(validate_source(terminal_source) + '/downloads', quote=True)
                    anchor = '<div id="settingsTerminalList"'
                    link = f'<p><a class="outline-link" href="{url}" target="_blank" rel="noopener">表示端末アプリの配布ページを開く</a></p>'
                    html=html.replace(anchor,link+anchor,1)
                if identity['role'] == 'admin':
                    if panel:
                        html=html.replace('/static/remote-support.js"', '/static/remote-support.js?ror=8h"')
                        html=html.replace('src="/static/switchover.js"', 'src="/static/switchover.js?ror=1223r1" data-ror="true"')
                    anchor = '<div id="seasonalCsvPreview">'
                    html = html.replace(anchor, '<p><a href="/downloads/seasonal-schedule-template.csv">CSVテンプレートをダウンロード / Download CSV template</a></p>' + anchor, 1)
                    html = html.replace('</body>', '<script src="/static/seasonal.js" data-role="admin"></script></body>', 1)
                else:
                    before, card = html.split('<!-- seasonal-csv-start -->', 1)
                    _, after = card.split('<!-- seasonal-csv-end -->', 1)
                    html = (before + after).replace('<script src="/static/seasonal-csv.js"></script>', '', 1)
                return self.send(200,html.encode(),'text/html; charset=utf-8')
            if path == '/downloads/seasonal-schedule-template.csv':
                if identity['role'] != 'admin':
                    return self.send(403, {'error':'Administrator access required'})
                body=seasonal_csv_template()
                self.send_response(200)
                self.send_header('Content-Type','text/csv; charset=utf-8')
                self.send_header('Content-Disposition','attachment; filename="Pi-FIDS-Seasonal-Schedule.csv"')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                self.wfile.write(body)
                return
            if path == '/api/seasonal':
                if identity['role'] != 'admin':
                    return self.send(403,{'error':'Administrator access required'})
                try:
                    return self.send(200,editor.listing())
                except ValueError as error:
                    return self.send(400,{'error':str(error)})
            if path in ('/api/terminal-connections','/api/assets/catalog','/api/users','/api/audit','/api/audit-settings','/api/clock','/api/backups','/api/backups/download','/backup-guide') and identity['role']!='admin':
                return self.send(403,{'error':'Administrator access required'})
            if path=='/api/cutover-peer':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                if not cutover_peer.configured():return self.send(200,{'configured':False})
                try:return self.send(200,cutover_peer.request())
                except Exception:return self.send(200,{'configured':True,'ready':False,'unreachable':True})
            if path=='/api/live-cutover':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                return self.send(200,live_cutover.status())
            if path=='/api/pair-worker-check':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                from .worker_bridge import bridge
                try:return self.send(200,bridge(Path(store.path).parent).call('snapshot-diagnose'))
                except Exception:return self.send(503,{'error':'Source worker unavailable'})
            if path=='/api/handover':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                try:return self.send(200,handover.status())
                except (ValueError,OSError,KeyError):return self.send(400,{'error':'Transfer receipt is invalid'})
            if path=='/api/switchover':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                return self.send(200,switchover.status())
            if path=='/api/remote-support':
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                return self.send(200,support.status())
            if path in ('/api/backups','/api/backups/download'):
                try:
                    if path=='/api/backups':return self.send(200,backups.status())
                    identifier=parse_qs(urlparse(self.path).query).get('id',[''])[0]
                    return self.send(200,backups.path(identifier).read_bytes(),'application/zip')
                except (ValueError,OSError):
                    if path=='/api/backups':
                        logging.exception('Backup listing failed')
                        return self.send(500,{'error':'Unable to load backup list. Saved backups have not been deleted.'})
                    return self.send(400,{'error':'Backup not found'})
            if path=='/api/terminal-connections':
                return self.send(200, {'source':terminal_source,'issued':list(terminal_security.config()['terminals'])})
            if path=='/api/users':
                return self.send(200,security.listing())
            if path=='/api/audit':
                try:
                    query=parse_qs(urlparse(self.path).query)
                    airport=query.get('airport',[security.config()['airport']])[0]
                    if airport != security.config()['airport']:return self.send(403,{'error':'Airport access denied'})
                    cursor=query.get('beforeId',[None])[0]
                    return self.send(200,store.audit_records(airport,int(cursor) if cursor else None))
                except ValueError as error:return self.send(400,{'error':str(error)})
            scoped_paths = ('/api/assets/catalog','/api/audit-settings','/api/airport-names', '/api/clock', '/api/registry', '/api/state', '/api/assets', '/api/feed', '/api/display', '/api/upstream', '/asset', '/display')
            airport = parse_qs(urlparse(self.path).query).get('airport', ['SHI'])[0] if path in scoped_paths else security.config()['airport']
            if airport != security.config()['airport']:
                return self.send(403, {'error':'Airport access denied'})
            return super().do_GET()

        def do_POST(self):
            if panel and self.path==LINK:return panel.receive(self)
            if not panel or self.path in (API,'/api/login','/api/logout','/api/remote-support/start',
                    '/api/remote-support/end','/api/remote-support/extend','/api/remote-support/reconnect','/api/backups/create'):
                return self.authorized_post()
            with panel.writes:
                if panel.hold() or self.path.startswith(('/api/live-cutover/','/api/cutover-peer/')):
                    return self.send(409,{'error':'Switch Over: editing paused'})
                return self.authorized_post()

        def authorized_post(self):
            if self.path=='/api/backups/upload':
                origin=self.headers.get('Origin')
                if origin and origin!='http://'+self.headers.get('Host',''):return self.send(403,{'error':'Invalid origin'})
                identity=security.identity(self.headers)
                if not identity:return self.send(401,{'error':'Please sign in'})
                if identity['role']!='admin':return self.send(403,{'error':'Administrator access required'})
                if self.headers.get('Content-Type')!='application/zip':return self.send(415,{'error':'ZIP required'})
                path=None
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=MAX_BYTES:raise ValueError('Backup is too large or empty')
                    identifier=uuid.uuid4().hex
                    path=backups.root/(identifier+'.upload')
                    private(path,b'')
                    remaining=size
                    with path.open('wb') as file:
                        while remaining:
                            block=self.rfile.read(min(1024*1024,remaining))
                            if not block:raise ValueError('Incomplete upload')
                            file.write(block);remaining-=len(block)
                    result=inspect_archive(path,security.config()['airport'])
                    with store.as_actor(identity):store.record_audit(security.config()['airport'],'backup.inspect',identifier,None,{'createdAt':result['createdAt']})
                    return self.send(200,{'id':identifier,**result})
                except (ValueError,OSError,sqlite3.Error,zipfile.BadZipFile,KeyError,TypeError,AttributeError):
                    if path:path.unlink(missing_ok=True)
                    return self.send(400,{'error':'Backup validation failed. Check the file, airport and software version.'})
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.send(415, {'error':'JSON required'})
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host', ''):
                return self.send(403, {'error':'Invalid origin'})
            if self.path in ('/api/login','/api/setup-admin'):
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    if not 0 < size <= 4096:
                        raise ValueError('Invalid request size')
                    data = json.loads(self.rfile.read(size))
                    if self.path=='/api/setup-admin':
                        if self.client_address[0]!='127.0.0.1':return self.send(403,{'error':'Local setup only'})
                        security.bootstrap(data.get('username'),data.get('password'))
                        with store.as_actor({'username':data['username'],'role':'admin'}):
                            store.record_audit(security.config()['airport'],'user.bootstrap',data['username'],None,{'role':'admin','active':True})
                    token = security.login(data.get('username'), data.get('password'), self.client_address[0])
                except (ValueError, AttributeError):
                    return self.send(400, {'error':'Invalid login request'})
                if not token:
                    return self.send(401, {'error':'Sign-in failed. Check credentials or try again in one minute.'})
                self.send_response(200)
                self.send_header('Set-Cookie', 'pifids_session='+token+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
                self.send_header('Content-Length','2')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                self.wfile.write(b'{}')
                return
            if not security.session(self.headers):
                return self.send(401, {'error':'Please sign in on the management PC.'})
            if self.path == '/api/logout':
                security.logout(self.headers)
                self.send_response(200)
                self.send_header('Set-Cookie','pifids_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
                self.send_header('Content-Length','2')
                self.send_header('Cache-Control','no-store')
                self.end_headers()
                self.wfile.write(b'{}')
                return
            identity=security.identity(self.headers)
            operator_paths={'/api/flights','/api/flights/update','/api/flights/delete','/api/publish','/api/upstream/check','/api/upstream/import','/api/signage'}
            if identity['role']!='admin' and self.path not in operator_paths:
                return self.send(403,{'error':'Administrator access required'})
            # Inspect airport before the existing write handler consumes the body.
            import io
            original = self.rfile
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= (3*1024*1024 if self.path == '/api/assets' else 262144 if self.path.startswith('/api/schedules/csv/') else 16384):
                    raise ValueError('Invalid request size')
                body = original.read(size)
                if json.loads(body).get('airport') != security.config()['airport']:
                    return self.send(403, {'error':'Airport access denied'})
                data=json.loads(body)
                if panel and self.path==API:
                    if identity['role']!='admin' or self.headers.get('X-ROR-Console')!='1':
                        return self.send(403,{'error':'Admin console only'})
                    if self.headers.get('Origin')!='http://'+self.headers.get('Host',''):
                        return self.send(403,{'error':'Console origin required'})
                    try:
                        if data.get('action')=='fence':
                            if not (self.server.server_address==('127.0.0.1',8800) and self.client_address[0]=='127.0.0.1' and self.headers.get('Host')=='127.0.0.1:8800'):
                                return self.send(403,{'error':'Local only'})
                            result=panel.fence_local(data.get('rev'),data.get('code',''),data.get('isolated'),identity['username'])
                        else:
                            result=panel.submit(data.get('action'),data.get('rev'),identity['username'],
                                data.get('sha',''),data.get('isolated',False),data.get('loss',False))
                    except Exception:return self.send(409,{'error':'Refresh status before retrying'})
                    with store.as_actor(identity):
                        store.record_audit('ROR','ror.switch',data['action'],None,{'accepted':True})
                    return self.send(202,result)
                if self.path in ('/api/remote-support/start','/api/remote-support/end','/api/remote-support/extend'):
                    if self.path.endswith('/extend'):
                        if not origin or set(data)!={'airport','minutes','expected'}:
                            raise ValueError('Invalid support extension')
                        result=support.extend(data['minutes'],data['expected'])
                        safe={'minutes':data['minutes'],'expiresAt':result['expiresAt']}
                    elif self.path.endswith('/start'):
                        if set(data)!={'airport','profile','minutes'}:raise ValueError('Invalid support request')
                        result=support.start(data['profile'],data['minutes'])
                        safe={'minutes':data['minutes']}
                    else:
                        if set(data)!={'airport'}:raise ValueError('Invalid support request')
                        result=support.end()
                        safe={}
                    with store.as_actor(identity):store.record_audit(security.config()['airport'],'remote-support.'+self.path.rsplit('/',1)[-1],'maintenance',None,safe)
                    return self.send(200,result)
                if self.path=='/api/remote-support/reconnect':
                    result=support.reconnect()
                    with store.as_actor(identity):store.record_audit(security.config()['airport'],'remote-support.reconnect','tailscale',None,{'action':'resume-enrolled-node'})
                    return self.send(200,result)
                with store.as_actor(identity):
                    if self.path in ('/api/directory/delete-preview', '/api/directory/delete'):
                        from .directory_delete import process
                        try:
                            result = process(store, editor, data, self.path == '/api/directory/delete')
                        except ValueError as error:
                            return self.send(400, {'error': str(error)})
                        return self.send(200, result)
                    if self.path=='/api/cutover-peer/promote':
                        try:result=cutover_peer.request('promote',identity)
                        except Exception:return self.send(503,{'error':'No handover acknowledgement. Check standby status before retrying.'})
                        store.record_audit(security.config()['airport'],'cutover.peer.request','MSUZUKI',None,{'accepted':True})
                        return self.send(202,result)
                    if self.path in ('/api/live-cutover/promote','/api/live-cutover/return','/api/live-cutover/emergency'):
                        try:
                            if self.path.endswith('/emergency'):result=live_cutover.emergency_promote(identity,data.get('backupSha'),data.get('isolated'),data.get('lossAcknowledged'))
                            else:result=live_cutover.promote(identity) if self.path.endswith('/promote') else live_cutover.return_to_source(identity)
                        except (ValueError,OSError,subprocess.SubprocessError):return self.send(400,{'error':'Cutover is not confirmed. Refresh status or return to 02.'})
                        return self.send(200,result)
                    if live_cutover.status()['targetActive'] and (Path(store.path).parent/'cutover-control.json').is_file():
                        return self.send(409,{'error':'Use the active manager console for editing; this console is for handover control.'})
                    if self.path in ('/api/handover/prepare','/api/handover/fetch'):
                        try:result=handover.fetch() if self.path.endswith('/fetch') else handover.prepare()
                        except (ValueError,OSError,KeyError,sqlite3.Error,zipfile.BadZipFile):return self.send(400,{'error':'Transferred backup validation failed; live configuration was not changed'})
                        store.record_audit(security.config()['airport'],'handover.fetch' if self.path.endswith('/fetch') else 'handover.prepare',result['sha256'],None,{'sourceHost':result['sourceHost'],'state':result['state'],'activated':False})
                        return self.send(200,result)
                    if self.path in ('/api/switchover/start','/api/switchover/advance'):
                        if self.path.endswith('/start'):
                            result=switchover.start()
                        else:
                            result=switchover.advance(data.get('id'))
                        job=result['job']
                        store.record_audit(security.config()['airport'],'switchover.rehearsal',job.get('id',''),None,{'state':job['state'],'step':job.get('step'),'completed':job.get('completed',[])})
                        return self.send(200,result)
                    if self.path in ('/api/seasonal/preview','/api/seasonal/save','/api/seasonal/delete','/api/seasonal/period-preview','/api/seasonal/period-delete'):
                        try:
                            if self.path in ('/api/seasonal/period-preview','/api/seasonal/period-delete'):
                                return self.send(200, editor.delete_period(data, apply=self.path.endswith('/period-delete')))
                            if self.path == '/api/seasonal/delete':
                                return self.send(200,editor.delete(data))
                            return self.send(200,editor.change(data,save=self.path.endswith('/save')))
                        except DraftConflict as error:
                            return self.send(409,{'error':str(error)})
                        except (ValueError, KeyError, TypeError) as error:
                            return self.send(400,{'error':str(error)})
                    if self.path in ('/api/backups/create','/api/backups/prepare'):
                        try:
                            if self.path.endswith('/create'):
                                result=backups.create()
                                store.record_audit(security.config()['airport'],'backup.create',result['id'],None,{'createdAt':result['createdAt']})
                            else:
                                identifier=data.get('id')
                                if not isinstance(identifier,str) or not re.fullmatch('[a-f0-9]{32}',identifier):raise ValueError('Invalid backup ID')
                                source=backups.root/(identifier+'.upload')
                                target=backups.root/('recovery-'+identifier)
                                result=inspect_archive(source,security.config()['airport'],target)
                                result['folder']=str(target)
                                store.record_audit(security.config()['airport'],'backup.prepare',identifier,None,{'createdAt':result['createdAt']})
                            return self.send(200,result)
                        except (ValueError,OSError,sqlite3.Error,zipfile.BadZipFile,KeyError,TypeError,AttributeError):return self.send(400,{'error':'Backup or recovery preparation failed. Live data was not replaced.'})
                    if self.path=='/api/terminal-connections/issue':
                        from .registry import listing
                        display_id=data.get('displayId')
                        if display_id not in {item['displayId'] for item in listing(store,data['airport'])['terminals']}:
                            raise ValueError('Save the terminal registration first')
                        connection,replaced=terminal_security.issue_connection(display_id,data.get('source'),data.get('replace',False))
                        store.record_audit(data['airport'],'terminal.connection.reissue' if replaced else 'terminal.connection.issue',display_id,None,{'source':connection['source']})
                        return self.send(200,connection)
                    if self.path=='/api/users':
                        before,after=security.change_user(data)
                        store.record_audit(security.config()['airport'],'user.'+data['action'],data['username'],before,after)
                        return self.send(200,{'ok':True})
                    self.rfile = io.BytesIO(body)
                    return super().do_POST()
            except (ValueError, AttributeError):
                return self.send(400, {'error':'Invalid request'})
            finally:
                self.rfile = original
    return ManagerHandler



class FeedActivity:
    """Successful terminal responses observed by this manager process."""
    def __init__(self):
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.seen = {}

    def received(self, airport, display_id):
        with self.lock:
            self.seen[airport, display_id] = time.monotonic()

    def status(self, airport, role):
        if role != 'primary':
            return {'observing': False, 'online': []}
        with self.lock:
            now = time.monotonic()
            online = [display for (site, display), last in self.seen.items()
                      if site == airport and now - last <= 60]
            return {'observing': now - self.started >= 60, 'online': online}


def feed_handler(store, security, download_directory=None):
    store.feed_activity = FeedActivity()
    if download_directory is None:
        bundled = ROOT.parents[1] / 'downloads'
        if bundled.is_dir():
            download_directory = bundled
    packages = display_packages(download_directory)
    class FeedHandler(handler(store)):
        def do_POST(self):
            self.send(405, {'error':'LAN feed is read-only'})

        def do_GET(self):
            url = urlparse(self.path)
            if serve_display_download(self, url.path, packages):
                return
            if url.path not in ('/api/feed', '/asset'):
                return self.send(404, {'error':'LAN feed has no management UI or draft API'})
            identity = security.terminal(self.headers)
            if identity is None:
                return self.send(401, {'error':'Invalid terminal credentials'})
            airport, display_id = identity
            query = parse_qs(url.query)
            if query.get('airport', [''])[0] != airport or query.get('displayId', [''])[0] != display_id:
                return self.send(403, {'error':'Terminal identity mismatch'})
            try:
                controller=getattr(store,'ror_switch',None)
                source=controller.feed_store() if controller else store
                feed = source.feed(airport, display_id)
                feed['managerIdentity'] = manager_identity(store.path)
                if url.path == '/api/feed':
                    self.send(200, feed)
                    store.feed_activity.received(airport, display_id)
                    return
                digest = query.get('id', [''])[0]
                references = {(feed['control'].get('signage') or {}).get('defaultImage',''), feed['control']['logo'], feed['control']['image'], (feed['control'].get('board') or {}).get('logo','')} | {flight.get('airlineLogo', '') for flight in feed['flights']} | {item.get('logo','') for item in feed.get('airlineNames',{}).values()}
                if not digest or digest not in references:
                    return self.send(403, {'error':'Image is not part of this published display'})
                mime, body = source.asset(airport, digest)
                self.send(200, body, mime)
            except ValueError as error:
                self.send(400, {'error':str(error)})
    return FeedHandler
