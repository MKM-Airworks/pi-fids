import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pifids.security import Security

V2=Path(__file__).resolve().parents[1]
INIT=V2/'deploy/windows/setup/Initialize-Manager.py'
spec=importlib.util.spec_from_file_location('package_builder',V2/'deploy/build-packages.py')
builder=importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
ACCOUNT={'username':'test-admin','password':'123456789012'}


class InitialAdminTests(unittest.TestCase):
    def run_init(self,root,config,*extra):
        env={**os.environ,'PYTHONPATH':str(V2)+os.pathsep+os.environ.get('PYTHONPATH','')}
        return subprocess.run([sys.executable,str(INIT),'--root',str(root),'--airport','ROR',
            '--timezone','Pacific/Palau','--lan-address','192.0.2.10',
            '--initial-admin-config',str(config),*extra],env=env,capture_output=True,text=True)
    def test_preconfigured_admin_is_hashed_and_can_log_in(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);cfg=base/'account.json';cfg.write_text(json.dumps(ACCOUNT))
            root=base/'manager'
            result=self.run_init(root,cfg,'--check-only')
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertFalse(root.exists())
            result=self.run_init(root,cfg)
            self.assertEqual(result.returncode,0,result.stderr)
            security=Security(root/'data/lan-auth.json')
            self.assertFalse(security.setup_required())
            self.assertTrue(security.login(ACCOUNT['username'],ACCOUNT['password'],'127.0.0.1'))
            for name in ('lan-auth.json','lan-auth.users.json'):
                self.assertNotIn(ACCOUNT['password'],(root/'data'/name).read_text())
            self.assertNotIn(ACCOUNT['password'],result.stdout)
    def test_invalid_credentials_do_not_create_installation(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);cfg=base/'invalid.json';cfg.write_text(json.dumps({**ACCOUNT,'password':'short'}))
            root=base/'manager'
            self.assertNotEqual(self.run_init(root,cfg).returncode,0)
            self.assertFalse(root.exists())


class PackageTests(unittest.TestCase):
    def test_only_private_manager_contains_credentials_and_helper_is_bundled(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp);runtime=output/'runtime.zip'
            with zipfile.ZipFile(runtime,'w') as archive:
                archive.writestr('python.exe',b'synthetic-test-runtime')
                archive.writestr('pythonw.exe',b'synthetic-test-runtime')
                archive.writestr('python313._pth',b'python313.zip\n.\n')
            generic=builder.windows(output,'Manager','test',runtime)
            private=builder.windows(output,'Manager','test',runtime,initial_admin=ACCOUNT)
            display=builder.windows(output,'Display','test',runtime)
            with zipfile.ZipFile(generic) as z:
                self.assertIn('clock_helper.py',z.namelist())
                self.assertIn('Install-ClockHelper.ps1',z.namelist())
                self.assertNotIn('initial-admin.local.json',z.namelist())
                self.assertNotIn(ACCOUNT['password'],z.read('INITIAL-LOGIN.html').decode())
            with zipfile.ZipFile(private) as z:
                self.assertEqual(json.loads(z.read('initial-admin.local.json')),ACCOUNT)
                self.assertIn(ACCOUNT['password'],z.read('INITIAL-LOGIN.html').decode())
            with zipfile.ZipFile(display) as z:
                self.assertNotIn('initial-admin.local.json',z.namelist())
                self.assertNotIn('clock_helper.py',z.namelist())
            self.assertIn('-private-',private.name)
            if os.name!='nt':self.assertEqual(private.stat().st_mode & 0o777,0o600)
            with self.assertRaises(ValueError):builder.windows(output,'Display','bad',runtime,initial_admin=ACCOUNT)

if __name__=='__main__':unittest.main()
