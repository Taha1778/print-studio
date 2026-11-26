"""Environment-only Drive keys and redacted failures; no network or real keys."""
import base64
import json
import os
import unittest
from unittest.mock import patch
from test_deployment import server
from drive_workbook import DriveWorkbook, DriveSyncError

class EnvironmentCredentialsTests(unittest.TestCase):
    def test_env_key_is_parsed_in_memory(self):
        info = {'type': 'service_account', 'private_key': 'fixture-only'}
        value = base64.b64encode(json.dumps(info).encode()).decode()
        with patch.dict(os.environ, {'STUDIO_DRIVE_FILE_ID':'fixture', 'STUDIO_DRIVE_SERVICE_ACCOUNT_B64':value}, clear=True), \
             patch('drive_workbook.service_account.Credentials.from_service_account_info') as create, \
             patch('drive_workbook.service_account.Credentials.from_service_account_file') as disk:
            source = DriveWorkbook.from_env()
            self.assertEqual(source.file_id, 'fixture')
            create.assert_called_once_with(info, scopes=[DriveWorkbook.SCOPE])
            disk.assert_not_called()

    def test_invalid_keys_do_not_leak_values(self):
        for value in ('not-base64-secret', base64.b64encode(b'[]').decode(), base64.b64encode(b'{broken-secret').decode()):
            with self.subTest(value=value), patch.dict(os.environ, {'STUDIO_DRIVE_FILE_ID':'fixture', 'STUDIO_DRIVE_SERVICE_ACCOUNT_B64':value}, clear=True):
                with self.assertRaises(DriveSyncError) as caught:
                    DriveWorkbook.from_env()
                self.assertNotIn(value, str(caught.exception))
                self.assertIsNone(caught.exception.__cause__)

    def test_missing_key_fails_closed(self):
        with patch.dict(os.environ, {'STUDIO_DRIVE_FILE_ID':'fixture'}, clear=True):
            with self.assertRaises(DriveSyncError):
                DriveWorkbook.from_env()
