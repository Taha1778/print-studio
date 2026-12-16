import importlib
import json
import os
from pathlib import Path
import sys
import unittest
import tempfile
import atexit
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
_test_data = tempfile.TemporaryDirectory(prefix='studio-tests-')
atexit.register(_test_data.cleanup)
from messaging import Messenger
from customer_store import CustomerStore
# Importing the server must never read the owner's .env or start a live worker.
with patch.dict(os.environ, {'STUDIO_DRIVE_FILE_ID':'', 'STUDIO_DATABASE_PATH':'',
                            'STUDIO_EXCEL_SYNC':'false'}, clear=True), \
     patch('customer_store.CustomerStore', return_value=CustomerStore(Path(_test_data.name)/'customers.sqlite3')), \
     patch('dotenv.load_dotenv'), patch.object(Messenger, 'start'), \
     patch.object(Path, 'with_name', return_value=Path(_test_data.name)/'messages.sqlite3'):
    server=importlib.import_module('server')
import agent_runner
from drive_workbook import DriveSyncError

class DeploymentTests(unittest.TestCase):
    def test_reads_fail_without_drive(self):
        with patch.object(server,'DRIVE',None),patch.object(server.openpyxl,'load_workbook') as loader:
            with self.assertRaises(DriveSyncError):server.state()
            loader.assert_not_called()
    def test_writes_fail_without_drive(self):
        with patch.object(server,'DRIVE',None),patch.object(server.openpyxl,'load_workbook') as loader:
            with self.assertRaises(DriveSyncError):server.entry({'sheet':'Sales','values':{'Invoice ID':'TEST'}})
            loader.assert_not_called()
    def test_agent_never_receives_server_credentials(self):
        fake=Mock(stdout='{"clarification":"Need a date"}')
        with patch.dict(os.environ,{'AGY_ENABLED':'true','META_APP_SECRET':'secret','STUDIO_PASSWORD':'password','STUDIO_DRIVE_CREDENTIALS':'private-key','STUDIO_DRIVE_SERVICE_ACCOUNT_B64':'private-json','INSTAGRAM_ACCESS_TOKEN':'private-meta','CLOUDFLARE_TUNNEL_TOKEN':'private-tunnel'}),patch.object(agent_runner,'executable',return_value='/bin/agy'),patch.object(agent_runner.subprocess,'run',return_value=fake) as run:
            self.assertEqual(agent_runner.generate('Test context'),{'clarification':'Need a date'})
            env=run.call_args.kwargs['env']
            self.assertNotIn('META_APP_SECRET',env)
            self.assertNotIn('STUDIO_PASSWORD',env)
            self.assertNotIn('STUDIO_DRIVE_CREDENTIALS',env)
            for name in ('STUDIO_DRIVE_SERVICE_ACCOUNT_B64','INSTAGRAM_ACCESS_TOKEN','CLOUDFLARE_TUNNEL_TOKEN'):
                self.assertNotIn(name,env)
            args=run.call_args.args[0]
            settings=json.loads(args[args.index('--settings')+1])
            self.assertIn('read_file(*)',settings['permissions']['deny'])
            self.assertIn('command(*)',settings['permissions']['deny'])
            self.assertEqual(args[args.index('--effort')+1],'low')
            self.assertEqual(args[args.index('--model')+1],'gemini-4-hydrogen-low')
    def test_head_requires_login(self):
        handler=object.__new__(server.Handler)
        handler.authorized=lambda:False
        handler.require_login=Mock(return_value='denied')
        self.assertEqual(handler.do_HEAD(),'denied')

if __name__=='__main__':unittest.main()
