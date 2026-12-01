import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from pifids import remote_support

class RemoteSupportTests(unittest.TestCase):
    def test_missing_install_does_not_run_command(self):
        with patch.object(remote_support,'executable',return_value=None),patch.object(remote_support.subprocess,'run') as run:
            self.assertEqual(remote_support.status()['state'],'not-installed')
            run.assert_not_called()
            with self.assertRaises(ValueError):remote_support.reconnect()

    def test_status_excludes_peers_addresses_accounts_and_auth_urls(self):
        raw={'BackendState':'Running','Self':{'HostName':'TEST-PC','TailscaleIPs':['100.1.2.3']},'Peer':{'private':'value'},'AuthURL':'secret'}
        with patch.object(remote_support,'executable',return_value=Path('/synthetic/tailscale')),patch.object(remote_support.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(raw))):
            self.assertEqual(remote_support.status(),{'installed':True,'state':'connected','host':'TEST-PC','canReconnect':False})

    def test_cli_timeout_is_unavailable_not_disconnected(self):
        with patch.object(remote_support,'executable',return_value=Path('/synthetic/tailscale')),patch.object(remote_support.subprocess,'run',side_effect=subprocess.TimeoutExpired('tailscale',6)):
            self.assertEqual(remote_support.status()['state'],'unavailable')

    def test_unenrolled_node_never_starts_interactive_login(self):
        with patch.object(remote_support,'status',return_value={'state':'needs-login'}),patch.object(remote_support.subprocess,'run') as run:
            with self.assertRaises(ValueError):remote_support.reconnect()
            run.assert_not_called()

    def test_reconnect_preserves_registered_preferences_without_auth_keys(self):
        with patch.object(remote_support,'status',side_effect=[{'state':'disconnected'},{'state':'connected'}]),patch.object(remote_support,'executable',return_value=Path('/synthetic/tailscale')),patch.object(remote_support.subprocess,'run',return_value=subprocess.CompletedProcess([],0)) as run:
            self.assertEqual(remote_support.reconnect()['state'],'connected')
            self.assertEqual(run.call_args.args[0],['/synthetic/tailscale','up','--timeout=10s'])
