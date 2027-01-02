"""Normal-origin MSE and EME regression: generated clear AAC, fictional EME.
The actual licensed CDM is a separate private local test, never CI data.
"""
import base64,http.server,json,os,pathlib,struct,subprocess,sys,threading,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'native-eme-r27'))
from test_eme import Browser,CONFIG
class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','text/html')
        self.end_headers();self.wfile.write(b'<!doctype html><title>Local media test</title>')

def generated():
    return subprocess.check_output(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','0.8','-c:a','aac','-movflags','+empty_moov+default_base_moof+frag_keyframe','-frag_duration','200000','-f','mp4','pipe:1'],timeout=10)
def split(data):
    pos=0;parts=[]
    while pos<len(data):
        n,k=struct.unpack_from('>I4s',data,pos)
        assert 8<=n<=len(data)-pos
        parts.append((k,data[pos:pos+n]));pos+=n
    assert [k for k,_ in parts[:2]]==[b'ftyp',b'moov']
    assert len(parts)>6 and len(data)<65536
    return parts
def decode(data):
    pcm=subprocess.check_output(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','pipe','-f','mov','-i','pipe:0','-f','s16le','-ac','1','-ar','48000','pipe:1'],input=data,timeout=10)
    assert len(pcm)%2==0 and 0<len(pcm)<=120000 and not any(pcm)
    return pcm

def main():
    parts=split(generated());fixture=b''.join(v for _,v in parts)
    early=b''.join(v for _,v in parts[:4])
    early_pcm=decode(early);full_pcm=decode(fixture)
    assert len(early_pcm)<len(full_pcm) and full_pcm.startswith(early_pcm)
    p=subprocess.Popen([os.environ['R37_PCM_WORKER']],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def ctl(command,payload=b''):
        p.stdin.write(command.encode()+b'\n'+payload);p.stdin.flush()
        r=tuple(map(int,p.stdout.readline().split()));assert len(r)==5 and r[0],r
        return r
    b=None
    with http.server.ThreadingHTTPServer(('127.0.0.1',0),Page) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        origin=f'http://127.0.0.1:{srv.server_port}'
        typ='audio/mp4; codecs="mp4a.40.2"'
        try:
            b=Browser()
            def nav(path):
                target=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
                b.sid=b.call('Target.attachToTarget',{'targetId':target,'flatten':True})['sessionId']
                url=origin+path;b.call('Page.navigate',{'url':url},b.sid)
                assert b.js('location.href')==url
                return url
            def c(m,**p):return b.call('Blood.'+m,p,b.sid)
            def j(s):return b.js(s)
            def until(s):
                end=time.monotonic()+5
                while time.monotonic()<end:
                    if j(s):return
                    time.sleep(.02)
                raise AssertionError(s)
            def reject(m,**p):
                try:c(m,**p)
                except RuntimeError:return
                raise AssertionError('unexpected provider acceptance')
            def denied(system):
                j('window.denied=false;navigator.requestMediaKeySystemAccess('+json.dumps(system)+','+CONFIG+').catch(e=>denied=e.name==="NotSupportedError");true')
                until('denied')
            url=nav('/clear')
            assert not j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
            denied('com.widevine.alpha')
            reject('clearStreamEnable',epoch=37,url=origin+'/other')
            reject('emeEnable',epoch=37,system='com.widevine.alpha')
            c('clearStreamEnable',epoch=37,url=url)
            denied('com.widevine.alpha');denied('org.slipmat.clear')
            reject('localEmeEnable',epoch=37,url=url,system='org.slipmat.fixture')
            assert j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
            j('window.a=new Audio();window.ms=new MediaSource();a.src=URL.createObjectURL(ms);a.load();true')
            assert j('a.src.startsWith("blob:"+location.origin+"/")')
            r=c('streamTake');assert r['op']=='attach'
            c('streamAck',epoch=37,serial=r['serial'],ok=True,accepted=0,frames=0)
            until('ms.readyState==="open"');c('playbackEnable',epoch=37)
            j('window.sb=ms.addSourceBuffer('+json.dumps(typ)+');true')
            def append(chunk,accepted,frames):
                j('sb.appendBuffer(Uint8Array.from('+json.dumps(list(chunk))+'));true')
                r=c('streamTake');assert r['op']=='append' and base64.b64decode(r['data'])==chunk
                c('streamAck',epoch=37,serial=r['serial'],ok=True,accepted=accepted,frames=frames)
                until('!sb.updating')
            append(early,len(early),0)
            s=ctl('A '+str(len(early_pcm)),early_pcm)
            # Report newly decoded frames with the next actual append; do not fake a play state.
            rest=fixture[len(early):];assert rest
            mid=len(rest)//2
            append(rest[:mid],len(early)+mid,len(early_pcm)//2)
            j('window.played=false;a.play().then(()=>played=true);true')
            r=c('playbackTake');assert r['op']=='play'
            snap=ctl('P')
            c('playbackAck',epoch=37,serial=r['serial'],ok=True,state=snap[1],position=snap[3])
            until('played')
            time.sleep(.08);snap=ctl('Q');assert snap[4]>0
            # Decode the remainder exactly once and submit only the new PCM.
            new=full_pcm[len(early_pcm):];ctl('A '+str(len(new)),new)
            append(rest[mid:],len(fixture),len(full_pcm)//2)
            j('ms.endOfStream();true');r=c('streamTake');assert r['op']=='end'
            ctl('E '+str(len(full_pcm)//2))
            c('streamAck',epoch=37,serial=r['serial'],ok=True,accepted=len(fixture),frames=len(full_pcm)//2)
            until('ms.readyState==="ended"')
            for seq in range(1,100):
                snap=ctl('Q')
                c('playbackReport',epoch=37,serial=1,seq=seq,state=snap[1],position=snap[3])
                if snap[1]==4:break
                time.sleep(.025)
            else:raise AssertionError('sink did not finish')
            until('a.ended');assert snap[4]==len(full_pcm)//2
            b.call('Page.navigate',{'url':origin+'/other'},b.sid)
            assert not j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
            denied('com.widevine.alpha')
            assert c('streamTake')=={}
            # New document, separate explicitly named EME fixture provider.
            url=nav('/eme')
            c('localEmeEnable',epoch=38,url=url,system='org.slipmat.fixture')
            denied('com.widevine.alpha')
            j('window.ok=false;navigator.requestMediaKeySystemAccess("org.slipmat.fixture",'+CONFIG+').then(()=>ok=true);true')
            until('ok')
            print('PASS normal-origin clear MSE, actual local AAC decode and null sink, isolation and EME fixture negotiation')
        finally:
            if b:b.close()
            srv.shutdown();t.join()
            if p.poll() is None:
                p.stdin.write(b'X\n');p.stdin.flush()
                p.wait(timeout=3)
if __name__=='__main__':main()
