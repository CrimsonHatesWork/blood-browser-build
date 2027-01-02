import unittest
from unittest.mock import patch
from check import check,dummy_token
class Test(unittest.TestCase):
    def test_origin_gate(self):
        with patch('check.probe') as p:
            r=check('/unused',8765,dummy_token('http://127.0.0.1:9876'))
            self.assertEqual(r['result'],'origin-not-explicitly-authorized')
            p.assert_not_called()
    def test_configuration_does_not_claim_auth(self):
        with patch('check.probe',return_value=dict(configureResolved=True,playbackVerified=False)) as p:
            t=dummy_token('http://127.0.0.1:8765')
            r=check('/unused',8765,t)
            p.assert_called_once_with('/unused',(t,None),8765)
            self.assertTrue(r['configureResolved'])
            self.assertFalse(r['authenticationVerified'])
            self.assertFalse(r['sessionReceived'])
    def test_invalid(self):
        self.assertEqual(check('/unused',8765,'bad\ninput')['result'],'invalid-input')
if __name__=='__main__':unittest.main()
