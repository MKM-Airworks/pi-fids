"""Check GDM edits preserve unrelated settings and USB kits ship entry points."""
import importlib.util
from pathlib import Path
import tarfile
import tempfile
import unittest

V2 = Path(__file__).resolve().parents[1]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result

class UsbSetupTests(unittest.TestCase):
    def test_gdm_replaces_old_login_only_in_daemon_section(self):
        helper = module('display_system', V2/'deploy/ubuntu/configure-display-system.py')
        source = '[daemon]\nAutomaticLoginEnable=false\nAutomaticLogin=old\nWaylandEnable=false\n[security]\nDisallowTCP=true\n'
        result = helper.daemon_config(source, 'display')
        self.assertIn('WaylandEnable=false\n', result)
        self.assertIn('[security]\nDisallowTCP=true', result)
        self.assertEqual(result.count('AutomaticLogin='), 1)
        self.assertIn('AutomaticLogin=display\n[security]', result)
        self.assertEqual(helper.daemon_config(result, 'display'), result)
    def test_gdm_without_daemon_preserves_security_section(self):
        helper = module('display_system2', V2/'deploy/ubuntu/configure-display-system.py')
        result = helper.daemon_config('[security]\nDisallowTCP=true\n', 'display')
        self.assertTrue(result.startswith('[security]\nDisallowTCP=true\n'))
        self.assertIn('[daemon]\nAutomaticLoginEnable=true\nAutomaticLogin=display', result)
    def test_ubuntu_archive_contains_executable_usb_entry_and_no_credentials(self):
        builder = module('usb_builder', V2/'deploy/build-packages.py')
        with tempfile.TemporaryDirectory() as tmp:
            archive = builder.ubuntu(Path(tmp), 'Display', 'test')
            with tarfile.open(archive) as z:
                prefix = 'Pi-FIDS-Display-test-ubuntu/'
                self.assertTrue(z.getmember(prefix+'Install-Display.sh').mode & 0o100)
                for name in ('setup-display.py', 'configure-display-system.py', 'install.py', 'launch.py'):
                    z.getmember(prefix+name)
                self.assertFalse(any(n.endswith('connection.json') for n in z.getnames()))

if __name__ == '__main__': unittest.main()
