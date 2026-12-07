"""LAN management survives startup only when explicitly configured."""
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / 'deploy/windows/setup/Run-Manager.pyw'

class ManagerLanStartupTests(unittest.TestCase):
    def arguments(self, network=None):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'MKM/PiFidsManager'
            (root / 'data').mkdir(parents=True)
            site = {'lanAddress': '172.26.24.111'}
            if network is not None:
                site['managementLan'] = network
            (root / 'data/site.json').write_text(json.dumps(site))
            stdout, stderr, argv = sys.stdout, sys.stderr, sys.argv
            captured = []
            try:
                with patch.dict(os.environ, {'LOCALAPPDATA': temporary}), patch(
                    'runpy.run_module', side_effect=lambda *a, **k: captured.extend(sys.argv)
                ):
                    runpy.run_path(str(SCRIPT))
            finally:
                if sys.stdout is not stdout:
                    sys.stdout.close()
                if sys.stderr is not stderr:
                    sys.stderr.close()
                sys.stdout, sys.stderr, sys.argv = stdout, stderr, argv
            return captured

    def test_explicit_configuration_preserves_host_subnet_and_port(self):
        args = self.arguments({'enabled': True, 'allowedSubnet': '172.26.24.0/24', 'port': 8806})
        for flag, value in [('--manager-lan-host', '172.26.24.111'),
                            ('--manager-lan-subnet', '172.26.24.0/24'),
                            ('--manager-lan-port', '8806')]:
            self.assertEqual(args[args.index(flag) + 1], value)

    def test_missing_or_disabled_configuration_does_not_open_lan_console(self):
        for network in [None, {'enabled': False, 'allowedSubnet': '172.26.24.0/24'}]:
            self.assertNotIn('--manager-lan-host', self.arguments(network))

if __name__ == '__main__':
    unittest.main()
