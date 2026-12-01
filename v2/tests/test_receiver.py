import hashlib
import tempfile
import unittest
from pathlib import Path
from pifids.receiver import ReceiverStore
from test_assets import png


class ReceiverTests(unittest.TestCase):
    def test_restart_restore_and_failed_update_keeps_visible_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'receiver.sqlite'
            store=ReceiverStore(path)
            digest=hashlib.sha256(png()).hexdigest()
            state={'airport':'ROR','version':1,'flights':[{'airport':'ROR','flightNumber':'TEST1','destination':'Guam','time':'10:00'}]}
            control={'displayId':'gate-01','mode':'gate','airline':'Sample','logo':digest,'image':'','version':1}
            state['managerIdentity']={'role':'primary','host':'ROR-FIDS-01'}
            store.accept('ROR','gate-01',state,control,{digest:png()})
            restored=ReceiverStore(path)
            self.assertEqual(restored.read('ROR')['flights'][0]['flightNumber'],'TEST1')
            self.assertEqual(restored.asset('ROR',digest)[1],png())
            self.assertEqual(restored.read('ROR')['managerIdentity'],{'role':'primary','host':'ROR-FIDS-01'})
            for new_state,new_control,images in ((dict(state,version=2),dict(control,image='0'*64,version=2),{'0'*64:b'bad'}),(dict(state,version=0),control,{}),(dict(state,airport='SHI'),control,{})):
                with self.assertRaises(ValueError):
                    restored.accept('ROR','gate-01',new_state,new_control,images)
                self.assertEqual(restored.read('ROR')['version'],1)
                self.assertEqual(restored.read('ROR')['managerIdentity']['host'],'ROR-FIDS-01')
                self.assertEqual(restored.display('ROR','gate-01')['image'],'')
            self.assertEqual(restored.read('ROR')['draft'],[])

    def test_flight_logos_are_saved_and_missing_logos_block_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            store=ReceiverStore(Path(directory)/'receiver.sqlite')
            digest=hashlib.sha256(png()).hexdigest()
            flight={'airport':'ROR','flightNumber':'TEST1','destination':'Guam','time':'10:00','airlineLogo':digest}
            state={'airport':'ROR','version':1,'flights':[flight]}
            control={'displayId':'board','mode':'board','airline':'','version':0}
            with self.assertRaises(ValueError):
                store.accept('ROR','board',state,control,{})
            self.assertEqual(store.read('ROR')['version'],0)
            store.accept('ROR','board',state,control,{digest:png()})
            self.assertEqual(store.read('ROR')['flights'][0]['airlineLogo'],digest)
            self.assertEqual(store.asset('ROR',digest)[1],png())

    def test_partial_image_download_is_reused_after_timeout(self):
        import io,json
        from unittest.mock import patch
        from urllib.parse import urlparse,parse_qs
        from pifids.receiver import sync_once
        with tempfile.TemporaryDirectory() as directory:
            store=ReceiverStore(Path(directory)/'receiver.sqlite')
            first=png();second=png()+b'additional image metadata'
            bodies={hashlib.sha256(x).hexdigest():x for x in (first,second)}
            ids=list(bodies)
            state={'airport':'ROR','version':1,'flights':[], 'control':{
                'displayId':'board','mode':'board','airline':'','version':1,
                'logo':ids[0],'image':ids[1]}}
            fetched=[];fail=[True]
            class Opener:
                def open(self,request,timeout):
                    if urlparse(request.full_url).path=='/api/feed':
                        return io.BytesIO(json.dumps(state).encode())
                    digest=parse_qs(urlparse(request.full_url).query)['id'][0]
                    fetched.append(digest)
                    if fail[0] and len(fetched)==2:
                        raise TimeoutError('temporary image timeout')
                    return io.BytesIO(bodies[digest])
            with patch('pifids.receiver.build_opener',return_value=Opener()):
                with self.assertRaises(TimeoutError):sync_once(store,'http://127.0.0.1:8805','ROR','board')
                self.assertEqual(store.read('ROR')['version'],0)
                self.assertEqual(store.asset('ROR',fetched[0])[1],bodies[fetched[0]])
                fail[0]=False
                sync_once(store,'http://127.0.0.1:8805','ROR','board')
            self.assertEqual(fetched.count(fetched[0]),1)
            self.assertEqual(store.read('ROR')['version'],1)
            self.assertTrue(store.connection_status()['online'])

    def test_recovery_script_is_served_and_referenced_by_display_shell(self):
        import threading
        from http.server import ThreadingHTTPServer
        from urllib.request import urlopen
        from pifids.receiver import receiver_handler
        with tempfile.TemporaryDirectory() as directory:
            server=ThreadingHTTPServer(('127.0.0.1',0),receiver_handler(ReceiverStore(Path(directory)/'db')))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                base='http://127.0.0.1:'+str(server.server_port)
                with urlopen(base+'/static/display-recovery.js') as response:
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.version,11)
                    self.assertIn(b'root.DisplayRecovery=api',response.read())
                with urlopen(base+'/display') as response:
                    self.assertIn(b'/static/display-recovery.js',response.read())
                from http.client import HTTPConnection
                connection=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
                try:
                    connection.request('GET','/api/receiver-status')
                    connection.getresponse().read();socket=connection.sock
                    connection.request('GET','/api/receiver-status')
                    connection.getresponse().read()
                    self.assertIsNotNone(socket)
                    self.assertIs(connection.sock,socket)
                finally:connection.close()
            finally:
                server.shutdown();server.server_close();thread.join()
