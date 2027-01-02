"""R30: MusicKit SDK configuration and read-only account metadata probe.
All user secrets are memory-only and never printed. No playback or media fetch.
"""
import argparse
import base64
import http.server
import json
import os
import pathlib
import resource
import sys
import tempfile
import threading
import time
from session import assert_sidecar_stopped, collect, origin_gate, Unavailable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "native-eme-r27"))
from test_eme import Browser

PAGE = b"""<!doctype html><meta charset=utf-8>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://js-cdn.music.apple.com/musickit/v3/musickit.js; connect-src https://api.music.apple.com; media-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">
<script>window.sdkState='pending';document.addEventListener('musickitloaded',()=>{window.sdkEvent=true});</script>
<script src="https://js-cdn.music.apple.com/musickit/v3/musickit.js" onload="window.sdkState='loaded'" onerror="window.sdkState='error'"></script>
<body>MusicKit compatibility probe (no playback)</body>"""

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)
    def log_message(self, *_):
        pass

def dummy_token(origin):
    def enc(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    # Deliberately invalid signature, never an Apple-issued credential.
    return enc({"alg":"ES256","kid":"R30Fixture"}) + "." + enc({"iss":"R30Fixture","iat":int(time.time()),"exp":int(time.time())+300,"origin":[origin]}) + ".invalid"

def wait_for(browser, expression, seconds):
    until = time.monotonic()+seconds
    while time.monotonic() < until:
        if browser.js(expression):
            return True
        time.sleep(.1)
    return False

def probe(executable, session=None, port=8765):
    report={"sessionReceived":session is not None,"originGate":"sdk-only","sdkLoaded":False,
            "configureInvoked":False,"configureResolved":False,"sdkAuthorized":False,
            "storefrontVerified":False,"playbackVerified":False,"actualSessionForwarded":False}
    # Use a tmpfs profile, no real browser cookies or persistent storage.
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",port), Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
        if session:
            report["originGate"]=origin_gate(session[0], origin)
        if session is not None and report["originGate"]=="origin-claim-matches":
            dev,user=session
        else:
            dev,user=dummy_token(origin),None
        report["sessionEligible"]=user is not None
        with tempfile.TemporaryDirectory(prefix="r30-blood-",dir="/dev/shm") as tmp:
            names=("HOME","XDG_CONFIG_HOME","XDG_CACHE_HOME","XDG_DATA_HOME","BLOOD_BROWSER")
            old={k:os.environ.get(k) for k in names}
            for key in names[:-1]:
                os.environ[key]=tmp
            os.environ["BLOOD_BROWSER"]=str(pathlib.Path(executable).resolve())
            b=None
            try:
                b=Browser()
                target=b.call("Target.createTarget",{"url":"about:blank"})["targetId"]
                b.sid=b.call("Target.attachToTarget",{"targetId":target,"flatten":True})["sessionId"]
                b.call("Page.navigate",{"url":origin+"/"},b.sid)
                if not wait_for(b,"typeof window.MusicKit?.configure==='function' || window.sdkState==='error'",20):
                    report["result"]="sdk-timeout"
                    return report
                report["sdkLoaded"]=bool(b.js("typeof window.MusicKit?.configure==='function'"))
                if not report["sdkLoaded"]:
                    report["result"]="sdk-load-failed"
                    return report
                # Documented MusicKit API; no setter hacks, no fabricated state.
                config=json.dumps({"developerToken":dev,"app":{"name":"Slipmat R30 probe","build":"30"}})
                b.js("window.r30={configured:false,done:false,authorized:false,storefront:false,passthrough:false};"
                     "(async()=>{try{await MusicKit.configure("+config+");r30.configured=true;"
                     "const m=MusicKit.getInstance();r30.authorized=m.isAuthorized===true;"
                     "r30.passthrough=typeof m.api?.music==='function';"
                     + ("if(r30.passthrough){const result=await m.api.music('/v1/me/storefront',{},"
                        "{fetchOptions:{headers:{'Music-User-Token':"+json.dumps(user)+"}}});"
                        "const data=result?.data?.data; r30.storefront=Array.isArray(data)&&data.length===1&&data[0]?.type==='storefronts'&&typeof data[0]?.id==='string';}" if user is not None else "")
                     +" }catch(_){r30.failed=true}finally{r30.done=true}})();true")
                report["configureInvoked"]=True
                report["actualSessionForwarded"]=user is not None
                done=wait_for(b,"window.r30?.done===true",20)
                vals=b.js("JSON.stringify({configured:r30.configured===true,authorized:r30.authorized===true,storefront:r30.storefront===true,passthrough:r30.passthrough===true})")
                vals=json.loads(vals)
                report.update(configureResolved=vals["configured"],sdkAuthorized=vals["authorized"],
                              storefrontVerified=vals["storefront"] and user is not None,passthroughAvailable=vals["passthrough"])
                report["result"]="completed" if done else "configure-or-api-timeout"
            finally:
                if b is not None:
                    b.close()
                for key,val in old.items():
                    if val is None:os.environ.pop(key,None)
                    else:os.environ[key]=val
    finally:
        server.shutdown()
        server.server_close()
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--browser",required=True)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--sidecar",type=pathlib.Path)
    parser.add_argument("--electron",type=pathlib.Path)
    args=parser.parse_args()
    try:
        session=None
        if args.sidecar is not None:
            path=args.sidecar.resolve()
            if not (path/"main.js").is_file():
                raise Unavailable("sidecar-not-found")
            exe=(args.electron or path/"node_modules/electron/dist/electron").resolve()
            if not exe.is_file():
                raise Unavailable("electron-not-found")
            assert_sidecar_stopped(path)
            session=collect([str(exe),"."],path)
        report=probe(args.browser,session,args.port)
    except Unavailable as e:
        report={"result":str(e),"playbackVerified":False}
    except Exception:
        # Never put SDK, CDP, HTTP, JSON or child exception text in logs.
        report={"result":"probe-failed","playbackVerified":False}
    print(json.dumps(report,sort_keys=True))

if __name__=="__main__":
    main()
