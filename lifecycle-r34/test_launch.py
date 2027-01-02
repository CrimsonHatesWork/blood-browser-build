"""Regression of existing Slipmat clear fixture protocol + R29 mode isolation."""
import base64,io,json,os,pathlib,sys,wave,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'native-eme-r27'))
from test_eme import Browser

def main():
    b=Browser()
    try:
        def target():
            t=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
            b.sid=b.call('Target.attachToTarget',{'targetId':t,'flatten':True})['sessionId']
        def c(method,**params):return b.call('Blood.'+method,params,b.sid)
        def j(s):return b.js(s)
        def rejects(method,**params):
            try:c(method,**params)
            except RuntimeError:return
            raise AssertionError("invalid provider command accepted")
        target()
        c('mediaEnable')
        rejects('emeEnable',epoch=34,system='org.slipmat.fixture')
        buf=io.BytesIO()
        with wave.open(buf,'wb') as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000);f.writeframes(bytes(48000*2))
        data=base64.b64encode(buf.getvalue()).decode()
        j('window.a=new Audio();document.body.appendChild(a);a.src='+json.dumps('data:audio/wav;base64,'+data)+';a.load();true')
        def take(op):
            deadline=time.monotonic()+5
            while True:
                r=c('mediaTake')
                if r.get('op'):break
                assert time.monotonic()<deadline,r
                time.sleep(.02)
            assert r['op']==op,r
            assert c('mediaTake')=={}
            return r
        def ack(r,state,t):
            params=dict(generation=r['generation'],serial=r['serial'],ok=True,state=state,time=t)
            rejects('mediaAck',**dict(params,serial=r['serial']+1))
            c('mediaAck',**params)
            rejects('mediaAck',**params)
        r=take('load');assert r['data']==data;ack(r,1,0)
        assert j('a.paused && a.readyState===4 && a.duration===1')
        j("window.played=false;a.play().then(()=>played=true);true")
        r=take('play');assert not j('played');ack(r,2,0)
        assert j('played && !a.paused')
        j('a.pause();true');ack(take('pause'),3,0.2);assert j('a.paused')
        j('a.currentTime=0.5;true');r=take('seek');assert r['target']==0.5
        ack(r,3,0.5);assert j('a.currentTime===0.5 && !a.seeking')
        j('a.play();true');ack(take('play'),2,0.5)
        j('a.currentTime=1;true');ack(take('seek'),4,1)
        assert j('a.ended && a.paused')
        j('a.play();true');ack(take('play'),2,0);assert j('!a.ended && !a.paused && a.currentTime===0')
        b.call('Page.navigate',{'url':'data:text/html,other'},b.sid)
        assert c('mediaTake')=={}
        rejects('mediaEnable')
        target()
        c('emeEnable',epoch=34,system='org.slipmat.fixture')
        rejects('mediaEnable')
        print('PASS clear bridge control lifecycle and mutually exclusive EME provider; mock PCM acknowledgements only')
    finally:b.close()
if __name__=='__main__':main()
