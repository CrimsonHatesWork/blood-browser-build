"""No real credentials or Apple network access in the regression tests."""
import json
import pathlib
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from session import collect, parse_session, origin_gate, Unavailable
from probe import dummy_token, probe

ORIGIN="http://127.0.0.1:8765"
DUMMY_USER="fictional-music-user-token"
def event(dev, user=DUMMY_USER, auth=True):
    return dict(event="tokens",developerToken=dev,musicUserToken=user,authorized=auth)

class Session(unittest.TestCase):
    def test_only_authorized_token_event(self):
        dev=dummy_token(ORIGIN)
        self.assertEqual(parse_session(event(dev)),(dev,DUMMY_USER))
        self.assertIsNone(parse_session(event(dev,auth=False)))
        self.assertIsNone(parse_session(event(dev,user="")))
        self.assertIsNone(parse_session(event(dev,user="x\ny")))
        self.assertIsNone(parse_session(dict(event(dev),event="other")))
    def test_origin_gate(self):
        dev=dummy_token(ORIGIN)
        self.assertEqual(origin_gate(dev,ORIGIN),"origin-claim-matches")
        self.assertEqual(origin_gate(dev,ORIGIN+"0"),"origin-not-explicitly-authorized")
        self.assertEqual(origin_gate("not-a-jwt",ORIGIN),"invalid-developer-token")
        import base64
        def jwt(payload):
            return "aaaa."+base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")+".invalid"
        future=time.time()+60
        self.assertEqual(origin_gate(jwt({"root_https_origin":["apple.com"],"exp":future,"origin":[ORIGIN]}),ORIGIN),"root-https-origin-restricted")
        self.assertEqual(origin_gate(jwt({"exp":0,"origin":[ORIGIN]}),ORIGIN),"expired-or-invalid-developer-token")
        self.assertEqual(origin_gate(jwt({"exp":future}),ORIGIN),"origin-not-explicitly-authorized")
    def test_private_child_protocol(self):
        dev=dummy_token(ORIGIN)
        with tempfile.TemporaryDirectory() as temp:
            program="import sys,json;print('not json',flush=True);print("+repr(json.dumps(event(dev,auth=False)))+",flush=True);print("+repr(json.dumps(event(dev)))+",flush=True);sys.stdin.read()"
            self.assertEqual(collect([sys.executable,"-c",program],pathlib.Path(temp),3),(dev,DUMMY_USER))
            with self.assertRaisesRegex(Unavailable,"no-authorized-session"):
                collect([sys.executable,"-c","print('{}')"],pathlib.Path(temp),1)
    def test_blocked_session_never_forwarded(self):
        dev=dummy_token("https://example.invalid")
        class FakeBrowser:
            def __init__(self):self.scripts=[]
            def call(self, method, params, *args):
                return {"targetId":"1","sessionId":"1"}
            def js(self,s):
                self.scripts.append(s)
                assert DUMMY_USER not in s and dev not in s
                if s.startswith("JSON.stringify"):
                    return json.dumps(dict(configured=False,authorized=False,storefront=False,passthrough=False))
                return True
            def close(self):pass
        with patch("probe.Browser",FakeBrowser):
            report=probe("/unused", (dev,DUMMY_USER),0)
        self.assertTrue(report["sessionReceived"])
        self.assertFalse(report["actualSessionForwarded"])
        self.assertFalse(report["storefrontVerified"])
        self.assertEqual(report["originGate"],"origin-not-explicitly-authorized")

if __name__=="__main__":unittest.main()
