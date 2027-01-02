"""Use the operator-supplied CDM in a network-disabled sandbox.
Only a known generated test init segment, no license server or media fetch.
"""
import argparse,base64,http.server,json,os,pathlib,selectors,struct,subprocess,sys,threading,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'native-eme-r27'))
from test_eme import Browser,CONFIG
from test_local import Page
PSSH=bytes.fromhex('000000567073736800000000edef8ba979d64acea3c827dcd51d21ed00000036222e736c69706d61742d6c6f63616c2d73696c656e63652d31316236386462316563393939343366316663663432316548e3dc959b06')
def read(p,n):
    buf=b'';end=time.monotonic()+8
    with selectors.DefaultSelector() as s:
        s.register(p.stdout,selectors.EVENT_READ)
        while len(buf)<n:
            left=end-time.monotonic()
            if left<=0 or not s.select(left):raise RuntimeError('worker timeout')
            part=os.read(p.stdout.fileno(),n-len(buf))
            if not part:raise RuntimeError('worker closed')
            buf+=part
    return buf
def sized(p,limit):
    n=struct.unpack('<I',read(p,4))[0]
    if not 0<n<=limit:raise RuntimeError('worker bounds')
    return read(p,n)
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--worker',required=True);a.add_argument('--cdm',required=True)
    a.add_argument('--seccomp',required=True,help='network-denying sandbox filter')
    a.add_argument('--legacy-blank',action='store_true',help='R34 baseline only')
    x=a.parse_args()
    with open(x.seccomp,'rb') as f:
        cmd=['bwrap','--seccomp',str(f.fileno()),'--ro-bind','/usr','/usr','--ro-bind','/lib','/lib','--ro-bind','/lib64','/lib64','--symlink','usr/bin','/bin','--ro-bind','/etc/ld.so.cache','/etc/ld.so.cache','--dev','/dev','--proc','/proc','--tmpfs','/tmp','--dir','/test','--ro-bind',str(pathlib.Path(x.worker).resolve()),'/test/worker','--ro-bind',str(pathlib.Path(x.cdm).resolve()),'/test/cdm.so','--clearenv','--setenv','PATH','/usr/bin','--setenv','HOME','/tmp','--chdir','/tmp','/test/worker','/test/cdm.so']
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,pass_fds=(f.fileno(),))
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),Page) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        b=None
        try:
            assert read(p,1)==b'\x01'
            print('CDM initialization passed',flush=True)
            b=Browser()
            target=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
            b.sid=b.call('Target.attachToTarget',{'targetId':target,'flatten':True})['sessionId']
            def c(m,**p):return b.call('Blood.'+m,p,b.sid)
            def j(s):return b.js(s)
            def until(s):
                end=time.monotonic()+5
                while time.monotonic()<end:
                    if j(s):return
                    time.sleep(.03)
                raise RuntimeError('browser condition timeout')
            if x.legacy_blank:c('emeEnable',epoch=37,system='com.widevine.alpha')
            else:
                url=f'http://127.0.0.1:{srv.server_port}/cdm'
                b.call('Page.navigate',{'url':url},b.sid)
                c('localEmeEnable',epoch=37,url=url,system='com.widevine.alpha')
            j('window.ready=false;navigator.requestMediaKeySystemAccess("com.widevine.alpha",'+CONFIG+').then(x=>x.createMediaKeys()).then(x=>{window.s=x.createSession();window.ready=true});true')
            until('ready')
            j('window.msg=false;window.done=false;s.addEventListener("message",e=>{msg=e.isTrusted&&e.message.byteLength>0});s.generateRequest("cenc",Uint8Array.from('+json.dumps(list(PSSH))+')).then(()=>done=true);true')
            r=c('emeTake');assert r['op']=='generate' and base64.b64decode(r['data'])==PSSH
            p.stdin.write(struct.pack('<I',len(PSSH))+PSSH);p.stdin.flush()
            sid=sized(p,256).decode();message=sized(p,1024*1024)
            c('emeAck',epoch=37,serial=r['serial'],ok=True,session=sid,data=base64.b64encode(message).decode())
            until('msg&&done')
            assert j('s.keyStatuses.size===0')
            j('window.r37Closed=false;s.close().then(()=>r37Closed=true);true')
            r=c('emeTake');assert r['op']=='close'
            p.stdin.write(b'C');p.stdin.flush();assert read(p,1)==b'\x01'
            c('emeAck',epoch=37,serial=r['serial'],ok=True)
            until('r37Closed');assert p.wait(timeout=5)==0
            print('PASS genuine CDM request and close through native EME; no license or media requested')
        finally:
            if b:b.close()
            if p.poll() is None:p.kill();p.wait()
            srv.shutdown();t.join()
if __name__=='__main__':main()
