import http.client
import json
import threading
import unittest
from functools import partial
from unittest.mock import patch
from test_deployment import server

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),partial(server.Handler,directory=str(server.ROOT/'public')))
        cls.port=cls.http.server_port;cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.http.shutdown();cls.http.server_close()
    def setUp(self):
        env={'STUDIO_REQUIRE_AUTH':'false','STUDIO_PASSWORD':'','STUDIO_ALLOWED_HOSTS':f'127.0.0.1:{self.port}','STUDIO_ALLOWED_ORIGINS':'http://trusted.test'}
        p=patch.dict(server.os.environ,env);p.start();self.addCleanup(p.stop)
    def request(self,method,path,body=None,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
        c.request(method,path,body,headers or {});r=c.getresponse();result=(r.status,r.read(),dict(r.getheaders()));c.close();return result
    def test_static_health_and_missing_route(self):
        for path in ['/','/app.js','/style.css','/healthz']:self.assertEqual(self.request('GET',path)[0],200)
        self.assertEqual(self.request('GET','/missing')[0],404)
    def test_login_gate_and_health(self):
        with patch.dict(server.os.environ,{'STUDIO_PASSWORD':'test-only'}):
            for method in ['GET','HEAD','POST']:self.assertEqual(self.request(method,'/')[0],401)
            self.assertEqual(self.request('GET','/healthz')[0],200)
    def test_origin_and_content_type_rejected(self):
        self.assertEqual(self.request('POST','/api/entry','{}',{'Content-Type':'application/json','Origin':'https://wrong.test'})[0],403)
        self.assertEqual(self.request('POST','/api/entry','{}',{'Content-Type':'text/plain'})[0],403)
    def test_invalid_requests_return_json(self):
        headers={'Content-Type':'application/json'}
        for path,body in [('/api/entry','null'),('/api/assistant','[]'),('/api/entry','{'),('/api/entry','{"sheet":[]}')]:
            status,body,_=self.request('POST',path,body,headers);self.assertEqual(status,400);self.assertIn('error',json.loads(body))
        self.assertEqual(self.request('POST','/api/unknown','{}',headers)[0],404)
    def test_state_failure_and_no_cache(self):
        with patch.object(server,'state',side_effect=OSError('private error')):
            status,body,headers=self.request('GET','/api/state');self.assertEqual(status,409);self.assertNotIn(b'private error',body);self.assertEqual(headers['Cache-Control'],'no-store')
    def test_save_endpoints_dispatch(self):
        for path,name in [('/api/entry','entry'),('/api/filament','register_filament'),('/api/assistant','draft')]:
            with patch.object(server,name,return_value={'ok':True}) as action:
                status,body,_=self.request('POST',path,'{}',{'Content-Type':'application/json'});self.assertEqual(status,200);action.assert_called_once_with({})
