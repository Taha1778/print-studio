"""Durable Instagram inbox. Test conversations never contact Meta or write accounting."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class SendUncertain(Exception):
    pass


def normalize(text):
    return ' '.join(text.strip().casefold().split()).rstrip('?.!؟')


def signed(body, signature, secret):
    return bool(secret) and hmac.compare_digest(
        'sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), signature or '')


class Messenger:
    def __init__(self, path, ai, records, save_entry=None, configured=lambda: False, sender=None):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.ai, self.records, self.save_entry, self.configured = ai, records, save_entry, configured
        self.sender = sender or self.instagram_send
        self.gate = threading.RLock()
        self.stop = threading.Event()
        with self.db() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT OR IGNORE INTO settings VALUES ('mode','"auto"');
            INSERT OR IGNORE INTO settings VALUES ('faqs','[]');
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY, platform TEXT NOT NULL, customer_id TEXT NOT NULL,
                paused INTEGER NOT NULL DEFAULT 0, links TEXT NOT NULL DEFAULT '[]',
                revision INTEGER NOT NULL DEFAULT 0, last_inbound REAL NOT NULL DEFAULT 0,
                UNIQUE(platform,customer_id));
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, conversation INTEGER NOT NULL REFERENCES conversations(id),
                event_id TEXT UNIQUE NOT NULL, direction TEXT NOT NULL, body TEXT NOT NULL,
                timestamp REAL NOT NULL, received REAL NOT NULL, processed INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS jobs (
                conversation INTEGER PRIMARY KEY REFERENCES conversations(id),
                status TEXT NOT NULL, due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS replies (
                id INTEGER PRIMARY KEY, conversation INTEGER NOT NULL REFERENCES conversations(id),
                revision INTEGER NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL,
                reason TEXT NOT NULL, decision TEXT NOT NULL, created REAL NOT NULL,
                approved INTEGER NOT NULL DEFAULT 0, platform_id TEXT, error TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY, reply INTEGER NOT NULL REFERENCES replies(id),
                payload TEXT NOT NULL, snapshot TEXT NOT NULL, evidence TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'review', result TEXT);
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY, at REAL NOT NULL, event TEXT NOT NULL,
                conversation INTEGER, details TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS message_conversation ON messages(conversation,id);
            CREATE INDEX IF NOT EXISTS reply_status ON replies(status);
            ''')
            # A crashed draft may be retried; a crashed send must never be blindly repeated.
            db.execute("UPDATE jobs SET status='queued' WHERE status='processing'")
            db.execute("UPDATE replies SET status='uncertain',error='Server restarted during sending; check Instagram before resolving.' WHERE status='sending'")
        os.chmod(self.path, 0o600)

    @staticmethod
    def verify_token():
        return os.getenv('INSTAGRAM_VERIFY_TOKEN', '')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def setting(self, db, key):
        return json.loads(db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()[0])

    def audit(self, db, event, conversation=None, **details):
        db.execute('INSERT INTO audit(at,event,conversation,details) VALUES (?,?,?,?)',
                   (time.time(), event, conversation, json.dumps(details, ensure_ascii=False)))

    def receive(self, platform, customer, event, body, timestamp, unsupported=False):
        if platform not in {'instagram', 'test'} or not all(isinstance(x, str) and x for x in (customer, event, body)):
            raise ValueError('Invalid inbound message.')
        if platform == 'test' and customer == 'demo':
            customer = 'test:demo'
        if len(body) > 8000 or len(customer) > 200 or len(event) > 300:
            raise ValueError('Message is too large.')
        if platform == 'instagram' and not customer.isdigit():
            raise ValueError('Invalid Instagram-scoped customer ID.')
        if platform == 'test' and len(customer) > 200:
            raise ValueError('Invalid test customer ID.')
        now = time.time()
        if not isinstance(timestamp, (float, int)) or not 0 < timestamp <= now + 60:
            raise ValueError('Invalid message timestamp.')
        with self.gate, self.db() as db:
            if db.execute('SELECT 1 FROM messages WHERE event_id=?', (platform + ':' + event,)).fetchone():
                return False
            db.execute('INSERT OR IGNORE INTO conversations(platform,customer_id) VALUES (?,?)', (platform, customer))
            c = db.execute('SELECT * FROM conversations WHERE platform=? AND customer_id=?', (platform, customer)).fetchone()
            db.execute('INSERT INTO messages(conversation,event_id,direction,body,timestamp,received) VALUES (?,?,?,?,?,?)',
                       (c['id'], platform + ':' + event, 'in', body, timestamp, now))
            db.execute('UPDATE conversations SET revision=revision+1,last_inbound=MAX(last_inbound,?) WHERE id=?', (timestamp, c['id']))
            if unsupported:
                db.execute('UPDATE conversations SET paused=1 WHERE id=?', (c['id'],))
            db.execute("UPDATE replies SET status='stale' WHERE conversation=? AND status IN ('queued','review','failed','blocked')", (c['id'],))
            db.execute("INSERT INTO jobs(conversation,status,due) VALUES (?,'queued',?) ON CONFLICT(conversation) DO UPDATE SET status='queued',due=excluded.due,attempts=0,error=''", (c['id'], now + 3))
            self.audit(db, 'received', c['id'], event_id=event, unsupported=unsupported)
            return True

    def webhook(self, body, signature):
        if not signed(body, signature, os.getenv('INSTAGRAM_APP_SECRET', '')):
            raise PermissionError('Invalid webhook signature.')
        payload = json.loads(body)
        if payload.get('object') != 'instagram':
            return
        account = os.getenv('INSTAGRAM_ACCOUNT_ID', '')
        if not account:
            raise ValueError('Instagram account ID is not configured.')
        for entry in payload.get('entry', []):
            if str(entry.get('id')) != account:
                continue
            for event in entry.get('messaging', []):
                msg = event.get('message', {})
                if msg.get('is_echo'):
                    # A native Instagram reply takes over the conversation.
                    customer = str(event.get('recipient', {}).get('id', ''))
                    with self.gate, self.db() as db:
                        if db.execute('SELECT 1 FROM replies WHERE platform_id=?', (msg.get('mid'),)).fetchone():
                            continue
                        c = db.execute("SELECT id FROM conversations WHERE platform='instagram' AND customer_id=?", (customer,)).fetchone()
                        if c:
                            db.execute('UPDATE conversations SET paused=1,revision=revision+1 WHERE id=?', (c['id'],))
                            self.audit(db, 'native_takeover', c['id'])
                    continue
                if not msg.get('mid') or str(event.get('recipient', {}).get('id')) != account:
                    continue
                text = msg.get('text') or '[Attachment or unsupported message: owner review required]'
                sender = event.get('sender', {}).get('id')
                if not sender:
                    continue
                self.receive('instagram', str(sender), msg['mid'], text[:8000],
                             event.get('timestamp', 0) / 1000, bool(msg.get('attachments')) or len(text) > 8000)

    def snapshot(self, conversation=None):
        with self.db() as db:
            result = {
                'mode': self.setting(db, 'mode'), 'faqs': self.setting(db, 'faqs'),
                'ai_ready': self.configured(),
                'live_sending': os.getenv('INSTAGRAM_LIVE_SEND', 'false').lower() == 'true',
                'ai_test_auto_reply': (os.getenv('INSTAGRAM_AI_AUTO_REPLY_TEST_ONLY', 'false').lower() == 'true' and
                                       os.getenv('INSTAGRAM_LIVE_SEND', 'false').lower() == 'true' and
                                       bool(self.test_recipient_ids())),
                'instagram_configured': all(os.getenv(k) for k in ('INSTAGRAM_APP_SECRET','INSTAGRAM_VERIFY_TOKEN','INSTAGRAM_ACCOUNT_ID','INSTAGRAM_ACCESS_TOKEN','INSTAGRAM_GRAPH_VERSION')),
                'test_recipient_allowlist': bool(self.test_recipient_ids()),
                'conversations': [dict(r) for r in db.execute('''SELECT c.*,j.status AS job_status,j.error AS job_error,
                    (SELECT body FROM messages WHERE conversation=c.id ORDER BY id DESC LIMIT 1) AS preview
                    FROM conversations c LEFT JOIN jobs j ON j.conversation=c.id ORDER BY c.last_inbound DESC''')],
            }
            if conversation is not None:
                c = db.execute('SELECT * FROM conversations WHERE id=?', (conversation,)).fetchone()
                if not c:
                    raise ValueError('Conversation not found.')
                result['conversation'] = dict(c)
                result['messages'] = [dict(r) for r in db.execute('SELECT * FROM messages WHERE conversation=? ORDER BY id', (conversation,))]
                result['replies'] = [dict(r) for r in db.execute('SELECT * FROM replies WHERE conversation=? ORDER BY id DESC LIMIT 100', (conversation,))]
                result['proposals'] = [dict(r) for r in db.execute('SELECT p.* FROM proposals p JOIN replies r ON p.reply=r.id WHERE r.conversation=? ORDER BY r.id DESC', (conversation,))]
                result['audit'] = [dict(r) for r in db.execute('SELECT * FROM audit WHERE conversation=? ORDER BY id DESC LIMIT 100', (conversation,))]
            return result

    def action(self, p):
        action = p.get('action')
        with self.gate, self.db() as db:
            if action == 'settings':
                if 'mode' in p:
                    if p['mode'] not in {'auto','draft','paused'}:
                        raise ValueError('Choose automatic, draft, or paused mode.')
                    db.execute('UPDATE settings SET value=? WHERE key=\'mode\'', (json.dumps(p['mode']),))
                    if p['mode'] != 'auto':
                        db.execute("UPDATE replies SET status='review' WHERE status='queued' AND approved=0")
                if 'faqs' in p:
                    faqs = p['faqs']
                    if not isinstance(faqs, list) or len(faqs) > 100:
                        raise ValueError('Provide up to 100 FAQ entries.')
                    for f in faqs:
                        if not isinstance(f, dict) or set(f) != {'question','answer'} or any(not isinstance(f[k],str) or not f[k].strip() or len(f[k]) > 2000 for k in f):
                            raise ValueError('Each FAQ needs question and answer text.')
                    db.execute("UPDATE settings SET value=? WHERE key='faqs'", (json.dumps(faqs),))
                    db.execute("UPDATE replies SET status='review' WHERE status='queued' AND approved=0")
                self.audit(db, 'settings_changed', mode=p.get('mode'), faqs_changed='faqs' in p)
                return {'ok': True}
            if action in {'pause','link','retry'}:
                cid = int(p['conversation'])
                c = db.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone()
                if not c:
                    raise ValueError('Conversation not found.')
                if action == 'pause':
                    db.execute('UPDATE conversations SET paused=?,revision=revision+1 WHERE id=?', (int(bool(p['paused'])),cid))
                    db.execute("UPDATE replies SET status='stale' WHERE conversation=? AND status IN ('queued','review','blocked','failed')", (cid,))
                elif action == 'link':
                    links = p['links']
                    if not isinstance(links,list) or len(links) > 50:
                        raise ValueError('Invalid order links.')
                    self.records(links)  # Server validates exact sheet, field, ID and uniqueness.
                    db.execute('UPDATE conversations SET links=?,revision=revision+1 WHERE id=?', (json.dumps(links),cid))
                    db.execute("UPDATE replies SET status='stale' WHERE conversation=? AND status IN ('queued','review','blocked','failed')", (cid,))
                if action in {'link','retry'}:
                    db.execute("INSERT INTO jobs(conversation,status,due) VALUES (?,'queued',?) ON CONFLICT(conversation) DO UPDATE SET status='queued',due=excluded.due,attempts=0,error=''", (cid,time.time()))
                self.audit(db, action, cid)
                return {'ok': True}
            if action in {'approve','reject','resolve_sent','resolve_not_sent'}:
                r = db.execute('SELECT * FROM replies WHERE id=?', (int(p['reply']),)).fetchone()
                if not r:
                    raise ValueError('Reply not found.')
                if action.startswith('resolve_'):
                    if r['status'] != 'uncertain':
                        raise ValueError('Only uncertain sends can be reconciled.')
                    status = 'sent' if action == 'resolve_sent' else 'rejected'
                    db.execute('UPDATE replies SET status=?,error=? WHERE id=?', (status,'Delivery checked by owner',r['id']))
                    if status == 'sent':
                        self.record_outbound(db, r)
                else:
                    if r['status'] not in {'review','blocked','failed','queued'}:
                        raise ValueError('This reply is no longer available for approval.')
                    if action == 'approve':
                        c = db.execute('SELECT * FROM conversations WHERE id=?', (r['conversation'],)).fetchone()
                        if c['revision'] != r['revision']:
                            raise ValueError('New context arrived. Generate a fresh reply.')
                        text = p.get('text',r['text'])
                        if not isinstance(text,str) or not text.strip() or len(text)>2000:
                            raise ValueError('Reply must contain 1–2,000 characters.')
                        db.execute("UPDATE replies SET text=?,status='queued',approved=1,error='' WHERE id=?", (text,r['id']))
                    else:
                        db.execute("UPDATE replies SET status='rejected' WHERE id=?", (r['id'],))
                self.audit(db, action, r['conversation'], reply=r['id'], text_edited=p.get('text',r['text']) != r['text'])
                return {'ok': True}
            if action == 'test':
                if not isinstance(p.get('text'),str) or not p['text'].strip():
                    raise ValueError('Enter a test message.')
                customer = str(p.get('customer','demo'))
                self.receive('test',customer,str(uuid.uuid4()),p['text'],time.time())
                return {'ok':True}
            raise ValueError('Unknown messaging action.')

    def decision(self, context, faqs):
        # An LLM cannot authorize arbitrary wording. Exact owner-approved FAQs are rendered here.
        pending = context['pending']
        if sum(len(m['body']) for m in pending) > 16000 or len(pending) > 40:
            return {'action':'owner_review','reply':'','reason':'Long message burst requires owner review.','entries':[]}
        questions = {normalize(m['body']) for m in pending}
        if len(questions) == 1:
            for f in faqs:
                if normalize(f['question']) in questions:
                    return {'action':'request_send','reply':f['answer'],'reason':'Exact owner-approved FAQ match','faq':f,'entries':[]}
        if not self.configured():
            return {'action':'owner_review','reply':'','reason':'AI sign-in is required. Write a reply here or connect Antigravity.','entries':[]}
        result = self.ai(context)
        if not isinstance(result,dict) or result.get('action') not in {'request_send','owner_review','no_reply'}:
            raise ValueError('AI returned an invalid action.')
        reply = result.get('reply','')
        if not isinstance(reply,str) or len(reply)>2000 or not isinstance(result.get('reason',''),str):
            raise ValueError('AI returned an invalid reply.')
        # The model can recommend a reply, but server policy decides where it may run.
        result.pop('faq',None)
        if result['action'] == 'request_send' and not self.safe_ai_reply(reply):
            result['action'] = 'owner_review'
            result['reason'] = 'Reply was not a simple, grounded clarification; owner review required.'
        if not isinstance(result.get('entries',[]),list) or len(result.get('entries',[])) > 5:
            raise ValueError('AI returned invalid accounting entries.')
        return result

    @staticmethod
    def safe_ai_reply(reply):
        """Only allow a question that asks for missing facts; no claims or promises."""
        text = reply.casefold()
        risky = re.compile(r'\b(check(?:ing)? with|look(?:ing)? into|confirm(?:ed|ing)?|will get back|update shortly|order (?:is|has been)|payment (?:is|was|received)|refund|shipped|dispatched|delivered|ready by|available now)\b')
        return '?' in reply and not risky.search(text) and not re.search(r'(?:\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|(?:egp|usd|\$|£)\s?\d)', text)

    def ai_test_recipient(self, customer):
        return (os.getenv('INSTAGRAM_AI_AUTO_REPLY_TEST_ONLY','false').lower() == 'true' and
                customer in self.test_recipient_ids())

    def process_one(self):
        with self.gate, self.db() as db:
            if self.setting(db,'mode') == 'paused':
                return False
            job = db.execute("SELECT j.*,c.* FROM jobs j JOIN conversations c ON c.id=j.conversation WHERE j.status='queued' AND j.due<=? AND c.paused=0 ORDER BY j.due LIMIT 1", (time.time(),)).fetchone()
            if not job:
                return False
            cid, revision = job['conversation'], job['revision']
            db.execute("UPDATE jobs SET status='processing',attempts=attempts+1 WHERE conversation=?", (cid,))
            history = [dict(r) for r in db.execute('SELECT id,direction,body,timestamp FROM messages WHERE conversation=? ORDER BY id DESC LIMIT 40', (cid,))][::-1]
            pending = [dict(r) for r in db.execute("SELECT id,body FROM messages WHERE conversation=? AND direction='in' AND processed=0 ORDER BY id", (cid,))]
            if not pending:
                pending = [m for m in history if m['direction']=='in'][-1:]
            faqs = self.setting(db,'faqs')
        try:
            records = self.records(json.loads(job['links']))
            context = {'history':history,'pending':pending,'records':records['records'], 'schema':records['schema'], 'approved_faqs':faqs}
            result = self.decision(context, faqs)
            # Entries from the model are intentionally discarded for messaging.
            with self.gate, self.db() as db:
                c = db.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone()
                if c['revision'] != revision:
                    db.execute("UPDATE jobs SET status='queued',due=? WHERE conversation=?", (time.time()+3,cid))
                    return True
                test_auto = (job['platform'] == 'test' and result['action'] == 'request_send')
                allowlisted_ai_auto = (job['platform'] == 'instagram' and
                                       result['action'] == 'request_send' and
                                       self.ai_test_recipient(job['customer_id']))
                faq_auto = bool(result.get('faq'))
                status = ('no_reply' if result['action']=='no_reply' else
                          'queued' if (test_auto or allowlisted_ai_auto or faq_auto) and self.setting(db,'mode')=='auto' and not c['paused'] else 'review')
                db.execute("UPDATE replies SET status='stale' WHERE conversation=? AND status IN ('review','queued','blocked','failed')", (cid,))
                cursor = db.execute('INSERT INTO replies(conversation,revision,text,status,reason,decision,created) VALUES (?,?,?,?,?,?,?)', (cid,revision,result.get('reply',''),status,result.get('reason','')[:1000],json.dumps(result),time.time()))
                db.execute('UPDATE messages SET processed=1 WHERE conversation=?', (cid,))
                db.execute("UPDATE jobs SET status='done',error='' WHERE conversation=?", (cid,))
                self.audit(db, 'drafted', cid, reply=cursor.lastrowid,status=status)
        except Exception:
            with self.db() as db:
                # Do not log model output, customer content, secrets, or subprocess stderr.
                db.execute("UPDATE jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,due=?,error=? WHERE conversation=? AND status='processing'", (time.time()+30,'Draft failed. Check AI sign-in and workbook availability; retry from this inbox.',cid))
                self.audit(db, 'draft_failed', cid)
        return True

    def record_outbound(self, db, r):
        db.execute("INSERT OR IGNORE INTO messages(conversation,event_id,direction,body,timestamp,received,processed) VALUES (?,?,'out',?,?,?,1)", (r['conversation'],'out:'+str(r['id']),r['text'],time.time(),time.time()))

    def send_one(self):
        with self.gate, self.db() as db:
            r = db.execute("SELECT r.* FROM replies r JOIN conversations c ON c.id=r.conversation WHERE r.status='queued' AND c.paused=0 ORDER BY r.id LIMIT 1").fetchone()
            if not r:
                return False
            c = db.execute('SELECT * FROM conversations WHERE id=?', (r['conversation'],)).fetchone()
            mode = self.setting(db,'mode')
            if c['revision'] != r['revision']:
                db.execute("UPDATE replies SET status='stale' WHERE id=?", (r['id'],))
                return True
            if mode == 'paused' or c['paused']:
                return False
            decision = json.loads(r['decision'])
            test_recommendation = c['platform'] == 'test' and decision.get('action') == 'request_send'
            allowlisted_ai_recommendation = (c['platform'] == 'instagram' and
                                             decision.get('action') == 'request_send' and
                                             self.ai_test_recipient(c['customer_id']))
            faq_recommendation = (decision.get('faq') in self.setting(db,'faqs') and
                                  r['text'] == decision.get('faq',{}).get('answer'))
            if not r['approved'] and (mode!='auto' or not (test_recommendation or allowlisted_ai_recommendation or faq_recommendation)):
                db.execute("UPDATE replies SET status='review' WHERE id=?", (r['id'],))
                return True
            blocked = ''
            if c['platform']=='test':
                db.execute("UPDATE replies SET status='simulated',error='Test conversation: nothing was sent externally.' WHERE id=?", (r['id'],))
                self.record_outbound(db,r)
                self.audit(db,'simulated_send',c['id'],reply=r['id'])
                return True
            if os.getenv('INSTAGRAM_LIVE_SEND','false').lower()!='true':
                blocked = 'Live sending is disabled in .env.'
            elif not all(os.getenv(k) for k in ('INSTAGRAM_ACCESS_TOKEN','INSTAGRAM_ACCOUNT_ID','INSTAGRAM_GRAPH_VERSION')):
                blocked = 'Instagram credentials are missing.'
            elif os.getenv('INSTAGRAM_LIVE_SEND','false').lower() == 'true' and c['customer_id'] not in self.test_recipient_ids():
                blocked = 'Recipient is not in the configured Instagram test allowlist.'
            elif time.time()-c['last_inbound'] >= 23*3600:
                blocked = 'Reply window expired. Respond through Instagram.'
            elif db.execute("SELECT 1 FROM replies WHERE conversation=? AND status='uncertain'", (c['id'],)).fetchone():
                blocked = 'Resolve the previous uncertain delivery first.'
            elif db.execute("SELECT COUNT(*) FROM replies WHERE conversation=? AND status='sent' AND created>?", (c['id'],time.time()-3600)).fetchone()[0] >= 20:
                blocked = 'Hourly customer reply limit reached.'
            if blocked:
                db.execute("UPDATE replies SET status='blocked',error=? WHERE id=?", (blocked,r['id']))
                return True
            db.execute("UPDATE replies SET status='sending' WHERE id=?", (r['id'],))
            self.audit(db,'send_started',c['id'],reply=r['id'])
        # Commit intent before network I/O. Recheck pause/revision while holding the gate.
        with self.gate:
            with self.db() as db:
                current = db.execute('SELECT * FROM conversations WHERE id=?', (c['id'],)).fetchone()
                if current['paused'] or self.setting(db,'mode')=='paused' or current['revision']!=r['revision']:
                    db.execute("UPDATE replies SET status='stale' WHERE id=?", (r['id'],))
                    return True
            try:
                mid = self.sender(c['customer_id'],r['text'])
                status, error = 'sent',''
            except SendUncertain:
                mid, status, error = None,'uncertain','Delivery is uncertain. Check Instagram, then mark delivered or not delivered. No automatic retry.'
            except Exception:
                mid, status, error = None,'failed','Platform rejected the send. Check credentials and permissions before approving again.'
            with self.db() as db:
                db.execute('UPDATE replies SET status=?,platform_id=?,error=? WHERE id=?', (status,mid,error,r['id']))
                if status=='sent':
                    self.record_outbound(db,r)
                self.audit(db,'send_'+status,c['id'],reply=r['id'])
        return True

    @staticmethod
    def test_recipient_ids():
        return {part.strip() for part in os.getenv('INSTAGRAM_TEST_RECIPIENT_IDS','').split(',') if part.strip()}

    def instagram_send(self, customer, text):
        allowed = self.test_recipient_ids()
        if not allowed or customer not in allowed:
            raise ValueError('Recipient is not in the Instagram test allowlist.')
        account,version = os.getenv('INSTAGRAM_ACCOUNT_ID',''), os.getenv('INSTAGRAM_GRAPH_VERSION','')
        if not account.isdigit() or not customer.isdigit() or not re.fullmatch(r'v\d+\.\d+',version):
            raise ValueError('Invalid Instagram configuration.')
        data = json.dumps({'recipient':{'id':customer},'message':{'text':text}}).encode()
        request = Request(f'https://graph.instagram.com/{version}/{account}/messages',data=data,
                          headers={'Authorization':'Bearer '+os.environ['INSTAGRAM_ACCESS_TOKEN'],'Content-Type':'application/json'})
        try:
            with urlopen(request,timeout=20) as response:
                result = json.loads(response.read(100000))
            if not result.get('message_id'):
                raise SendUncertain()
            return result['message_id']
        except HTTPError as exc:
            if exc.code >= 500:
                raise SendUncertain() from exc
            raise ValueError('Instagram rejected the send.') from exc
        except (URLError,TimeoutError,ConnectionError,ValueError) as exc:
            raise SendUncertain() from exc

    def run(self):
        while not self.stop.is_set():
            try:
                self.send_one()
                self.process_one()
            except Exception:
                pass  # Never emit customer content or tokens into service logs.
            self.stop.wait(1)

    def start(self):
        thread = threading.Thread(target=self.run,name='messaging-worker',daemon=True)
        thread.start()
