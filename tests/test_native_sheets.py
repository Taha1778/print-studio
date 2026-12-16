"""Native patches preserve cell types, unrelated data, layout and conflict checks."""
import datetime as dt
import json
import threading
import unittest
from io import BytesIO
from unittest.mock import Mock
import openpyxl
from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula
from test_deployment import server
from native_sheets import build_requests
from drive_workbook import DriveWorkbook, DriveSyncError
from sqlite_workbook import records
from workbook_sync import layout


def raw(book):
    out=BytesIO();book.save(out);return out.getvalue()

class NativeSheetsTests(unittest.TestCase):
    def setUp(self):
        self.book=openpyxl.Workbook();self.book.active.title='Stock'
        self.book.active['A1']='Existing';self.book.active['B1']='=1+1'
        self.before=raw(self.book)
        self.metadata={'sheets':[{'properties':{'title':'Stock','sheetId':42,
             'gridProperties':{'rowCount':1000,'columnCount':26}}}], 'namedRanges':[]}

    def test_typed_targeted_changes_and_clear(self):
        s=self.book.active;s['A1']=None;s['C1']='=literal';s['C1'].data_type='s'
        s['D1']=True;s['E1']=12.5;s['F1']='=SUM(E1)';s['G1']=dt.date(2026,1,1)
        req=build_requests(self.before,raw(self.book),self.metadata)
        writes=[r['updateCells'] for r in req if 'updateCells' in r]
        self.assertEqual(len(writes),6)
        self.assertTrue(all(r['fields']=='userEnteredValue' for r in writes))
        by_col={r['start']['columnIndex']:r['rows'][0]['values'][0] for r in writes}
        self.assertEqual(by_col[0],{})
        self.assertEqual(by_col[2],{'userEnteredValue':{'stringValue':'=literal'}})
        self.assertEqual(by_col[3],{'userEnteredValue':{'boolValue':True}})
        self.assertEqual(by_col[4],{'userEnteredValue':{'numberValue':12.5}})
        self.assertEqual(by_col[5],{'userEnteredValue':{'formulaValue':'=SUM(E1)'}})
        self.assertIsInstance(by_col[6]['userEnteredValue']['numberValue'],float)
        self.assertNotIn(1,by_col) # untouched formula remains Google's responsibility

    def test_default_alignment_round_trip_does_not_require_format_writes(self):
        from openpyxl.styles import Alignment
        self.book.active['A1'].alignment=Alignment(vertical=None)
        before=raw(self.book)
        self.book.active['A1']='Changed'
        self.book.active['A1'].alignment=Alignment(vertical='bottom')
        req=build_requests(before,raw(self.book),self.metadata)
        self.assertEqual(len(req),1)
        self.assertIn('updateCells',req[0])

    def test_sku_name_and_copied_row_format(self):
        self.book.active['A1'].font=Font(bold=True)
        self.book.defined_names.add(DefinedName('SkuList',attr_text="'Stock'!$A$1:$A$1"))
        before=raw(self.book)
        self.book.active['A2']='New SKU';self.book.active['A2'].font=Font(bold=True)
        self.book.defined_names['SkuList'].attr_text="'Stock'!$A$1:$A$2"
        self.metadata['namedRanges']=[{'name':'SkuList','namedRangeId':'sku'}]
        req=build_requests(before,raw(self.book),self.metadata)
        self.assertEqual(req[0]['copyPaste']['pasteType'],'PASTE_FORMAT')
        update=req[-1]['updateNamedRange']
        self.assertEqual(update['namedRange']['namedRangeId'],'sku')
        self.assertEqual(update['namedRange']['range']['endRowIndex'],2)

    def test_layout_changes_fail_before_any_writes(self):
        self.book.active.merge_cells('A3:C3')
        with self.assertRaisesRegex(ValueError,'Merged ranges'):
            build_requests(self.before,raw(self.book),self.metadata)

    def test_google_single_cell_array_exports_are_normalized(self):
        original=records(self.book)
        self.book.active['B1']=ArrayFormula(ref='B1',text='=1+1')
        self.assertEqual(records(self.book),original)
        self.assertEqual(build_requests(self.before,raw(self.book),self.metadata),[])
        self.book.active['B1']=ArrayFormula(ref='B1:B2',text='=1+1')
        with self.assertRaisesRegex(ValueError,'Multi-cell'):
            records(self.book)

    def test_header_layout_ignores_google_grid_padding(self):
        self.book.active['A6']='SKU';other=openpyxl.load_workbook(BytesIO(raw(self.book)))
        other.active['Z6']=None
        self.assertEqual(layout(self.book),layout(other))

    def drive(self):
        d=object.__new__(DriveWorkbook);d.lock=threading.RLock();d.file_id='test'
        d.mime_type=d.SHEETS_MIME;d.version='1';d.etag=None;d.cached_bytes=self.before
        d._metadata=Mock(return_value=('1',None))
        d._request=Mock(side_effect=[(json.dumps(self.metadata).encode(),{}),(b'{}',{})])
        return d

    def test_native_upload_batches_cells_and_invalidates_cache(self):
        d=self.drive();self.book.active['A2']='New'
        d.upload(raw(self.book),'1')
        calls=d._request.call_args_list
        self.assertEqual(calls[-1].args[0],'POST')
        self.assertTrue(calls[-1].args[1].endswith(':batchUpdate'))
        self.assertEqual(len(json.loads(calls[-1].kwargs['body'])['requests']),1)
        self.assertIsNone(d.cached_bytes)

    def test_edit_between_preparation_and_write_is_refused(self):
        d=self.drive();d._metadata.side_effect=[('1',None),('2',None)]
        self.book.active['A2']='New'
        with self.assertRaisesRegex(DriveSyncError,'changed before writing'):
            d.upload(raw(self.book),'1')
        self.assertEqual(d._request.call_count,1)

    def test_export_version_change_is_refused(self):
        d=self.drive();d.version=None;d._metadata.side_effect=[('1',None),('2',None)]
        d._request=Mock(return_value=(self.before,{}))
        with self.assertRaisesRegex(DriveSyncError,'changed during export'):d.download()
        self.assertIn('/export?',d._request.call_args.args[1])

    def test_uncertain_write_invalidates_cache(self):
        d=self.drive();self.book.active['A2']='New'
        d._request.side_effect=[(json.dumps(self.metadata).encode(),{}),DriveSyncError('timeout')]
        with self.assertRaises(DriveSyncError):d.upload(raw(self.book),'1')
        self.assertIsNone(d.cached_bytes)
