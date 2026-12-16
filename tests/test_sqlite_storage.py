import sys,tempfile,unittest
from pathlib import Path
from io import BytesIO
import openpyxl
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
from sqlite_workbook import SQLiteWorkbook
from drive_workbook import DriveSyncError
class SQLiteTests(unittest.TestCase):
 def test_import_write_audit_conflict_backup_and_restart(self):
  with tempfile.TemporaryDirectory() as directory:
   book=openpyxl.Workbook();book.active.title='Sales';book.active['A1']='Original';book.active['B1']='=1+2';out=BytesIO();book.save(out)
   path=Path(directory)/'studio.sqlite3';store=SQLiteWorkbook.initialize(path,out.getvalue(),'test')
   version,raw=store.download();loaded=openpyxl.load_workbook(BytesIO(raw));self.assertEqual(loaded.active['B1'].value,'=1+2')
   loaded.active['A1']='Edited';out=BytesIO();loaded.save(out);store.upload(out.getvalue(),version)
   with self.assertRaises(DriveSyncError):store.upload(out.getvalue(),version)
   with store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM audit').fetchone()[0],1)
   restarted=SQLiteWorkbook(path);_,raw=restarted.download();self.assertEqual(openpyxl.load_workbook(BytesIO(raw)).active['A1'].value,'Edited')
   self.assertTrue(list((Path(directory)/'backups').glob('*.sqlite3')))
   with self.assertRaises(DriveSyncError):SQLiteWorkbook.initialize(path,out.getvalue(),'test')
 def test_missing_database_fails_closed(self):
  with tempfile.TemporaryDirectory() as directory:
   with self.assertRaises(DriveSyncError):SQLiteWorkbook(Path(directory)/'missing.sqlite3')

 def test_calculated_cache_refresh_is_not_a_business_edit(self):
  with tempfile.TemporaryDirectory() as directory:
   book=openpyxl.Workbook();book.active['A1']='=1+2';out=BytesIO();book.save(out)
   store=SQLiteWorkbook.initialize(Path(directory)/'studio.sqlite3',out.getvalue(),'test')
   self.assertTrue(store.refresh_export_cache(out.getvalue(),'1'))
   self.assertFalse(store.refresh_export_cache(out.getvalue(),'0'))
   book.active['B1']='Unmerged remote edit';different=BytesIO();book.save(different)
   self.assertFalse(store.refresh_export_cache(different.getvalue(),'1'))
   with store.connect() as db:
    self.assertEqual(db.execute('SELECT count(*) FROM audit').fetchone()[0],0)
    self.assertEqual(db.execute('SELECT version FROM workbook').fetchone()[0],1)
