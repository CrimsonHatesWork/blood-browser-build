"""R36: explicit MusicKit consent, then authorized read-only metadata through Blood.

No account credentials are collected. No audio, license, or media URL requested.
The handoff is a one-use loopback callback, not an Electron profile import.
"""
import argparse, getpass, http.server, json, os, pathlib, re, resource, secrets, sys, tempfile, threading, time
ROOT=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'musickit-session-r30'))
sys.path.insert(0,str(ROOT/'native-eme-r27'))
from session import origin_gate
from test_eme import Browser

APPLE_API='https://api.music.apple.com'
MAX_TOKEN=16384
def valid_token(v):
    return isinstance(v,str) and 0<len(v)<=MAX_TOKEN and all(32<ord(c)<127 for c in v)
def script_json(v):
    return json.dumps(v,ensure_ascii=True).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')

CONSENT="""<!doctype html><meta charset="utf-8"><title>Slipmat R36 authorization</title>
<h1>Authorize Slipmat R36</h1>
<p>Apple handles sign-in. This transfers the resulting Music User Token to the local Blood process for a read-only account and library metadata check. It never requests music playback.</p>
<button id="allow" disabled>Authorize and send locally</button><p id="status">Loading MusicKit...</p>
<script>
const status=document.getElementById('status'),button=document.getElementById('allow');
document.addEventListener('musickitloaded',async()=>{
 try {
  await MusicKit.configure({developerToken:DEV_TOKEN,app:{name:'Slipmat R36',build:'36'}});
  const music=MusicKit.getInstance();
  status.textContent='Ready. Authorize using Apple.';
  button.disabled=false;
  button.onclick=async()=>{
   button.disabled=true;
   try {
    const token=await music.authorize();
    if(!music.isAuthorized||typeof token!=='string'||!token)throw Error('Not authorized');
    const response=await fetch(CALLBACK,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});
    if(!response.ok)throw Error('Local transfer failed');
    status.textContent='Consent received. Return to the terminal. You may close this tab.';
   }catch(_){ status.textContent='Authorization or local transfer failed.';button.disabled=false; }
  };
 }catch(_){status.textContent='MusicKit configuration failed.';}
});
</script>
<script src="https://js-cdn.music.apple.com/musickit/v3/musickit.js" onerror="document.getElementById('status').textContent='MusicKit SDK load failed'"></script>"""

class ConsentServer(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port,developer):
        self.developer=developer
        self.nonce=secrets.token_urlsafe(32)
        self.blood_nonce=secrets.token_urlsafe(32)
        self.ready=threading.Event()
        self.lock=threading.Lock()
        self.token=None
        super().__init__(('127.0.0.1',port),Handler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
    @property
    def consent_path(self):return '/consent/'+self.nonce
    @property
    def callback(self):return '/callback/'+self.nonce
    @property
    def blood_path(self):return '/blood/'+self.blood_nonce
    def consume(self):
        with self.lock:
            token=self.token
            self.token=None
            return token

class Handler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(5)
    def log_message(self,*_):pass
    def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def reply(self,code,body=b'',content='text/plain; charset=utf-8',csp=None):
        self.send_response(code)
        self.send_header('Content-Type',content)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        if csp:self.send_header('Content-Security-Policy',csp)
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if not self.local():return self.reply(404)
        if secrets.compare_digest(self.path,self.server.consent_path) and not self.server.ready.is_set():
            page=re.sub(r'\b(?:DEV_TOKEN|CALLBACK)\b',lambda m:script_json({'DEV_TOKEN':self.server.developer,'CALLBACK':self.server.callback}[m.group()]),CONSENT)
            return self.reply(200,page.encode(),'text/html; charset=utf-8',"frame-ancestors 'none'; object-src 'none'; media-src 'none'; base-uri 'none'")
        if secrets.compare_digest(self.path,self.server.blood_path):
            return self.reply(200,b'<!doctype html><title>R36 metadata-only Blood session</title>','text/html; charset=utf-8',"default-src 'none'; connect-src https://api.music.apple.com; frame-ancestors 'none'; media-src 'none'")
        self.reply(404)
    def do_POST(self):
        if not self.local() or not secrets.compare_digest(self.path,self.server.callback):return self.reply(404)
        if self.headers.get('Origin')!=self.server.origin:return self.reply(403)
        if self.headers.get('Content-Type')!='application/json':return self.reply(415)
        try:n=int(self.headers.get('Content-Length','0'))
        except ValueError:return self.reply(400)
        if not 0<n<=MAX_TOKEN+32:return self.reply(413)
        try:
            data=json.loads(self.rfile.read(n))
            token=data.get('token') if isinstance(data,dict) else None
        except (ValueError,UnicodeError):return self.reply(400)
        if not valid_token(token):return self.reply(400)
        with self.server.lock:
            if self.server.ready.is_set():return self.reply(409)
            self.server.token=token
            self.server.ready.set()
        self.reply(204)

CAPS="""async function capability(){
 const contentType='audio/mp4; codecs="mp4a.40.2"';
 const result={secureContext:window.isSecureContext===true,emeApi:typeof navigator.requestMediaKeySystemAccess==='function',
 mseApi:typeof MediaSource==='function',mseAudio:false,widevineCenc:false,widevineCbcs:false};
 try{result.mseAudio=MediaSource.isTypeSupported(contentType)===true}catch(_){}
 for(const scheme of ['cenc','cbcs']){
  try{
   const a=await navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{
    initDataTypes:['cenc'],audioCapabilities:[{contentType,encryptionScheme:scheme}],
    sessionTypes:['temporary'],distinctiveIdentifier:'not-allowed',persistentState:'not-allowed'}]);
   const c=a.getConfiguration();
   result[scheme==='cenc'?'widevineCenc':'widevineCbcs']=a.keySystem==='com.widevine.alpha'&&c.audioCapabilities?.some(x=>x.encryptionScheme===scheme)===true;
  }catch(_){}
 }
 return result;
}"""

# No raw response, user identity, library rows, media href, or token leaves Blood.
# The same application origin is preserved between official consent and the fetch.
def metadata_js(developer,user,api=APPLE_API):
    template="""(async()=>{
 let result={storefrontVerified:false,libraryVerified:false,libraryPageCount:0,storefrontStatus:0,libraryStatus:0};
 try{
 const headers={Authorization:'Bearer '+DEV,'Music-User-Token':USER};
 async function get(path){const r=await fetch(API+path,{headers,credentials:'omit',redirect:'error',cache:'no-store'}); return [r.status,r.ok?await r.json():null]}
 const [status,storefront]=await get('/v1/me/storefront');
 result.storefrontStatus=status;
 result.storefrontVerified=Array.isArray(storefront?.data)&&storefront.data.length===1&&storefront.data[0]?.type==='storefronts'&&typeof storefront.data[0]?.id==='string';
 if(result.storefrontVerified){
 const [code,library]=await get('/v1/me/library/songs?limit=1');
 result.libraryStatus=code;
 result.libraryVerified=Array.isArray(library?.data)&&library.data.length<=1&&library.data.every(x=>x.type==='library-songs'&&typeof x.id==='string');
 if(result.libraryVerified)result.libraryPageCount=library.data.length;
 }
 }catch(_){result.requestFailed=true}
 return result;
})()"""
    return re.sub(r"\b(?:DEV|USER|API)\b",lambda m:script_json({"DEV":developer,"USER":user,"API":api}[m.group()]),template)

def run_js(b,expression,timeout=30):
    # Deliberately don't include exception text or any source expression in output.
    b.js("window.r36Done=false;window.r36Result=null;("+expression+").then(x=>{r36Result=x;r36Done=true},()=>{r36Done=true});true")
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        if b.js('r36Done===true'):
            return json.loads(b.js('JSON.stringify(r36Result)'))
        time.sleep(.1)
    raise RuntimeError('operation timeout')

def blood_check(browser,server,user=None):
    old={k:os.environ.get(k) for k in ('HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME','BLOOD_BROWSER')}
    with tempfile.TemporaryDirectory(prefix='r36-blood-',dir='/dev/shm') as tmp:
        for k in list(old)[:-1]:os.environ[k]=tmp
        os.environ['BLOOD_BROWSER']=str(pathlib.Path(browser).resolve())
        b=None
        try:
            b=Browser()
            target=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
            b.sid=b.call('Target.attachToTarget',{'targetId':target,'flatten':True})['sessionId']
            b.call('Page.navigate',{'url':server.origin+server.blood_path},b.sid)
            if b.js('location.origin')!=server.origin:raise RuntimeError('origin mismatch')
            report={'originVerified':True,'capabilities':run_js(b,'('+CAPS+')()'),'consentReceived':user is not None,'authenticationVerified':False,'playbackVerified':False}
            if user is not None:
                meta=run_js(b,metadata_js(server.developer,user))
                report['metadata']=meta
                report['authenticationVerified']=meta.get('storefrontVerified') is True and meta.get('libraryVerified') is True
            return report
        finally:
            if b is not None:b.close()
            for k,v in old.items():
                if v is None:os.environ.pop(k,None)
                else:os.environ[k]=v

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--browser',required=True)
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--timeout',type=int,default=300)
    parser.add_argument('--capabilities-only',action='store_true')
    a=parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if not 1<=a.port<=65535 or not 1<=a.timeout<=900:parser.error('invalid port or timeout')
    dev=None if a.capabilities_only else getpass.getpass('Registered MusicKit developer token (local only): ')
    origin=f'http://127.0.0.1:{a.port}'
    if not a.capabilities_only and (not valid_token(dev) or origin_gate(dev,origin)!='origin-claim-matches'):
        print(json.dumps({'result':'developer-token-not-authorized-for-origin','authenticationVerified':False,'playbackVerified':False}));return 2
    try:
        with ConsentServer(a.port,dev) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                if a.capabilities_only:return print(json.dumps(blood_check(a.browser,server),sort_keys=True))
                print('Open this URL in your supported browser and authorize through Apple:\n'+server.origin+server.consent_path,file=sys.stderr,flush=True)
                if not server.ready.wait(a.timeout):raise TimeoutError
                token=server.consume()
                if not token:raise RuntimeError('no consent')
                print(json.dumps(blood_check(a.browser,server,token),sort_keys=True))
            finally:server.shutdown();thread.join()
    except (Exception,KeyboardInterrupt):
        print(json.dumps({'result':'authorization-or-browser-check-failed','authenticationVerified':False,'playbackVerified':False}));return 1
if __name__=='__main__':sys.exit(main())
