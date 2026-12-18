from unittest import TestCase
from unittest.mock import patch
from pifids.lan import FeedActivity


class FeedActivityTests(TestCase):
    def test_freshness_boundary_scope_and_standby(self):
        with patch('pifids.lan.time.monotonic') as clock:
            clock.return_value = 0
            tracker = FeedActivity()
            self.assertFalse(tracker.status('ROR','primary')['observing'])
            clock.return_value = 4
            tracker.received('ROR','RORFCA01')
            clock.return_value = 64
            self.assertEqual(tracker.status('ROR','primary'), {'observing':True,'online':['RORFCA01']})
            self.assertEqual(tracker.status('ROR','standby'), {'observing':False,'online':[]})
            self.assertFalse(tracker.status('SHI','primary')['online'])
            clock.return_value += .1
            self.assertEqual(tracker.status('ROR','primary'), {'observing':True,'online':[]})
