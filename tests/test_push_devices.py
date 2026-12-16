import base64
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from test_deployment import server


class PushDeviceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'orders.db'
        with sqlite3.connect(path) as db:
            db.executescript("""
             CREATE TABLE shop_order_links(public_id TEXT PRIMARY KEY);
             CREATE TABLE shop_order_notifications(id TEXT PRIMARY KEY, public_id TEXT, kind TEXT);
            """)
        self.sender = Mock()
        self.alerts = server.Notifications(path, push=self.sender, clock=lambda: self.now)
        self.now = 100
        self.sub = {'endpoint': 'https://fcm.googleapis.com/test',
                    'keys': {'auth': base64.urlsafe_b64encode(bytes(16)).decode(),
                             'p256dh': base64.urlsafe_b64encode(b'\x04' + bytes(64)).decode()}}

    def test_public_test_is_isolated_from_order_alerts(self):
        device = self.alerts.update_device
        device(dict(action='subscribe', subscription=self.sub, orders=True))
        with self.alerts.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM shop_push_order_devices").fetchone()[0], 0)
        self.alerts.deliver_test()
        self.alerts.deliver_test()
        self.sender.assert_called_once_with(self.sub, {'kind':'test', 'tag':'print-studio-test'})
        self.assertEqual(device(dict(action='status', subscription=self.sub))['test'], 'sent')
        self.now += 15
        device(dict(action='test', subscription=self.sub))
        self.alerts.deliver_test()
        self.assertEqual(self.sender.call_count, 2)
        device(dict(action='unsubscribe', subscription=self.sub))
        self.assertFalse(device(dict(action='status', subscription=self.sub))['registered'])

    def test_only_owner_can_manage_order_device(self):
        device = self.alerts.update_device
        device(dict(action='subscribe', subscription=self.sub), orders=True)
        for action in ('test', 'subscribe', 'unsubscribe'):
            with self.assertRaises(ValueError):
                device(dict(action=action, subscription=self.sub))
        with self.alerts.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM shop_push_order_devices").fetchone()[0], 1)
        device(dict(action='unsubscribe', subscription=self.sub), orders=True)
