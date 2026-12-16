import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
from customer_store import CustomerStore

class CustomerStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'studio.sqlite3'
        self.store=CustomerStore(self.path)
    def test_customer_identity_and_orders_survive_restart(self):
        customer=self.store.messaging_customer('instagram','100')
        first=self.store.create_order(customer,'Model A')
        second=self.store.create_order(customer,'Model B')
        restarted=CustomerStore(self.path)
        self.assertEqual(restarted.messaging_customer('instagram','100'),customer)
        self.assertNotEqual(first['id'],second['id'])
        self.assertEqual(len(restarted.snapshot(customer)['orders']),2)
        self.assertNotEqual(restarted.messaging_customer('instagram','200'),customer)
    def test_migration_groups_invoice_lines_and_linked_jobs(self):
        with self.store.connect() as db:
            db.execute('CREATE TABLE cells(sheet TEXT,coordinate TEXT,value TEXT)')
            for sheet,row,fields in [('Sales',7,{'A':'INV1','D':'Alice','E':'JOB1','F':'Print A'}),('Sales',8,{'A':'INV1','D':'Alice','E':'JOB2','F':'Print B'}),('Sales',9,{'A':'INV2','D':'Alice','F':'Another order'}),('Job Costing',7,{'A':'JOB1','B':'INV1','C':'Alice','D':'Print A'})]:
                for col,value in fields.items():db.execute('INSERT INTO cells VALUES (?,?,?)',(sheet,f'{col}{row}',json.dumps({'value':value})))
        self.store.import_workbook()
        before=self.store.snapshot()
        self.store.import_workbook()
        self.assertEqual(self.store.snapshot(),before)
        self.assertEqual(len(before['customers']),1)
        self.assertEqual(len(before['orders']),2)
        self.assertEqual(sum(len(o['references']) for o in before['orders']),4)
    def test_explicit_account_link_uses_existing_customer(self):
        customer=self.store.action({'action':'create_customer','name':'Alice'})['id']
        self.store.action({'action':'link_account','customer_id':customer,'account_id':'100'})
        self.assertEqual(self.store.messaging_customer('instagram','100'),customer)
    def test_order_stage_history_and_validation(self):
        customer=self.store.messaging_customer('instagram','100')
        order=self.store.create_order(customer,'Model A')['id']
        self.store.action({'action':'order_status','order_id':order,'status':'printing'})
        result=self.store.snapshot()['orders'][0]
        self.assertEqual(result['status'],'printing')
        self.assertEqual([e['status'] for e in result['events']],['new','printing'])
        with self.assertRaises(ValueError):self.store.action({'action':'order_status','order_id':order,'status':'arbitrary'})
        with self.assertRaises(ValueError):self.store.create_order(999,'Missing customer')

    def test_confirmation_is_explicit_and_separate_from_production(self):
        customer=self.store.messaging_customer('instagram','100')
        order=self.store.create_order(customer,'Model A')['id']
        self.store.action({'action':'order_status','order_id':order,'status':'printing'})
        self.assertEqual(self.store.snapshot()['orders'][0]['confirmation'],'pending')
        self.store.action({'action':'order_confirmation','order_id':order,'confirmation':'confirmed'})
        saved=CustomerStore(self.path).snapshot()['orders'][0]
        self.assertEqual(saved['confirmation'],'confirmed')
        self.assertEqual(saved['status'],'printing')
