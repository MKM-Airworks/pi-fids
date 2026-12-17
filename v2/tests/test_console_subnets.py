import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pifids.manager_network import create_listener


class ConsoleSubnetsTest(unittest.TestCase):
    def listener(self, host='192.168.1.10', additional=(), authenticated=True):
        with patch('pifids.manager_network.ThreadingHTTPServer', side_effect=lambda addr, cls: cls):
            return create_listener(host, '192.168.1.0/24', 8806, authenticated, object, additional)

    def test_default_and_opt_in(self):
        for host in ('192.168.1.10', '192.168.1.11'):
            def allowed(handler, client, header=host + ':8806'):
                return handler.allowed(SimpleNamespace(client_address=(client, 0), headers={'Host': header}))

            self.assertFalse(allowed(self.listener(host), '192.168.2.1'))
            handler = self.listener(host, ['192.168.2.0/24'])
            self.assertTrue(allowed(handler, '192.168.1.42'))
            self.assertTrue(allowed(handler, '192.168.2.42'))
            self.assertFalse(allowed(handler, '192.168.3.42'))
            self.assertFalse(allowed(handler, '192.168.2.42', 'other'))

    def test_invalid_configuration(self):
        for value in ('192.168.2.0/24', ['0.0.0.0/0'], ['::1'], ['192.168.2.1/24'], [123]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.listener(additional=value)
        with self.assertRaises(ValueError):
            self.listener(authenticated=False)
