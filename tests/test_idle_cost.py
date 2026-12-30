"""Idle work must stay cheap: no repeated workbook parsing, database reopening or split responses."""
import sys, tempfile, unittest
from io import BytesIO
from pathlib import Path
from threading import RLock
from unittest.mock import patch
import openpyxl
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'studio'))
import workbook_sync
from drive_workbook import DriveSyncError
from messaging import Messenger
from sqlite_workbook import SQLiteWorkbook


def content(book):
    out = BytesIO(); book.save(out); return out.getvalue()


def change(payload, cell, value):
    book = openpyxl.load_workbook(BytesIO(payload)); book.active[cell] = value; return content(book)


class FakeDrive:
    def __init__(self, payload): self.payload, self.version = payload, 1
    def download(self): return str(self.version), self.payload
    def upload(self, payload, expected):
        if str(self.version) != str(expected): raise DriveSyncError('conflict')
        self.payload = payload; self.version += 1


class TrackingLock:
    def __init__(self): self.lock, self.entered = RLock(), 0
    def __enter__(self): self.entered += 1; return self.lock.__enter__()
    def __exit__(self, *args): return self.lock.__exit__(*args)


class IdleSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        book = openpyxl.Workbook(); book.active.title = 'Sales'
        book.active['A6'] = 'ID'; book.active['B6'] = 'Amount'; book.active['A7'] = 'Original'; book.active['B7'] = 10
        raw = content(book)
        self.store = SQLiteWorkbook.initialize(Path(self.tmp.name) / 'data.sqlite3', raw, 'test')
        self.drive, self.lock = FakeDrive(raw), TrackingLock()
        self.sync = workbook_sync.WorkbookSync(self.store, self.drive, self.lock)

    def value(self, payload, cell):
        return openpyxl.load_workbook(BytesIO(payload)).active[cell].value

    def test_unchanged_cycle_parses_nothing_and_never_blocks_writers(self):
        first = self.sync.run(); entered = self.lock.entered
        with patch.object(workbook_sync.openpyxl, 'load_workbook', side_effect=AssertionError('parsed')):
            second = self.sync.run()
        self.assertIsNone(second['error']); self.assertEqual(self.lock.entered, entered)
        self.assertGreater(second['lastSync'], first['lastSync'])

    def test_edits_after_idle_cycles_still_flow_both_ways(self):
        for _ in range(3): self.sync.run()
        self.drive.upload(change(self.drive.payload, 'A8', 'Remote'), self.drive.version)
        self.sync.run(); self.sync.run()
        self.assertEqual(self.value(self.store.download()[1], 'A8'), 'Remote')
        version, payload = self.store.download(); self.store.upload(change(payload, 'A9', 'Local'), version)
        self.sync.run(); self.sync.run()
        self.assertEqual(self.value(self.drive.payload, 'A9'), 'Local')

    def test_failure_is_reported_then_cleared_after_idle(self):
        self.sync.run(); self.sync.run(); working = self.drive.download
        def fail(): raise DriveSyncError('Drive offline')
        self.drive.download = fail
        self.assertEqual(self.sync.run()['error'], 'Drive offline')
        self.drive.download = working
        self.assertIsNone(self.sync.run()['error'])

    def test_unresolved_conflict_is_never_treated_as_settled(self):
        self.sync.run()
        version, payload = self.store.download(); self.store.upload(change(payload, 'B7', 20), version)
        self.drive.upload(change(self.drive.payload, 'B7', 30), self.drive.version)
        for _ in range(3): self.assertEqual(len(self.sync.run()['conflicts']), 1)


class IdleMessagingTests(unittest.TestCase):
    def test_idle_polls_keep_the_write_ahead_log_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'messages.sqlite3'
            messenger = Messenger(path, lambda *a, **k: {}, lambda *a, **k: {})
            self.addCleanup(messenger.keeper.close) if hasattr(messenger, 'keeper') else None
            shm = Path(str(path) + '-shm')
            self.assertTrue(shm.exists(), 'every poll recreates the WAL index')
            inode = shm.stat().st_ino
            for _ in range(20): messenger.send_one(); messenger.process_one()
            self.assertEqual(shm.stat().st_ino, inode)


if __name__ == '__main__':
    unittest.main()
