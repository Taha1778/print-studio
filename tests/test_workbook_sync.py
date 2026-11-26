import sys,tempfile,unittest
from pathlib import Path
from io import BytesIO
from threading import RLock
import openpyxl
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
from sqlite_workbook import SQLiteWorkbook
from workbook_sync import WorkbookSync
from drive_workbook import DriveSyncError

def content(book):
 out=BytesIO();book.save(out);return out.getvalue()
def change(payload,cell,value):
 b=openpyxl.load_workbook(BytesIO(payload));b.active[cell]=value;return content(b)
class FakeDrive:
 def __init__(self,payload):self.payload=payload;self.version=1
 def download(self):return str(self.version),self.payload
 def upload(self,payload,expected):
  if str(self.version)!=str(expected):raise DriveSyncError('conflict')
  self.payload=payload;self.version+=1
class SyncTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();b=openpyxl.Workbook();b.active.title='Sales';b.active['A6']='ID';b.active['B6']='Amount';b.active['A7']='Original';b.active['B7']=10
  self.raw=content(b);self.store=SQLiteWorkbook.initialize(Path(self.tmp.name)/'data.sqlite3',self.raw,'test');self.drive=FakeDrive(self.raw);self.sync=WorkbookSync(self.store,self.drive,RLock())
 def tearDown(self):self.tmp.cleanup()
 def test_independent_changes_flow_both_directions(self):
  v,p=self.store.download();self.store.upload(change(p,'A8','Dashboard'),v)
  self.drive.upload(change(self.drive.payload,'A9','Excel'),'1')
  result=self.sync.run();self.assertFalse(result['conflicts']);self.assertIsNone(result['error'])
  for payload in [self.store.download()[1],self.drive.payload]:
   b=openpyxl.load_workbook(BytesIO(payload));self.assertEqual(b.active['A8'].value,'Dashboard');self.assertEqual(b.active['A9'].value,'Excel')
 def test_conflict_waits_for_explicit_choice_and_rejects_stale_choice(self):
  v,p=self.store.download();self.store.upload(change(p,'B7',20),v);self.drive.upload(change(self.drive.payload,'B7',30),'1')
  result=self.sync.run();self.assertEqual(len(result['conflicts']),1);token=result['conflicts'][0]['token']
  result=self.sync.run({'token':token,'choice':'database'});self.assertFalse(result['conflicts']);self.assertEqual(openpyxl.load_workbook(BytesIO(self.drive.payload)).active['B7'].value,20)
  with self.assertRaises(ValueError):self.sync.run({'token':token,'choice':'excel'})
 def test_colliding_appends_never_mix_two_records(self):
  v,p=self.store.download();self.store.upload(change(p,'A8','Dashboard record'),v);self.drive.upload(change(self.drive.payload,'B8',999),'1')
  self.assertEqual(len(self.sync.run()['conflicts']),1)
 def test_remote_failure_keeps_local_data_and_reports_error(self):
  def fail():raise DriveSyncError('Drive offline')
  self.drive.download=fail;result=self.sync.run();self.assertEqual(result['error'],'Drive offline');self.assertEqual(self.store.download()[0],'1')
 def test_remote_deletion_is_imported(self):
  self.drive.upload(change(change(self.drive.payload,'A7',None),'B7',None),'1');self.sync.run();b=openpyxl.load_workbook(BytesIO(self.store.download()[1]));self.assertIsNone(b.active['A7'].value)
