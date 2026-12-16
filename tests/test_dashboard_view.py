import unittest
from unittest.mock import patch
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path

from test_workflows import fixture
from test_deployment import server


class DashboardViewTests(unittest.TestCase):
    def test_reuse_while_syncing_and_rebuild_on_same_version_formula_refresh(self):
        with TemporaryDirectory() as data:
            payload = fixture()
            store = server.SQLiteWorkbook.initialize(Path(data)/'state.sqlite3', payload, 'test')
            server._render_workbook.cache_clear()
            self.addCleanup(server._render_workbook.cache_clear)
            with patch.object(server,'DRIVE',store), patch.object(server,'assistant_provider',return_value=None):
                self.assertEqual(server.state()['metrics']['Revenue'],100)
                with patch.object(store,'download',side_effect=AssertionError('Waited for sync')), \
                     patch.object(server.openpyxl,'load_workbook',side_effect=AssertionError('Parsed twice')):
                    self.assertEqual(server.state()['metrics']['Revenue'],100)
                book = server.openpyxl.load_workbook(BytesIO(payload))
                book['Dashboard']['A7'] = 200
                output = BytesIO()
                book.save(output)
                store.upload(output.getvalue(), '1')
                self.assertEqual(server.state()['metrics']['Revenue'],200)
                # A different export of the same records must invalidate the view.
                book.properties.title = 'Recalculated sheet'
                output = BytesIO()
                book.save(output)
                self.assertTrue(store.refresh_export_cache(output.getvalue(), '2'))
                misses = server._render_workbook.cache_info().misses
                server.state()
                self.assertEqual(server._render_workbook.cache_info().misses, misses + 1)
