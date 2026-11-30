"""Disk-backed display receiver for the local V2 prototype protocol."""
import argparse
import base64
import hashlib
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

from .__main__ import handler
from .store import Store, validate, retention
from .security import validate_source
from . import signage_config, airline_names, board_config, clock_sync, airport_names, sites


class ReceiverStore(Store):
    def __init__(self, path):
        super().__init__(path)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS received_manager_identity (airport TEXT PRIMARY KEY, value TEXT NOT NULL)')

    def read(self, airport):
        result=super().read(airport)
        with self.connect() as db:
            row=db.execute('SELECT value FROM received_manager_identity WHERE airport=?',(airport,)).fetchone()
        if row:result['managerIdentity']=json.loads(row[0])
        return result

    def connection_status(self):
        last=getattr(self,'last_sync_monotonic',None)
        age=None if last is None else max(0,time.monotonic()-last)
        return {'online':last is not None and age<20 and not getattr(self,'sync_failed',False),'ageSeconds':age}

    def accept(self, airport, display_id, state, control, images):
        if state.get('airport') != airport or control.get('displayId') != display_id:
            raise ValueError('Receiver identity mismatch')
        zone=state.get('timezone',sites.DEFAULT_ZONES.get(airport))
        sites.timezone_name(zone)
        self.configure_site(airport,zone)
        self.validate_display_id(display_id)
        flights = state.get('flights')
        if not isinstance(flights, list) or len(flights) > 100:
            raise ValueError('Invalid flights')
        flights = [validate(flight,zone) for flight in flights]
        if any(flight['airport'] != airport for flight in flights):
            raise ValueError('Flight airport mismatch')
        for version in (state.get('version'), control.get('version')):
            if type(version) is not int or not 0 <= version <= 2147483647:
                raise ValueError('Invalid version')
        airlines=airline_names.validate(state.get('airlineNames',{}))
        directory=airport_names.validate(state.get('airportNames',{}))
        clock=state.get('clock')
        if clock is not None:clock_sync.validate(clock)
        identity=state.get('managerIdentity')
        if identity is not None:
            if not isinstance(identity,dict) or identity.get('role') not in ('primary','standby','unassigned') or not isinstance(identity.get('host'),str) or not 1<=len(identity['host'])<=255:
                raise ValueError('Invalid manager identity')
            identity={'role':identity['role'],'host':identity['host']}
        timing = retention(control)
        board = board_config.validate(control.get('board'))
        signage = signage_config.validate(control.get('signage'))
        mode, airline = control.get('mode'), control.get('airline')
        if mode not in ('board', 'counter', 'gate') or not isinstance(airline, str) or len(airline) > 100 or (mode != 'board' and not airline.strip()):
            raise ValueError('Invalid display instruction')
        refs = [control.get(key, '') for key in ('logo', 'image')]
        for digest in [signage['defaultImage']] + refs + ([board['logo']] if board else []) + [flight['airlineLogo'] for flight in flights] + [item.get('logo','') for item in airlines.values()]:
            if not isinstance(digest, str):
                raise ValueError('Invalid image ID')
            if digest:
                body = images.get(digest)
                if body is not None:
                    if hashlib.sha256(body).hexdigest() != digest:
                        raise ValueError('Image integrity failure')
                    self.upload_asset({'airport':airport, 'name':digest+'.png', 'body':base64.b64encode(body).decode()})
                self.asset(airport, digest)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT version FROM state WHERE airport=?', (airport,)).fetchone()[0]
            previous = db.execute('SELECT version FROM displays WHERE airport=? AND display_id=?', (airport,display_id)).fetchone()
            if state['version'] < old or (previous and control['version'] < previous[0]):
                raise ValueError('Older publication rejected')
            if clock is not None:clock_sync.accept(db,clock)
            if identity is None:db.execute('DELETE FROM received_manager_identity WHERE airport=?',(airport,))
            else:db.execute('INSERT OR REPLACE INTO received_manager_identity VALUES (?,?)',(airport,json.dumps(identity)))
            airport_names.write(db,airport,directory)
            airline_names.write(db,airport,airlines)
            board_config.write(db,airport,display_id,board)
            signage_config.write(db,airport,display_id,signage)
            db.execute('UPDATE state SET published=?,version=? WHERE airport=?', (json.dumps(flights,ensure_ascii=False),state['version'],airport))
            db.execute('INSERT INTO display_timing VALUES (?,?,?,?) ON CONFLICT(airport,display_id) DO UPDATE SET departure=excluded.departure,arrival=excluded.arrival', (airport,display_id,timing['departureHideMinutes'],timing['arrivalHideMinutes']))
            db.execute('INSERT INTO displays VALUES (?,?,?,?,?) ON CONFLICT(airport,display_id) DO UPDATE SET mode=excluded.mode,airline=excluded.airline,version=excluded.version', (airport,display_id,mode,airline,control['version']))
            db.execute('INSERT INTO display_assets VALUES (?,?,?,?) ON CONFLICT(airport,display_id) DO UPDATE SET logo=excluded.logo,image=excluded.image', (airport,display_id,*refs))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        raise ValueError('Feed redirects are not allowed')


def sync_once(store, source, airport, display_id, token=None):
    source = validate_source(source)
    opener = build_opener(NoRedirect())
    def fetch(path, params, limit):
        headers = {'Authorization':'Bearer '+token} if token else {}
        request = Request(source + path + '?' + urlencode(params), headers=headers)
        with opener.open(request, timeout=5) as response:
            body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError('Response exceeds limit')
        return body
    state = json.loads(fetch('/api/feed', {'airport':airport, 'displayId':display_id}, 256*1024))
    control = state['control']
    clock_delta=clock_sync.validate(state['clock'])-time.time() if state.get('clock') else None
    images = {}
    for digest in set([control.get(key, '') for key in ('logo', 'image')] + [(control.get('board') or {}).get('logo',''),(control.get('signage') or {}).get('defaultImage','')] + [flight.get('airlineLogo', '') for flight in state.get('flights', [])] + [item.get('logo','') for item in state.get('airlineNames',{}).values()]):
        if digest:
            try:
                store.asset(airport, digest)
            except ValueError:
                body = fetch('/asset', {'airport':airport, 'displayId':display_id, 'id':digest}, 2*1024*1024)
                if hashlib.sha256(body).hexdigest() != digest:
                    raise ValueError('Image integrity failure')
                # Keep verified download progress even if a later image times out.
                # Publication stays atomic in accept(), so the visible snapshot is unchanged.
                store.upload_asset({'airport':airport,'name':digest+'.png',
                                    'body':base64.b64encode(body).decode()})
    if clock_delta is not None:state['clock']['utcNow']=datetime.fromtimestamp(time.time()+clock_delta,timezone.utc).isoformat()
    store.accept(airport, display_id, state, control, images)
    store.last_sync_monotonic=time.monotonic()
    store.sync_failed=False


def receiver_handler(store):
    class ReadOnlyHandler(handler(store)):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            # Abandoned browser connections must not retain worker threads forever.
            self.connection.settimeout(15)

        def do_POST(self):
            self.send(403, {'error':'Display receiver is read-only'})

        def do_GET(self):
            if urlparse(self.path).path=='/api/receiver-status':return self.send(200,store.connection_status())
            if urlparse(self.path).path in ('/', '/api/registry'):
                return self.send(404, {'error':'Display receiver has no manager UI'})
            return super().do_GET()
    return ReadOnlyHandler


def main():
    parser = argparse.ArgumentParser(description='Pi-FIDS localhost display receiver prototype')
    parser.add_argument('--source')
    parser.add_argument('--airport', type=sites.airport_code)
    parser.add_argument('--timezone', type=sites.timezone_name)
    parser.add_argument('--display-id')
    parser.add_argument('--connection', help='Terminal-specific connection JSON; token never appears in browser URL')
    parser.add_argument('--port', type=int, default=8801)
    parser.add_argument('--database', default=str(Path.home()/'.pifids-v2'/'receiver.sqlite'))
    args = parser.parse_args()
    token = None
    if args.connection:
        if args.source or args.airport or args.display_id:
            parser.error('Use --connection alone for source and terminal identity')
        connection = json.loads(Path(args.connection).read_text(encoding='utf-8'))
        args.source, args.airport, args.display_id = connection['source'], connection['airport'], connection['displayId']
        token = connection['token']
        args.timezone=connection.get('timezone',sites.DEFAULT_ZONES.get(args.airport,'UTC'))
        if not isinstance(token, str) or not 32 <= len(token) <= 128 or not token.isascii() or any(c.isspace() for c in token):
            parser.error('Invalid terminal credential')
    if not args.source or not args.airport or not args.display_id:
        parser.error('Provide --connection or --source, --airport and --display-id')
    try:
        args.source = validate_source(args.source)
    except ValueError as error:
        parser.error(str(error))
    sites.airport_code(args.airport)
    Store.validate_display_id(args.display_id)
    store = ReceiverStore(args.database)
    store.configure_site(args.airport,args.timezone or sites.DEFAULT_ZONES.get(args.airport,'UTC'))
    def poll():
        while True:
            try:
                sync_once(store,args.source,args.airport,args.display_id,token)
            except Exception as error:
                store.sync_failed=True
                logging.warning('Sync failed; keeping disk snapshot: %s', type(error).__name__)
            time.sleep(5)
    # Edge requests several shell/image resources concurrently at startup.
    # Keep a larger listen backlog to avoid connection stalls on slow Windows PCs.
    ThreadingHTTPServer.request_queue_size = 64
    server = ThreadingHTTPServer(('127.0.0.1',args.port),receiver_handler(store))
    threading.Thread(target=poll,daemon=True).start()
    print('Receiver: http://127.0.0.1:%s/display?%s' % (args.port,urlencode({'airport':args.airport,'displayId':args.display_id,'kiosk':'1'})),flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
