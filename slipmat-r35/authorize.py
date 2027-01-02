"""Official MusicKit consent check in a supported browser. No media or token export."""
import argparse,getpass,http.server,json,pathlib,re,resource,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent/'musickit-session-r30'))
from session import origin_gate
HTML = """<!doctype html><meta charset=utf-8><title>Slipmat R35 authorization check</title>
<h1>MusicKit authorization check</h1>
<p>This checks Apple authorization in this browser, not Blood playback. No music is requested.</p>
<button id="authorize" disabled>Authorize with Apple</button><p id="status">Loading official MusicKit SDK...</p>
<script>
const status=document.getElementById('status'),button=document.getElementById('authorize');
document.addEventListener('musickitloaded',async()=>{
 try {
  await MusicKit.configure({developerToken:DEVELOPER_TOKEN,app:{name:'Slipmat R35 authorization check',build:'35'}});
  const music=MusicKit.getInstance();
  status.textContent='SDK configured. Press Authorize with Apple.';
  button.disabled=false;
  button.onclick=async()=>{
   button.disabled=true;
   try {
    await music.authorize();
    if(!music.isAuthorized)throw Error('Not authorized');
    const response=await music.api.music('/v1/me/storefront');
    const data=response?.data?.data;
    if(!Array.isArray(data)||data.length!==1||data[0]?.type!=='storefronts'||typeof data[0]?.id!=='string')throw Error('Unexpected storefront response');
    status.textContent='Authorized storefront request passed in this browser. Blood playback remains unverified.';
   }catch(e){status.textContent='Apple authorization or storefront verification failed.';}
   finally{button.disabled=false;}
  };
 }catch(e){status.textContent='MusicKit configuration failed.';}
});
</script><script src="https://js-cdn.music.apple.com/musickit/v3/musickit.js" onerror="document.getElementById('status').textContent='SDK load failed'"></script>"""
def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8765);a=p.parse_args()
    if not 1<=a.port<=65535:p.error('invalid port')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    token=getpass.getpass('Registered, origin-scoped MusicKit developer token: ')
    origin=f'http://127.0.0.1:{a.port}'
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,16384}',token) or origin_gate(token,origin)!='origin-claim-matches':
        raise SystemExit('Token is invalid or not registered for this exact origin.')
    body=HTML.replace('DEVELOPER_TOKEN',json.dumps(token)).encode()
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            if self.path!='/' or self.headers.get('Host')!=f'127.0.0.1:{a.port}':
                self.send_error(404);return
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Content-Security-Policy',"frame-ancestors 'none'; media-src 'none'; object-src 'none'; base-uri 'none'")
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    with http.server.HTTPServer(('127.0.0.1',a.port),Handler) as server:
        print(f'Open {origin}/ in a supported browser. Ctrl+C to stop. Do not share the token.',flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
