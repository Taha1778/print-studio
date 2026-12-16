"""Stable customer/order identities alongside the workbook compatibility tables."""
import json
import re
import sqlite3
import time


class CustomerStore:
    def __init__(self, path):
        self.path = str(path)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    identity_key TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER NOT NULL REFERENCES customers(id),
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft', created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS orders_customer ON orders(customer_id);
                CREATE TABLE IF NOT EXISTS customer_accounts (
                    platform TEXT NOT NULL, account_id TEXT NOT NULL,
                    customer_id INTEGER NOT NULL REFERENCES customers(id),
                    PRIMARY KEY(platform,account_id));
                CREATE TABLE IF NOT EXISTS order_events (
                    id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
                    status TEXT NOT NULL, at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS order_references (
                    kind TEXT NOT NULL, reference TEXT NOT NULL,
                    order_id INTEGER NOT NULL REFERENCES orders(id),
                    PRIMARY KEY(kind,reference));
            ''')
            if 'confirmation' not in {r[1] for r in db.execute('PRAGMA table_info(orders)')}:
                db.execute("ALTER TABLE orders ADD COLUMN confirmation TEXT NOT NULL DEFAULT 'pending'")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    @staticmethod
    def ensure_customer(db, key, name):
        db.execute('INSERT OR IGNORE INTO customers(identity_key,name,created) VALUES (?,?,?)',
                   (key, name, time.time()))
        return db.execute('SELECT id FROM customers WHERE identity_key=?', (key,)).fetchone()[0]

    def messaging_customer(self, platform, external_id):
        with self.connect() as db:
            row = db.execute('SELECT customer_id FROM customer_accounts WHERE platform=? AND account_id=?',
                             (platform,external_id)).fetchone()
            if row: return row[0]
            customer = self.ensure_customer(db, f'{platform}:{external_id}', f'{platform} {external_id}')
            db.execute('INSERT INTO customer_accounts VALUES (?,?,?)',(platform,external_id,customer))
            return customer

    def action(self, payload):
        action = payload.get('action')
        if action == 'create_order':
            return self.create_order(int(payload['customer_id']),payload['description'])
        with self.connect() as db:
            if action == 'create_customer':
                name = payload.get('name','').strip()
                if not name or len(name)>200: raise ValueError('Enter a customer name under 200 characters.')
                import uuid
                return {'id':self.ensure_customer(db,'manual:'+uuid.uuid4().hex,name)}
            if action == 'link_account':
                customer = int(payload['customer_id'])
                account = str(payload['account_id'])
                if not account.isdigit(): raise ValueError('Use the numeric Instagram account ID from the inbox.')
                if not db.execute('SELECT 1 FROM customers WHERE id=?',(customer,)).fetchone():
                    raise ValueError('Customer was not found.')
                # Explicit owner action: accounts can be moved without merging unrelated orders.
                db.execute("INSERT INTO customer_accounts VALUES ('instagram',?,?) ON CONFLICT(platform,account_id) DO UPDATE SET customer_id=excluded.customer_id",(account,customer))
                return {'ok':True}
            if action == 'order_status':
                status = payload.get('status')
                if status not in {'new','preparing','printing','finishing','ready','out_for_shipment','delivered','cancelled'}:
                    raise ValueError('Choose a valid order stage.')
                order = int(payload['order_id'])
                if not db.execute('SELECT 1 FROM orders WHERE id=?',(order,)).fetchone(): raise ValueError('Order was not found.')
                db.execute('UPDATE orders SET status=? WHERE id=?',(status,order))
                db.execute('INSERT INTO order_events(order_id,status,at) VALUES (?,?,?)',(order,status,time.time()))
                return {'ok':True}
            if action == 'order_confirmation':
                confirmation = payload.get('confirmation')
                if confirmation not in {'pending','confirmed','cancelled'}:
                    raise ValueError('Choose pending, confirmed, or cancelled.')
                order = int(payload['order_id'])
                if not db.execute('SELECT 1 FROM orders WHERE id=?',(order,)).fetchone():
                    raise ValueError('Order was not found.')
                db.execute('UPDATE orders SET confirmation=? WHERE id=?',(confirmation,order))
                db.execute('INSERT INTO order_events(order_id,status,at) VALUES (?,?,?)',
                           (order,'confirmation: '+confirmation,time.time()))
                return {'ok':True}
            raise ValueError('Unknown customer action.')

    def create_order(self, customer_id, description):
        if not isinstance(description, str) or not description.strip() or len(description) > 2000:
            raise ValueError('Enter an order description under 2000 characters.')
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM customers WHERE id=?', (customer_id,)).fetchone():
                raise ValueError('Customer was not found.')
            cursor = db.execute("INSERT INTO orders(customer_id,description,status,created) VALUES (?,?,'new',?)",
                                (customer_id, description.strip(), time.time()))
            db.execute("INSERT INTO order_events(order_id,status,at) VALUES (?,'new',?)",(cursor.lastrowid,time.time()))
            return {'id': cursor.lastrowid, 'order_code':f'ORD-{cursor.lastrowid:06d}', 'customer_id':customer_id}

    def snapshot(self, customer_id=None):
        with self.connect() as db:
            customers = [dict(r) for r in db.execute('SELECT id,name,created FROM customers ORDER BY id')]
            orders = [dict(r) for r in db.execute('SELECT * FROM orders' +
                      (' WHERE customer_id=?' if customer_id is not None else '') + ' ORDER BY id DESC',
                      (customer_id,) if customer_id is not None else ())]
            for c in customers:
                c['customer_code'] = f"CUS-{c['id']:06d}"
                c['accounts'] = [dict(r) for r in db.execute('SELECT platform,account_id FROM customer_accounts WHERE customer_id=?',(c['id'],))]
            for order in orders:
                order['order_code'] = f"ORD-{order['id']:06d}"
                order['references'] = [dict(r) for r in db.execute(
                    'SELECT kind,reference FROM order_references WHERE order_id=?', (order['id'],))]
                order['events'] = [dict(r) for r in db.execute('SELECT status,at FROM order_events WHERE order_id=? ORDER BY id',(order['id'],))]
            return {'customers':customers, 'orders':orders}

    @staticmethod
    def sync_workbook(db):
        """Idempotently import distinct invoice/job references, never each line item.

        Names group ledger rows only. Instagram identities are never matched by name.
        Conflicting reference ownership is skipped rather than silently reassigned.
        """
        rows = {}
        for sheet, coordinate, encoded in db.execute(
                "SELECT sheet,coordinate,value FROM cells WHERE sheet IN ('Sales','Job Costing')"):
            match = re.fullmatch(r'([A-Z]+)(\d+)', coordinate)
            if not match or int(match[2]) <= 6: continue
            value = json.loads(encoded).get('value')
            if value is None or str(value).startswith('='): continue
            rows.setdefault((sheet,int(match[2])), {})[match[1]] = str(value).strip()
        imported, conflicts = 0, 0
        for (sheet,_), row in sorted(rows.items()):
            if sheet == 'Sales':
                invoice, job, name, description = row.get('A'),row.get('E'),row.get('D'),row.get('F','')
            else:
                job, invoice, name, description = row.get('A'),row.get('B'),row.get('C'),row.get('D','')
            refs = [(kind,ref) for kind,ref in (('invoice',invoice),('job',job)) if ref]
            if not name or not refs: continue
            customer = CustomerStore.ensure_customer(db, 'ledger:'+name.casefold(), name)
            existing = {r[0] for kind,ref in refs for r in db.execute(
                'SELECT order_id FROM order_references WHERE kind=? AND reference=?',(kind,ref))}
            if len(existing) > 1:
                conflicts += 1; continue
            if existing:
                order = next(iter(existing))
                if db.execute('SELECT customer_id FROM orders WHERE id=?',(order,)).fetchone()[0] != customer:
                    conflicts += 1; continue
            else:
                order = db.execute("INSERT INTO orders(customer_id,description,status,created) VALUES (?,?,'imported',?)",
                                   (customer,description,time.time())).lastrowid
                imported += 1
            for kind,ref in refs:
                db.execute('INSERT OR IGNORE INTO order_references VALUES (?,?,?)',(kind,ref,order))
        return {'imported':imported,'conflicts':conflicts}

    def import_workbook(self):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='cells'").fetchone()
            return self.sync_workbook(db) if exists else {'imported':0,'conflicts':0}
