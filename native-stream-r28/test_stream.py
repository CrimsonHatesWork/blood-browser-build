"""Public native MSE test with invented byte markers only. No DRM or media."""
import base64,json,pathlib,sys,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'native-eme-r27'))
from test_eme import Browser,CONFIG,b64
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
            raise AssertionError('Native MSE condition timed out')
        def reject(method,**params):
            try:c(method,**params)
            except RuntimeError:return
            raise AssertionError('Invalid native stream input accepted')
        typ='audio/mp4; codecs="mp4a.40.2"'
        assert not j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
        c('emeEnable',epoch=28,system='org.slipmat.fixture')
        c('streamEnable',epoch=28)
        assert j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
        assert not j("MediaSource.isTypeSupported('video/mp4')")
        j("window.emeReady=false;navigator.requestMediaKeySystemAccess('org.slipmat.fixture',"+CONFIG+").then(x=>x.createMediaKeys()).then(x=>{window.keys=x;window.a=new Audio();return a.setMediaKeys(keys)}).then(()=>{window.emeReady=true});true")
        until('emeReady')
        j("window.ms=new MediaSource();window.events=[];ms.addEventListener('sourceopen',()=>events.push('sourceopen'));ms.addEventListener('sourceended',()=>events.push('sourceended'));a.src=URL.createObjectURL(ms);a.load();true")
        r=c('streamTake');assert r['op']=='attach' and r['accepted']==0
        assert j("ms.readyState==='closed'")
        def ack(r,n,frames=0,ok=True):
            fields=dict(epoch=r['epoch'],serial=r['serial'],accepted=n,frames=frames,ok=ok)
            reject('streamAck',**dict(fields,epoch=29))
            c('streamAck',**fields);reject('streamAck',**fields)
        ack(r,0)
        until("ms.readyState==='open' && events.includes('sourceopen')")
        j("window.sb=ms.addSourceBuffer("+json.dumps(typ)+");for(const e of ['updatestart','update','updateend'])sb.addEventListener(e,()=>events.push(e));true")
        assert j('ms.sourceBuffers.length===1')
        data=bytes(range(100));accepted=0;count=0
        for offset in range(0,len(data),17):
            part=data[offset:offset+17]
            j('sb.appendBuffer(Uint8Array.from('+json.dumps(list(part))+'));true')
            assert j('sb.updating')
            assert j("(()=>{try{sb.appendBuffer(Uint8Array.from([0]));return false}catch(e){return true}})()")
            r=c('streamTake');assert r['op']=='append' and base64.b64decode(r['data'])==part and r['accepted']==accepted
            assert c('streamTake')=={}
            accepted+=len(part);count+=1
            reject('streamAck',epoch=28,serial=r['serial'],ok=True,accepted=accepted,frames=1)
            reject('streamAck',epoch=28,serial=r['serial'],ok=True,accepted=accepted+1,frames=0)
            ack(r,accepted)
            until('!sb.updating')
        assert j("events.filter(x=>x==='updateend').length") == count
        j('ms.endOfStream();true')
        r=c('streamTake');assert r['op']=='end' and r['accepted']==100
        ack(r,accepted)
        until("ms.readyState==='ended' && events.includes('sourceended')")
        b.call('Page.navigate',{'url':'data:text/html,other'},b.sid)
        until("typeof window.ms==='undefined'")
        assert c('streamTake')=={} and not j('MediaSource.isTypeSupported('+json.dumps(typ)+')')
        print('PASS native MSE fixture: attachment, bounded append, backpressure, epoch/serial checks, end, navigation; no PCM claimed')
    finally:b.close()
if __name__=='__main__':main()
