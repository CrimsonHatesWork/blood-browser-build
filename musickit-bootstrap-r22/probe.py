"""Read-only SDK bootstrap compatibility check. No MusicKit.configure,
authorization, catalog requests, media playback or user credentials."""
import http.server,json,os,pathlib,socket,subprocess,threading,time,urllib.request
from playwright.sync_api import sync_playwright
PAGE=b"""<!doctype html><html><head>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://js-cdn.music.apple.com/musickit/v3/musickit.js; connect-src 'none'; media-src 'none'; frame-src 'none'; worker-src 'none'; base-uri 'none'">
<script>window.sdkState='pending'; window.sdkEvent=false; document.addEventListener('musickitloaded',()=>{window.sdkEvent=true});</script>
<script src="https://js-cdn.music.apple.com/musickit/v3/musickit.js" onload="window.sdkState='loaded'" onerror="window.sdkState='error'"></script>
</head><body>SDK bootstrap capability test</body></html>"""
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/':
            self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(PAGE)));self.end_headers();self.wfile.write(PAGE)
    def log_message(self,*_):pass
def main():
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    exe=pathlib.Path(os.environ['BLOOD_BROWSER']).resolve()
    child=subprocess.Popen([str(exe),'serve','--cdp','--port',str(port),'--no-startup-window'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+15
        while True:
            try:urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version',timeout=.3).close();break
            except OSError:
                if time.monotonic()>deadline:raise RuntimeError("CDP unavailable")
                time.sleep(.1)
        with sync_playwright() as p:
            browser=p.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
            page=browser.contexts[0].new_page()
            report={"navigationCompleted":False,"sdkScriptState":"unknown","appleMusicVerified":False,"widevineVerified":False,"syntheticProbe":True}
            try:
                page.goto(f'http://127.0.0.1:{server.server_port}/',wait_until='domcontentloaded',timeout=30000)
                report["navigationCompleted"]=True
            except Exception:
                pass
            try:
                report.update(page.evaluate("""()=>({sdkScriptState:window.sdkState||'unknown',sdkLoadedEvent:window.sdkEvent===true,MusicKit:typeof window.MusicKit,configure:typeof window.MusicKit?.configure,getInstance:typeof window.MusicKit?.getInstance,secureContext:window.isSecureContext===true,Audio:typeof Audio,MediaSource:typeof MediaSource,EME:typeof navigator.requestMediaKeySystemAccess,fetch:typeof fetch,crypto:typeof crypto?.subtle,WebAssembly:typeof WebAssembly})"""))
            except Exception:
                report["evaluationFailed"]=True
            browser.close()
        print(json.dumps(report,sort_keys=True))
        pathlib.Path("musickit-bootstrap.json").write_text(json.dumps(report,indent=2)+"\n")
    finally:
        server.shutdown();server.server_close()
        child.terminate()
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:child.kill();child.wait()
if __name__=="__main__":main()
