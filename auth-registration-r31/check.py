"""Check an explicitly registered MusicKit developer token in Blood.
This is configuration only. User authorization and playback are not attempted.
"""
import argparse,getpass,json,pathlib,sys,resource
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'musickit-session-r30'))
from session import origin_gate
from probe import probe,dummy_token

def check(browser,port,token,fixture=False):
    origin=f'http://127.0.0.1:{port}'
    if fixture:
        report=probe(browser,None,port)
        report.update(developerTokenProvided=False,authenticationVerified=False,fixture=True)
        return report
    if not isinstance(token,str) or len(token)>16384 or not token or any(ord(c)<=32 or ord(c)>=127 for c in token):
        return {'result':'invalid-input','authenticationVerified':False,'playbackVerified':False}
    gate=origin_gate(token,origin)
    if gate!='origin-claim-matches':
        return {'result':gate,'authenticationVerified':False,'playbackVerified':False}
    # R30 accepts a tuple of developer/user token; None explicitly requests
    # configuration only. Never reuse a website-origin token on loopback.
    report=probe(browser,(token,None),port)
    report.update(sessionReceived=False,developerTokenProvided=True,
                  authenticationVerified=False,fixture=False)
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--browser',required=True)
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--fixture',action='store_true')
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('choose a fixed loopback port')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    try:
        if args.fixture:token=None
        elif sys.stdin.isatty():token=getpass.getpass('Registered MusicKit developer token (local only): ')
        else:token=sys.stdin.read(16386).strip()
        report=check(args.browser,args.port,token,args.fixture)
    except Exception:
        report={'result':'probe-failed','authenticationVerified':False,'playbackVerified':False}
    print(json.dumps(report,sort_keys=True))
if __name__=='__main__':main()
