"""Private CI integration: browser SourceBuffer -> trusted fixture -> native playback."""
import base64,json,os,pathlib,select,socket,subprocess,tempfile,time,urllib.request
from playwright.sync_api import sync_playwright
from fixture import make_fixture,decode,verify_boxes

def main():
    fixture=make_fixture()
    assert verify_boxes(fixture)>=2
    with tempfile.TemporaryDirectory() as tmp:
        resource=pathlib.Path(tmp)/'source.wav'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        proc=subprocess.Popen([os.environ['BLOOD_BROWSER'],'serve','--cdp','--port',str(port),'--no-startup-window'])
        worker=subprocess.Popen([os.environ['RUST_MEDIA_BRIDGE'],os.environ['BLOOD_MEDIA_HOST'],'null','fixture',str(resource)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        def host(cmd):
            worker.stdin.write(cmd+'\n');worker.stdin.flush()
            assert select.select([worker.stdout],[],[],5)[0]
            r=json.loads(worker.stdout.readline());assert r['ok'],r
            return r
        try:
            deadline=time.monotonic()+15
            while True:
                try:urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version',timeout=.3).read();break
                except Exception:
                    assert time.monotonic()<deadline;time.sleep(.05)
            with sync_playwright() as pw:
                b=pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                page=b.contexts[0].new_page();page.goto('about:blank')
                c=page.context.new_cdp_session(page)
                typ='audio/mp4; codecs="mp4a.40.2"'
                assert not page.evaluate('t=>MediaSource.isTypeSupported(t)',typ)
                c.send('Blood.mediaEnable');c.send('Blood.mseEnable')
                assert page.evaluate('t=>MediaSource.isTypeSupported(t)',typ)
                assert not page.evaluate("MediaSource.isTypeSupported('video/mp4')")
                page.evaluate("""()=>{window.ms=new MediaSource();window.a=new Audio();
                    window.events=[];ms.addEventListener('sourceopen',()=>events.push('sourceopen'));
                    ms.addEventListener('sourceended',()=>events.push('sourceended'));
                    a.src=URL.createObjectURL(ms);document.body.appendChild(a);a.load()}""")
                def take(domain,op):
                    for _ in range(200):
                        r=c.send('Blood.'+domain+'Take')
                        if r:
                            assert r['op']==op,r;return r
                        time.sleep(.025)
                    raise AssertionError('Missing '+domain+' '+op)
                def reject(method,args):
                    try:c.send(method,args)
                    except Exception:return
                    raise AssertionError('invalid acknowledgment accepted')
                def ack(r,**kw):
                    args=dict(generation=r['generation'],serial=r['serial'],ok=True,**kw)
                    reject('Blood.mseAck',dict(args,generation=r['generation']+1))
                    c.send('Blood.mseAck',args);reject('Blood.mseAck',args)
                ack(take('mse','attach'))
                assert page.evaluate("ms.readyState==='open' && events.includes('sourceopen')")
                page.evaluate("""t=>{window.sb=ms.addSourceBuffer(t);
                    for(const e of ['updatestart','update','updateend'])sb.addEventListener(e,()=>events.push(e))}""",typ)
                assert page.evaluate('ms.sourceBuffers.length===1')
                received=bytearray()
                for offset in range(0,len(fixture),37):
                    chunk=fixture[offset:offset+37]
                    page.evaluate('d=>sb.appendBuffer(Uint8Array.from(d))',list(chunk))
                    assert page.evaluate('sb.updating')
                    assert page.evaluate("(()=>{try{sb.appendBuffer(new Uint8Array(1));return false}catch(e){return true}})()")
                    r=take('mse','append')
                    data=base64.b64decode(r['data'],validate=True);assert data==chunk
                    received.extend(data);assert c.send('Blood.mseTake')=={}
                    ack(r);assert page.evaluate('!sb.updating')
                assert received==fixture
                n=(len(fixture)+36)//37
                assert page.evaluate("events.filter(x=>x==='updateend').length")==n
                assert page.evaluate("events.filter(x=>x==='updatestart').length")==n
                w=decode(bytes(received),fixture,os.environ['AAC_DECODER'])
                page.evaluate('ms.endOfStream()');ack(take('mse','end'),wav=base64.b64encode(w).decode())
                assert page.evaluate("ms.readyState==='ended' && events.includes('sourceended')")
                r=take('media','load')
                assert base64.b64decode(r['data'],validate=True)==w
                resource.write_bytes(w)
                def media_ack(r,s):
                    c.send('Blood.mediaAck',dict(generation=r['generation'],serial=r['serial'],ok=True,state=s['state'],time=s['position']/s['rate']))
                s=host('load fixture');g=s['generation'];media_ack(r,s)
                assert page.evaluate('a.readyState===4 && a.duration>4 && a.duration<4.1')
                page.evaluate("()=>{window.played=false;a.play().then(()=>played=true)}")
                r=take('media','play');assert not page.evaluate('played')
                media_ack(r,host(f'play {g}'));assert page.evaluate('played && !a.paused')
                page.evaluate('a.pause()');media_ack(take('media','pause'),host(f'pause {g}'))
                page.evaluate('a.currentTime=1');media_ack(take('media','seek'),host(f'seek {g} 48000'))
                assert page.evaluate('a.paused && a.currentTime===1')
                page.goto('data:text/html,other')
                assert not page.evaluate('t=>MediaSource.isTypeSupported(t)',typ)
                print(f'PASS native MSE: {n} appends, {verify_boxes(fixture)} fragments, actual native playback ack, pause and seek, navigation isolation',flush=True)
                b.close()
        finally:
            worker.stdin.close()
            for p in (worker,proc):
                if p is proc:p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()

if __name__=='__main__':main()
