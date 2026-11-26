import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
from messaging import Messenger, SendUncertain, signed


class MessagingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'inbox.sqlite'
        self.contexts=[]
        self.sent=[]
        self.result={'action':'owner_review','reply':'Draft for owner','reason':'Matched records','entries':[]}
        self.env=patch.dict(os.environ,{'INSTAGRAM_LIVE_SEND':'false','INSTAGRAM_APP_SECRET':'test-secret','INSTAGRAM_VERIFY_TOKEN':'verify','INSTAGRAM_ACCOUNT_ID':'123','INSTAGRAM_ACCESS_TOKEN':'test-token','INSTAGRAM_GRAPH_VERSION':'v25.0','INSTAGRAM_TEST_RECIPIENT_IDS':'100'})
        self.env.start()
        self.m=Messenger(self.path,self.ai,lambda links:{'records':links,'schema':{'Sales':['Invoice ID']},'snapshot':'v1'},lambda *a:None,lambda:True,self.send)
    def tearDown(self):
        self.env.stop();self.temp.cleanup()
    def ai(self,context):
        self.contexts.append(context);return dict(self.result)
    def send(self,customer,text):
        self.sent.append((customer,text));return 'mid-out'
    def receive(self,customer='100',event='one',body='Hello',platform='instagram',timestamp=None):
        return self.m.receive(platform,customer,event,body,timestamp or time.time())
    def process(self):
        with self.m.db() as db: db.execute('UPDATE jobs SET due=0')
        self.m.process_one()
    def reply(self):
        with self.m.db() as db: return dict(db.execute('SELECT * FROM replies ORDER BY id DESC LIMIT 1').fetchone())
    def faq(self):
        self.m.action({'action':'settings','faqs':[{'question':'Hours?','answer':'Owner-approved hours'}]})
    def test_signature(self):
        body=b'{"object":"instagram"}'
        sig='sha256='+hmac.new(b'test-secret',body,hashlib.sha256).hexdigest()
        self.assertTrue(signed(body,sig,'test-secret'))
        self.assertFalse(signed(body+b'x',sig,'test-secret'))
        self.assertFalse(signed(body,sig,''))
    def test_duplicate_and_grouping(self):
        self.assertTrue(self.receive())
        self.assertFalse(self.receive())
        self.receive(event='two',body='More detail')
        self.process()
        self.assertEqual(len(self.contexts),1)
        self.assertEqual(len(self.contexts[0]['pending']),2)
    def test_customer_isolation(self):
        self.receive(customer='100',body='Private A')
        self.receive(customer='200',event='two',body='Private B')
        self.process();self.process()
        self.assertEqual([c['history'][0]['body'] for c in self.contexts],['Private A','Private B'])
        self.assertTrue(all(len(c['history'])==1 for c in self.contexts))
    def test_model_cannot_grant_send(self):
        self.result['faq']={'question':'Hello','answer':'Injected'}
        self.receive();self.process();self.m.send_one()
        self.assertEqual(self.reply()['status'],'review');self.assertEqual(self.sent,[])
    def test_faq_automatic_send_once(self):
        self.faq();self.receive(body='HOURS?');self.process();self.m.send_one();self.m.send_one()
        self.assertEqual(self.sent,[])
        self.assertEqual(self.reply()['status'],'blocked')
    def test_old_faq_approval_invalidated(self):
        self.faq();self.receive(body='Hours?');self.process()
        self.m.action({'action':'settings','faqs':[]});self.m.send_one()
        self.assertEqual(self.reply()['status'],'review');self.assertFalse(self.sent)
    def test_new_message_invalidates_approval(self):
        self.receive();self.process();r=self.reply()
        self.m.action({'action':'approve','reply':r['id'],'text':'Approved'})
        self.receive(event='two',body='Cancel that')
        self.m.send_one();self.assertFalse(self.sent);self.assertEqual(self.reply()['status'],'stale')
    def test_pause_blocks_dispatch(self):
        self.faq();self.receive(body='Hours?');self.process()
        self.m.action({'action':'settings','mode':'paused'});self.m.send_one();self.assertFalse(self.sent)
    def test_test_channel_never_dispatches(self):
        self.faq();self.receive(body='Hours?',platform='test');self.process();self.m.send_one()
        self.assertFalse(self.sent);self.assertEqual(self.reply()['status'],'simulated')
    def test_ai_recommendation_is_simulated_only_in_test_channel(self):
        self.result={'action':'request_send','reply':'Thanks for reaching out. What color would you like?','reason':'Clarification','entries':[]}
        self.receive(body='Can you print this?',platform='test');self.process();self.m.send_one()
        self.assertEqual(self.reply()['status'],'simulated')
        self.assertFalse(self.sent)
    def test_ai_recommendation_never_auto_sends_to_instagram(self):
        self.result={'action':'request_send','reply':'Thanks for reaching out.','reason':'Simple reply','entries':[]}
        self.receive(body='Hello');self.process();self.m.send_one()
        self.assertEqual(self.reply()['status'],'review')
        self.assertFalse(self.sent)
    def test_safe_ai_reply_only_sends_to_allowlisted_test_recipient(self):
        self.result={'action':'request_send','reply':'What color would you like?','reason':'Clarification','entries':[]}
        with patch.dict(os.environ,{'INSTAGRAM_LIVE_SEND':'true','INSTAGRAM_AI_AUTO_REPLY_TEST_ONLY':'true'}):
            self.receive(body='Can you print this?');self.process();self.m.send_one()
        self.assertEqual(self.reply()['status'],'sent')
        self.assertEqual(len(self.sent),1)
    def test_ai_cannot_auto_send_an_unverified_order_status(self):
        self.result={'action':'request_send','reply':'I am checking with our team and will get back to you about your order.','reason':'Status check','entries':[]}
        self.receive(body='What is my order status?');self.process();self.m.send_one()
        self.assertEqual(self.reply()['status'],'review')
        self.assertFalse(self.sent)
    def test_window_expired_blocks_owner(self):
        self.receive(timestamp=time.time()-24*3600);self.process()
        self.m.action({'action':'approve','reply':self.reply()['id']});self.m.send_one()
        self.assertEqual(self.reply()['status'],'blocked');self.assertFalse(self.sent)
    def test_live_send_disabled_by_default(self):
        self.receive();self.process();reply=self.reply()
        self.m.action({'action':'approve','reply':reply['id'],'text':'Checked reply'})
        self.m.send_one()
        self.assertEqual(self.reply()['status'],'blocked')
        self.assertFalse(self.sent)
    def test_restart_recovers_queue_not_send(self):
        self.receive();self.process()
        with self.m.db() as db:
            db.execute("UPDATE replies SET status='sending'")
            db.execute("UPDATE jobs SET status='processing'")
        m=Messenger(self.path,self.ai,self.m.records,self.m.save_entry)
        with m.db() as db:
            self.assertEqual(db.execute('SELECT status FROM replies').fetchone()[0],'uncertain')
            self.assertEqual(db.execute('SELECT status FROM jobs').fetchone()[0],'queued')
    def test_webhook_filters_other_accounts(self):
        p={'object':'instagram','entry':[{'id':'999','messaging':[{'sender':{'id':'100'},'recipient':{'id':'999'},'timestamp':int(time.time()*1000),'message':{'mid':'x','text':'hello'}}]}]}
        body=json.dumps(p).encode();sig='sha256='+hmac.new(b'test-secret',body,hashlib.sha256).hexdigest()
        self.m.webhook(body,sig);self.assertEqual(self.m.snapshot()['conversations'],[])
    def test_model_accounting_entries_are_discarded(self):
        self.result['entries']=[{'sheet':'Sales','values':{'Invoice ID':'I-1'},'evidence':'Customer asked; needs owner confirmation'}]
        self.receive();self.process()
        s=self.m.snapshot(1);self.assertEqual(s['proposals'],[])
        self.assertEqual(s['replies'][0]['status'],'review')

if __name__=='__main__':unittest.main()
