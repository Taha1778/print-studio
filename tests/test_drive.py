"""Conflict and cache checks without contacting Google or reading credentials."""
import threading
import unittest
from unittest.mock import Mock
from test_deployment import server
from drive_workbook import DriveWorkbook, DriveSyncError

class DriveTests(unittest.TestCase):
    def setUp(self):
        self.drive=object.__new__(DriveWorkbook);self.drive.lock=threading.RLock();self.drive.file_id='test'
        self.drive.version='1';self.drive.etag='old';self.drive.cached_bytes=b'PKtest'
        self.drive._metadata=Mock(return_value=('1','tag'));self.drive._request=Mock(return_value=(b'PKnew',{}))
    def test_unchanged_version_reuses_memory(self):
        self.assertEqual(self.drive.download(),('1',b'PKtest'));self.drive._request.assert_not_called()
    def test_changed_version_downloads(self):
        self.drive._metadata.return_value=('2','new');self.assertEqual(self.drive.download(),('2',b'PKnew'))
    def test_conflicting_write_refused(self):
        self.drive._metadata.return_value=('2','new')
        with self.assertRaises(DriveSyncError):self.drive.upload(b'PKsave','1')
        self.drive._request.assert_not_called();self.assertIsNone(self.drive.cached_bytes)
    def test_write_uses_conditional_version(self):
        self.drive.upload(b'PKsave','1');self.assertEqual(self.drive._request.call_args.kwargs['etag'],'tag')
        self.assertEqual(self.drive.cached_bytes,b'PKsave')
    def test_non_workbook_rejected(self):
        self.drive.version=None;self.drive._request.return_value=(b'not excel',{})
        with self.assertRaises(DriveSyncError):self.drive.download()
