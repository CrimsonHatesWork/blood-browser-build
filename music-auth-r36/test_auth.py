import http.client,http.server,json,os,pathlib,threading,unittest
from auth import ConsentServer,metadata_js,run_js,Browser,blood_check

class Consent(unittest.TestCase):
    def setUp(self):
        self.server=ConsentServer(0,'fake.DEV_TOKEN.CALLBACK')
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.thread.join();self.server.server_close()
    def request(self,method,path,headers={},data=None):
        with_connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        try:
            with_connection.request(method,path,body=data,headers=headers)
            r=with_connection.getresponse();return r.status,r.read()
        finally:with_connection.close()
    def test_handoff(self):
        code,page=self.request('GET',self.server.consent_path)
        self.assertEqual(code,200);self.assertIn(b'fake.DEV_TOKEN.CALLBACK',page)
        path=self.server.callback
        payload=json.dumps({'token':'fixture-USER-API'})
        headers={'Origin':self.server.origin,'Content-Type':'application/json'}
        self.assertEqual(self.request('POST',path,{'Origin':'http://evil.invalid','Content-Type':'application/json'},payload)[0],403)
        self.assertEqual(self.request('POST',path,headers,'{"token":"bad\\n"}')[0],400)
        self.assertEqual(self.request('POST',path,headers,payload)[0],204)
        self.assertEqual(self.server.consume(),'fixture-USER-API')
        self.assertIsNone(self.server.consume())
        self.assertEqual(self.request('POST',path,headers,payload)[0],409)
        self.assertEqual(self.request('GET',self.server.consent_path)[0],404)
    def test_origin_reject(self):
        self.assertEqual(self.request('GET',self.server.consent_path,{'Host':'evil.invalid'})[0],404)
    @unittest.skipUnless(os.environ.get('BLOOD_BROWSER'),'requires compiled Blood')
    def test_real_web_origin_capabilities(self):
        report=blood_check(os.environ['BLOOD_BROWSER'],self.server)
        self.assertTrue(report['originVerified'])
        self.assertFalse(report['playbackVerified'])
        # Known R34 provider is deliberately unavailable at normal origins.
        self.assertFalse(report['capabilities']['widevineCenc'])
        self.assertFalse(report['capabilities']['widevineCbcs'])
        self.assertFalse(report['capabilities']['mseAudio'])
    @unittest.skipUnless(os.environ.get('BLOOD_BROWSER'),'requires compiled Blood')
    def test_actual_blood_fetch(self):
        origin=self.server.origin
        seen=[]
        class Api(http.server.BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def cors(self):
                self.send_header('Access-Control-Allow-Origin',origin)
                self.send_header('Access-Control-Allow-Headers','authorization,music-user-token')
                self.send_header('Access-Control-Allow-Methods','GET,OPTIONS')
            def do_OPTIONS(self):
                self.send_response(204);self.cors();self.end_headers()
            def do_GET(self):
                seen.append(self.path)
                assert self.headers.get('Origin')==origin
                assert self.headers.get('Authorization')=='Bearer fixture-DEV-USER'
                assert self.headers.get('Music-User-Token')=='fixture-API-USER'
                if self.path=='/v1/me/storefront':data=[{'type':'storefronts','id':'fixture'}]
                elif self.path=='/v1/me/library/songs?limit=1':data=[{'type':'library-songs','id':'fixture'}]
                else:self.send_error(404);return
                body=json.dumps({'data':data}).encode()
                self.send_response(200);self.cors()
                self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        # Use a second local server for the mock endpoint. Only tests pass an alternate host.
        with http.server.ThreadingHTTPServer(('127.0.0.1',0),Api) as api:
            t=threading.Thread(target=api.serve_forever,daemon=True);t.start()
            # consent page has no restrictive connect-src; no actual SDK request needed.
            # A blank local page with the same origin is served at an unmatched path (404).
            b=Browser()
            try:
                target=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
                b.sid=b.call('Target.attachToTarget',{'targetId':target,'flatten':True})['sessionId']
                b.call('Page.navigate',{'url':origin+'/local-mock-test'},b.sid)
                self.assertEqual(b.js('location.origin'),origin)
                r=run_js(b,metadata_js('fixture-DEV-USER','fixture-API-USER',f'http://127.0.0.1:{api.server_port}'))
                self.assertTrue(r['storefrontVerified'],r)
                self.assertTrue(r['libraryVerified'],r)
                self.assertEqual(seen,['/v1/me/storefront','/v1/me/library/songs?limit=1'])
            finally:b.close();api.shutdown();t.join()
if __name__=='__main__':unittest.main()
