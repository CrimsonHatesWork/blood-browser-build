"""R6 tests native HTMLMediaElement; Python is only a trusted CI test driver."""
import base64, io, json, os, pathlib, select, socket, struct, subprocess, tempfile, time, urllib.request, wave
from playwright.sync_api import sync_playwright

def wav():
    b=io.BytesIO()
    with wave.open(b,'wb') as w:
        w.setparams((1,2,48000,0,'NONE','not compressed'))
        w.writeframes(bytes(48000*2*12))
    return b.getvalue()

def main():
    browser_path=pathlib.Path(os.environ['BLOOD_BROWSER']).resolve()
    media_host=pathlib.Path(os.environ['BLOOD_MEDIA_HOST']).resolve()
    rust_path=pathlib.Path(os.environ['RUST_MEDIA_BRIDGE']).resolve()
    data=wav()
    source='data:audio/wav;base64,'+base64.b64encode(data).decode()
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp); resource=root/'source.wav'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        browser_proc=subprocess.Popen([str(browser_path),'serve','--cdp','--port',str(port),'--no-startup-window'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        rust_proc=subprocess.Popen([str(rust_path),str(media_host),'null','fixture',str(resource)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        def host(cmd):
            rust_proc.stdin.write(cmd+'\n');rust_proc.stdin.flush()
            assert select.select([rust_proc.stdout],[],[],5)[0],'Rust bridge timed out'
            v=json.loads(rust_proc.stdout.readline())
            assert v.get('ok'),v
            return v
        try:
            deadline=time.monotonic()+15
            while True:
                try:urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version',timeout=.3).read();break
                except Exception:
                    assert time.monotonic()<deadline
                    time.sleep(.025)
            with sync_playwright() as pw:
                browser=pw.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                page=browser.contexts[0].new_page()
                page.goto('about:blank')
                assert page.evaluate("new Audio().play().then(()=>false,e=>e.name==='NotSupportedError')")
                cdp=page.context.new_cdp_session(page)
                cdp.send('Blood.mediaEnable')
                page.evaluate("""src=>{window.a=new Audio(src);window.events=[];
                    for(const name of ['loadedmetadata','loadeddata','canplay','play','playing','pause','seeking','seeked','timeupdate','error'])
                        a.addEventListener(name,()=>events.push(name));
                    document.body.appendChild(a);a.load()}""",source)
                def take(op):
                    until=time.monotonic()+10
                    while time.monotonic()<until:
                        r=cdp.send('Blood.mediaTake')
                        if r:
                            assert r['op']==op,r
                            return r
                        time.sleep(.02)
                    raise AssertionError('No native media operation: '+op)
                def ack(r,v):
                    args={'generation':r['generation'],'serial':r['serial'],'ok':True,'state':v['state'],'time':v['position']/v['rate']}
                    cdp.send('Blood.mediaAck',args)
                    try:cdp.send('Blood.mediaAck',args)
                    except Exception:pass
                    else:raise AssertionError('Duplicate ack accepted')
                r=take('load')
                received=base64.b64decode(r['data'],validate=True)
                assert received==data
                resource.write_bytes(received)
                assert page.evaluate('a.paused && a.readyState===1')
                s=host('load fixture');g=s['generation'];ack(r,s)
                assert page.evaluate('a.readyState===4 && a.paused && a.duration===12')
                print('PASS actual HTMLMediaElement.load transferred original WAV bytes and acknowledged decoder readiness')
                page.evaluate("()=>{window.played=false;window.failed=false;a.play().then(()=>played=true,()=>failed=true)}")
                r=take('play')
                assert page.evaluate('!played && !failed && a.paused')
                ack(r,host(f'play {g}'))
                assert page.evaluate('played && !failed && !a.paused')
                page.evaluate('a.pause()')
                r=take('pause');ack(r,host(f'pause {g}'))
                assert page.evaluate('a.paused')
                page.evaluate('a.currentTime=5')
                r=take('seek');assert r['target']==5
                assert page.evaluate('a.seeking')
                ack(r,host(f'seek {g} 240000'))
                assert page.evaluate('a.currentTime===5 && !a.seeking')
                assert page.evaluate("['loadedmetadata','loadeddata','canplay','play','playing','pause','seeking','seeked'].every(e=>events.includes(e))")
                print('PASS native play Promise remains pending until real Rust/Blood ack; pause, seek and events')
                # Test the real event class independently of the CDM provider.
                assert page.evaluate("""()=>{const e=new MediaEncryptedEvent('encrypted');return e instanceof Event && e.initData===null && e.initDataType==='' && !e.isTrusted}""")
                # Fictional system ID and marker, not a protected stream or key.
                def box(kind,body):return struct.pack('>I4s',len(body)+8,kind)+body
                pssh=box(b'pssh',bytes(4)+bytes([0x75])*16+struct.pack('>I',4)+b'TEST')
                mp4=box(b'ftyp',b'isom'+bytes(4)+b'isom')+box(b'moov',pssh)
                encoded=base64.b64encode(mp4).decode()
                page.evaluate("""src=>{window.encryptedEvents=[];a.addEventListener('encrypted',e=>encryptedEvents.push({typed:e instanceof MediaEncryptedEvent,kind:e.initDataType,bytes:Array.from(new Uint8Array(e.initData)),trusted:e.isTrusted}));a.src=src;a.load()}""",'data:audio/mp4;base64,'+encoded)
                r=cdp.send('Blood.emeTake')
                assert r['data']==encoded and cdp.send('Blood.emeTake')=={}
                parsed=subprocess.check_output([os.environ['RUST_CENC_FIXTURE_READER']],input=base64.b64decode(r['data'],validate=True),timeout=5)
                assert parsed==pssh
                args={'generation':r['generation'],'data':base64.b64encode(parsed).decode()}
                def reject(args):
                    try:cdp.send('Blood.emeInit',args)
                    except Exception:return
                    raise AssertionError('Unexpected EME acknowledgment')
                reject(dict(args,generation=r['generation']+1))
                assert page.evaluate('encryptedEvents.length===0')
                cdp.send('Blood.emeInit',args)
                assert page.evaluate('encryptedEvents')==[{'typed':True,'kind':'cenc','bytes':list(pssh),'trusted':True}]
                reject(args)
                assert page.evaluate("typeof navigator.requestMediaKeySystemAccess==='undefined' || navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{}]).then(()=>false,e=>e.name==='NotSupportedError')")
                print('PASS native CENC initialization data reached standard MediaEncryptedEvent; unsupported CDM remains refused')
                page.goto('data:text/html,other')
                reject(args)
                assert cdp.send('Blood.mediaTake')=={}
                assert page.evaluate("new Audio().play().then(()=>false,e=>e.name==='NotSupportedError')")
                print('PASS navigation disables native media bridge')
                browser.close()
        finally:
            rust_proc.stdin.close()
            try:rust_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:rust_proc.kill();rust_proc.wait()
            browser_proc.terminate()
            try:browser_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:browser_proc.kill();browser_proc.wait()
if __name__=='__main__':main()
