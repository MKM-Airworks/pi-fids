import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pifids.manager_identity import banner

class IdentityTests(unittest.TestCase):
    def test_roles_are_explicit_and_host_is_escaped(self):
        with tempfile.TemporaryDirectory() as directory, patch('pifids.manager_identity.socket.gethostname',return_value='<host>'):
            database=Path(directory)/'manager.sqlite'
            self.assertIn('役割未設定',banner(database))
            config=database.with_name('manager-identity.json')
            for role,label in [('primary','主系'),('standby','従系'),('invalid','役割未設定')]:
                config.write_text(json.dumps({'role':role}))
                result=banner(database,'http://example.test:8805')
                self.assertIn(label,result)
                self.assertIn('&lt;host&gt;',result)
                self.assertNotIn('<host>',result)
                self.assertIn('切替は手動',result)
