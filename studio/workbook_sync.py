"""Conservative three-way row merge between SQLite records and the Drive workbook."""
import datetime as dt
import hashlib
import json
import threading
from io import BytesIO
import openpyxl
from sqlite_workbook import records, decode
from drive_workbook import DriveSyncError
from native_sheets import cell_value


def rows(book):
    result = {}
    for (sheet, coordinate), value in records(book).items():
        row = book[sheet][coordinate].row
        result.setdefault((sheet, row), {})[coordinate] = value
    return result


def layout(book):
    def header(sheet, row):
        values = [cell_value(c) for c in sheet[row]]
        while values and values[-1] is None:
            values.pop()
        return values
    return {
        'sheets': book.sheetnames,
        'headers': {s.title: [header(s,r) for r in (6,24)] for s in book},
        'names': {n: v.attr_text for n,v in book.defined_names.items()},
        'merged': {s.title: sorted(str(r) for r in s.merged_cells.ranges) for s in book},
    }


def merge_rows(base, local, remote, decisions=None):
    decisions = decisions or {}
    merged, conflicts = {}, []
    for key in sorted(base.keys() | local.keys() | remote.keys()):
        b, l, r = base.get(key, {}), local.get(key, {}), remote.get(key, {})
        if l == r: merged[key] = l
        elif l == b: merged[key] = r
        elif r == b: merged[key] = l
        else:
            token = hashlib.sha256(json.dumps([key,b,l,r],sort_keys=True,default=str).encode()).hexdigest()
            choice = decisions.get(token)
            if choice in ('database','excel'):
                merged[key] = l if choice == 'database' else r
            else:
                conflicts.append({'token':token,'sheet':key[0],'row':key[1],
                                  'database':l,'excel':r})
    return merged, conflicts


class WorkbookSync:
    def __init__(self, store, drive, write_lock):
        self.store, self.drive, self.write_lock = store, drive, write_lock
        self.run_lock = threading.Lock()
        self.settled = None  # (database, Drive) versions already known to match.
        with store.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS sync_state(id INTEGER PRIMARY KEY CHECK(id=1), baseline BLOB NOT NULL,
                    last_sync TEXT, error TEXT, conflicts TEXT NOT NULL DEFAULT '[]', decisions TEXT NOT NULL DEFAULT '{}');
            ''')
            if not db.execute('SELECT 1 FROM sync_state').fetchone():
                template = db.execute('SELECT template FROM workbook WHERE id=1').fetchone()[0]
                db.execute('INSERT INTO sync_state(id,baseline) VALUES(1,?)',(template,))

    def status(self):
        with self.store.connect() as db:
            last,error,conflicts = db.execute('SELECT last_sync,error,conflicts FROM sync_state WHERE id=1').fetchone()
        return {'enabled':True,'intervalSeconds':60,'lastSync':last,'error':error,'conflicts':json.loads(conflicts)}

    def _display_conflicts(self, conflicts, book):
        result=[]
        for conflict in conflicts:
            sheet=book[conflict['sheet']]
            header=24 if sheet.title=='Filament Inventory' and conflict['row']>24 else 6
            def display(row):
                return {str(sheet.cell(header,sheet[coordinate].column).value or coordinate):decode(value[0])
                        for coordinate,value in row.items() if value[1]!='f'}
            result.append({**conflict,'database':display(conflict['database']),'excel':display(conflict['excel'])})
        return result

    def _unchanged(self):
        """Compare versions only. Runs without the write lock, so a slow Drive never blocks a save."""
        if self.settled is None:
            return False
        with self.store.connect() as db:
            version = str(db.execute('SELECT version FROM workbook WHERE id=1').fetchone()[0])
        # DriveWorkbook.download() is a metadata request while its version is unchanged.
        return version == self.settled[0] and str(self.drive.download()[0]) == self.settled[1]

    def run(self, resolution=None):
        with self.run_lock:
            if resolution is None:
                try:
                    if self._unchanged():
                        with self.store.connect() as db:
                            db.execute('UPDATE sync_state SET last_sync=? WHERE id=1',
                                       (dt.datetime.now(dt.timezone.utc).isoformat(),))
                        return self.status()
                except Exception:
                    pass  # The full merge below repeats the request and records any error.
            self.settled = None
            return self._merge(resolution)

    def _merge(self, resolution):
        # Shared lock prevents dashboard writes while the merge and its acknowledgements commit.
        with self.write_lock, self.store.lock:
            try:
                with self.store.connect() as db:
                    baseline, decisions = db.execute('SELECT baseline,decisions FROM sync_state WHERE id=1').fetchone()
                decisions=json.loads(decisions)
                local_version, local_payload=self.store.download()
                remote_version, remote_payload=self.drive.download()
                base=openpyxl.load_workbook(BytesIO(baseline))
                local=openpyxl.load_workbook(BytesIO(local_payload))
                remote=openpyxl.load_workbook(BytesIO(remote_payload))
                bl,ll,rl=layout(base),layout(local),layout(remote)
                local_records,remote_records=records(local),records(remote)
                if ll!=bl and rl!=bl and ll!=rl:
                    raise DriveSyncError('Spreadsheet layout changed on both sides. Export the database and reconcile table layouts before syncing.')
                if local.sheetnames!=remote.sheetnames:
                    raise DriveSyncError('Spreadsheet sheet names changed. Restore the original sheet names before syncing.')
                merged,conflicts=merge_rows(rows(base),rows(local),rows(remote),decisions)
                if resolution:
                    token=resolution.get('token');choice=resolution.get('choice')
                    if choice not in ('database','excel') or token not in {c['token'] for c in conflicts}:
                        raise ValueError('This conflict changed or was already resolved. Refresh its latest versions.')
                    decisions[token]=choice
                    merged,conflicts=merge_rows(rows(base),rows(local),rows(remote),decisions)
                if conflicts:
                    display=self._display_conflicts(conflicts,local)
                    with self.store.connect() as db:
                        db.execute('UPDATE sync_state SET conflicts=?,decisions=?,error=NULL WHERE id=1',
                                   (json.dumps(display,default=str),json.dumps(decisions)))
                    return self.status()
                # Prefer Excel's formatting; preserve database structural updates such as SKU registration.
                chosen=local if ll!=bl and rl==bl else remote
                for sheet in chosen:
                    for row in sheet:
                        for cell in row:
                            if cell.value is not None:cell.value=None
                for (sheet,_),values in merged.items():
                    for coordinate,(value,kind) in values.items():
                        chosen[sheet][coordinate].value=decode(value)
                        chosen[sheet][coordinate].data_type=kind
                output=BytesIO();chosen.save(output);payload=output.getvalue()
                desired=records(chosen)
                if desired == remote_records and layout(chosen) == rl:
                    payload = remote_payload  # Preserve Google-calculated formula caches.
                # Record database changes first. A failed Drive write is safe to retry against the old baseline.
                local_changed=desired!=local_records or layout(chosen)!=ll
                remote_changed=desired!=remote_records or layout(chosen)!=rl
                if local_changed:
                    self.store.upload(payload,local_version)
                if remote_changed:
                    self.drive.upload(payload,remote_version)
                if getattr(self.drive, "mime_type", None) == "application/vnd.google-apps.spreadsheet":
                    _, calculated = self.drive.download()
                    self.store.refresh_export_cache(calculated, self.store.download()[0])
                with self.store.connect() as db:
                    db.execute("UPDATE sync_state SET baseline=?,last_sync=?,error=NULL,conflicts='[]',decisions='{}' WHERE id=1",
                               (payload,dt.datetime.now(dt.timezone.utc).isoformat()))
                if not local_changed and not remote_changed:
                    self.settled=(str(local_version),str(remote_version))
                return self.status()
            except ValueError:
                raise
            except Exception as exc:
                # Store a safe summary, never credentials or provider response bodies.
                message=str(exc) if isinstance(exc,DriveSyncError) else 'Sync failed; records remain saved in the database. Retry later.'
                with self.store.connect() as db:db.execute('UPDATE sync_state SET error=? WHERE id=1',(message,))
                return self.status()

    def start(self):
        def loop():
            while True:
                try:self.run()
                except Exception:
                    pass  # Keep the worker alive; run() persists operational errors for the UI.
                threading.Event().wait(60)
        threading.Thread(target=loop,name='excel-sync',daemon=True).start()
