"""One-time guarded import of the configured source workbook into SQLite."""
import os
from io import BytesIO
from pathlib import Path
import openpyxl
from dotenv import load_dotenv
from drive_workbook import DriveWorkbook, DriveSyncError
from sqlite_workbook import SQLiteWorkbook, records

EXPECTED_SOURCE_ID='1vlU4iBgWKXVTv1hcKXSkKNg7DBWGtJ9D'
ROOT=Path(__file__).resolve().parent
load_dotenv(ROOT.parent/'.env')
source_id=os.getenv('STUDIO_DRIVE_FILE_ID','').strip()
if source_id!=EXPECTED_SOURCE_ID:
    raise SystemExit('Import refused: configured Drive workbook is not the approved accounting source.')
path=Path(os.getenv('STUDIO_DATABASE_PATH','/app/data/studio.sqlite3'))
if path.exists():
    raise SystemExit('Import refused: the destination database already exists.')
source=DriveWorkbook.from_env()
_,payload=source.download()
book=openpyxl.load_workbook(BytesIO(payload))
expected=records(book)
store=SQLiteWorkbook.initialize(path,payload,source_id)
_,roundtrip=store.download()
actual=records(openpyxl.load_workbook(BytesIO(roundtrip)))
if expected!=actual:
    path.unlink(missing_ok=True)
    raise DriveSyncError('Imported records did not verify; database removed.')
with store.connect() as db:
    count=db.execute('SELECT count(*) FROM cells').fetchone()[0]
    version=db.execute('SELECT version FROM workbook').fetchone()[0]
print(f'Imported and verified {count} populated workbook cells from the approved source; database version {version}.')
print('Only sheet names and cell count are reported; customer and transaction values are not printed.')
