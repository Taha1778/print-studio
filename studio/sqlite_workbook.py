"""SQLite records with a workbook compatibility layer and in-memory Excel exports."""
import datetime as dt
import json
import sqlite3
import threading
from io import BytesIO
from pathlib import Path
import openpyxl
from drive_workbook import DriveSyncError
from customer_store import CustomerStore
from native_sheets import cell_value


def encode(value):
    if isinstance(value, openpyxl.worksheet.formula.ArrayFormula):
        value = value.text
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return json.dumps({'type': type(value).__name__, 'value': value.isoformat()})
    return json.dumps({'type': 'value', 'value': value}, ensure_ascii=False)


def decode(value):
    item = json.loads(value)
    if item['type'] in {'datetime', 'date', 'time'}:
        return getattr(dt, item['type']).fromisoformat(item['value'])
    return item['value']


def records(book):
    return {(sheet.title, cell.coordinate): (encode(cell_value(cell)), cell.data_type)
            for sheet in book for row in sheet for cell in row if cell.value is not None}


class SQLiteWorkbook:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.version = None
        self.cached_bytes = None
        if not self.path.is_file():
            raise DriveSyncError('Database is not initialized. Import the Drive workbook before starting.')
        with self.connect() as db:
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise DriveSyncError('Database integrity check failed.')
        self.backup('startup')
        self.customer_store = CustomerStore(self.path)
        self.customer_store.import_workbook()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    @classmethod
    def initialize(cls, path, payload, source_id):
        path = Path(path)
        if path.exists():
            raise DriveSyncError('Database already exists; import refused to protect existing records.')
        path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.load_workbook(BytesIO(payload))
        cells = records(book)
        with sqlite3.connect(path) as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE workbook(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL,
                    template BLOB NOT NULL, source_id TEXT NOT NULL, imported_at TEXT NOT NULL);
                CREATE TABLE cells(sheet TEXT NOT NULL, coordinate TEXT NOT NULL, value TEXT NOT NULL,
                    data_type TEXT NOT NULL, PRIMARY KEY(sheet,coordinate));
                CREATE TABLE audit(id INTEGER PRIMARY KEY, version INTEGER NOT NULL, changed_at TEXT NOT NULL,
                    sheet TEXT NOT NULL, coordinate TEXT NOT NULL, before_value TEXT, after_value TEXT);
            ''')
            db.execute('INSERT INTO workbook VALUES(1,1,?,?,?)', (payload, source_id, dt.datetime.now(dt.timezone.utc).isoformat()))
            db.executemany('INSERT INTO cells VALUES(?,?,?,?)', [(s,c,v,t) for (s,c),(v,t) in cells.items()])
        path.chmod(0o600)
        return cls(path)

    def download(self):
        with self.lock, self.connect() as db:
            db.execute('BEGIN')
            version, template = db.execute('SELECT version,template FROM workbook WHERE id=1').fetchone()
            if self.version == str(version) and self.cached_bytes is not None:
                return str(version), self.cached_bytes
            # Keep workbook formatting, validation, formulas and defined names. SQL cells are authoritative.
            book = openpyxl.load_workbook(BytesIO(template))
            stored = {(s,c):(v,t) for s,c,v,t in db.execute('SELECT sheet,coordinate,value,data_type FROM cells')}
            current = records(book)
            if stored == current:
                payload = template  # Also preserves any imported Excel formula caches.
            else:
                for (s,c) in current.keys() - stored.keys():
                    book[s][c].value = None
                for (s,c),(v,t) in stored.items():
                    book[s][c].value = decode(v)
                    book[s][c].data_type = t
                stream = BytesIO(); book.save(stream); payload = stream.getvalue()
            self.version, self.cached_bytes = str(version), payload
            return str(version), payload

    def upload(self, payload, expected_version):
        book = openpyxl.load_workbook(BytesIO(payload))
        updated = records(book)
        with self.lock:
            self.backup('before-write')
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                version = db.execute('SELECT version FROM workbook WHERE id=1').fetchone()[0]
                if str(version) != str(expected_version):
                    raise DriveSyncError('Records changed in another session. Refresh and retry; nothing was saved.')
                previous = {(s,c):(v,t) for s,c,v,t in db.execute('SELECT sheet,coordinate,value,data_type FROM cells')}
                timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
                for key in previous.keys() | updated.keys():
                    old, new = previous.get(key), updated.get(key)
                    if old == new: continue
                    db.execute('INSERT INTO audit(version,changed_at,sheet,coordinate,before_value,after_value) VALUES(?,?,?,?,?,?)',
                               (version+1,timestamp,*key,old[0] if old else None,new[0] if new else None))
                    if new is None:
                        db.execute('DELETE FROM cells WHERE sheet=? AND coordinate=?',key)
                    else:
                        db.execute('INSERT OR REPLACE INTO cells VALUES(?,?,?,?)',(*key,*new))
                db.execute('UPDATE workbook SET version=?,template=? WHERE id=1',(version+1,payload))
                CustomerStore.sync_workbook(db)
            self.version, self.cached_bytes = str(version+1), payload

    def refresh_export_cache(self, payload, expected_version):
        """Keep Google's calculated formula caches without creating business edits."""
        updated = records(openpyxl.load_workbook(BytesIO(payload)))
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('SELECT version FROM workbook WHERE id=1').fetchone()[0]
            stored = {(s,c):(v,t) for s,c,v,t in db.execute('SELECT sheet,coordinate,value,data_type FROM cells')}
            if str(version) != str(expected_version) or stored != updated:
                return False
            db.execute('UPDATE workbook SET template=? WHERE id=1', (payload,))
            self.version, self.cached_bytes = str(version), payload
            return True

    def backup(self, reason):
        directory = self.path.parent / 'backups'
        directory.mkdir(mode=0o700, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        target = directory / f'studio-{stamp}-{reason}.sqlite3'
        with self.connect() as source, sqlite3.connect(target) as dest:
            source.backup(dest)
        target.chmod(0o600)
        # Preserve the first migration/startup backup plus the newest 30 snapshots.
        snapshots = sorted(directory.glob('studio-*.sqlite3'))
        for old in snapshots[1:-30]: old.unlink()
