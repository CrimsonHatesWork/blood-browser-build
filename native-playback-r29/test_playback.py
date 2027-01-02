"""Public native playback control test. Fictional provider cannot render audio."""
import json,pathlib,sys,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'native-eme-r27'))
from test_eme import Browser,CONFIG
def main():
    b=Browser()
    try:
        t=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
        b.sid=b.call('Target.attachToTarget',{'targetId':t,'flatten':True})['sessionId']
        def c(method,**params):return b.call('Blood.'+method,params,b.sid)
        def j(s):return b.js(s)
        def until(s):
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                if j(s):return
                time.sleep(.05)
            raise AssertionError('Native control condition timed out')
        def reject(method,**params):
            try:c(method,**params)
            except RuntimeError:return
            raise AssertionError('Invalid control accepted')
        c('emeEnable',epoch=29,system='org.slipmat.fixture')
        c('streamEnable',epoch=29)
        j("window.emeReady=false;navigator.requestMediaKeySystemAccess('org.slipmat.fixture',"+CONFIG+").then(x=>x.createMediaKeys()).then(x=>{window.keys=x;window.a=new Audio();return a.setMediaKeys(keys)}).then(()=>{window.emeReady=true});true")
        until('emeReady')
        j("window.ms=new MediaSource();a.src=URL.createObjectURL(ms);a.load();true")
        r=c('streamTake');assert r['op']=='attach'
        c('streamAck',epoch=29,serial=r['serial'],ok=True,accepted=0,frames=0)
        c('playbackEnable',epoch=29)
        assert j('a.paused && a.buffered.length===0 && a.currentTime===0 && a.readyState===0')
        j("window.played=false;window.rejected=false;a.play().then(()=>played=true).catch(()=>rejected=true);true")
        r=c('playbackTake');assert r['op']=='play'
        def ack(r,state,position=0,ok=True):
            fields=dict(epoch=29,serial=r['serial'],ok=ok,state=state,position=position)
            reject('playbackAck',**dict(fields,epoch=30))
            c('playbackAck',**fields);reject('playbackAck',**fields)
        reject('playbackAck',epoch=29,serial=r['serial'],ok=True,state=2,position=0)
        ack(r,3)
        assert j('!a.paused && !played && !rejected && a.currentTime===0')
        c('playbackReport',epoch=29,serial=r['serial'],seq=1,state=3,position=0)
        reject('playbackReport',epoch=29,serial=r['serial'],seq=1,state=3,position=0)
        reject('playbackReport',epoch=29,serial=r['serial'],seq=2,state=2,position=0)
        j('a.pause();true')
        pause=c('playbackTake');assert pause['op']=='pause'
        ack(pause,1)
        until('rejected && a.paused')
        reject('playbackReport',epoch=29,serial=r['serial'],seq=3,state=3,position=0)
        j('a.currentTime=1;true');assert c('playbackTake')=={} and j('a.currentTime===0')
        j('a.currentTime=0;true')
        seek=c('playbackTake');assert seek['op']=='seek' and seek['target']==0 and j('a.seeking')
        ack(seek,1)
        until('!a.seeking && a.currentTime===0')
        j("window.denied=false;a.play().catch(()=>denied=true);true")
        r=c('playbackTake');assert r['op']=='play';ack(r,1,ok=False)
        until('denied && a.paused')
        b.call('Page.navigate',{'url':'data:text/html,other'},b.sid)
        until("typeof window.a==='undefined'")
        assert c('playbackTake')=={}
        print('PASS native playback fixture: waiting, cancellation, pause, bounded seek, stale reports, rejection, navigation')
    finally:b.close()
if __name__=='__main__':main()
