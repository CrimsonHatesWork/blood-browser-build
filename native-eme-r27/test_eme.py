"""Native browser EME fixture API test; no CDM, external service or media."""
import os,socket,fcntl,json,pathlib,signal,time,base64
class Browser:
    def __init__(self):
        self.a, a=socket.socketpair()
        self.b, b=socket.socketpair()
        self.a.settimeout(10);self.b.settimeout(10)
        fds=[fcntl.fcntl(x.fileno(),fcntl.F_DUPFD_CLOEXEC,10) for x in (a,b)]
        exe=str(pathlib.Path(os.environ['BLOOD_BROWSER']).resolve())
        ops=[(os.POSIX_SPAWN_DUP2,v,3+i) for i,v in enumerate(fds)]
        ops += [(os.POSIX_SPAWN_OPEN,i,'/dev/null',os.O_RDONLY if i==0 else os.O_WRONLY,0) for i in range(3)]
        self.pid=os.posix_spawn(exe,[exe,'--remote-debugging-pipe','--no-startup-window'],os.environ,file_actions=ops,setpgroup=0)
        for fd in fds:os.close(fd)
        a.close();b.close();self.n=0;self.pending=b''
    def call(self,method,params=None,sid=None):
        self.n+=1
        msg={'id':self.n,'method':method,'params':params or {}}
        if sid:msg['sessionId']=sid
        self.a.sendall(json.dumps(msg).encode()+b'\0')
        while True:
            while b'\0' not in self.pending:
                data=self.b.recv(8192)
                if not data:raise RuntimeError('Browser closed')
                self.pending+=data
                if len(self.pending)>6000000:raise RuntimeError('Frame limit')
            line,self.pending=self.pending.split(b'\0',1)
            r=json.loads(line)
            if r.get('id')!=self.n:continue
            if 'error' in r:raise RuntimeError('CDP rejected '+method)
            return r['result']
    def js(self,expr):
        r=self.call('Runtime.evaluate',{'expression':expr,'returnByValue':True},self.sid)
        if 'exceptionDetails' in r:raise RuntimeError('Browser evaluation failed')
        return r['result'].get('value')
    def close(self):
        os.killpg(self.pid,signal.SIGKILL);os.waitpid(self.pid,0)
        self.a.close();self.b.close()

CONFIG="""[{initDataTypes:['cenc'],audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}],sessionTypes:['temporary'],distinctiveIdentifier:'not-allowed',persistentState:'not-allowed'}]"""
def b64(x):
    return base64.b64encode(x).decode()
def main():
    b=Browser()
    try:
        t=b.call('Target.createTarget',{'url':'about:blank'})['targetId']
        b.sid=b.call('Target.attachToTarget',{'targetId':t,'flatten':True})['sessionId']
        def c(method,**params):return b.call('Blood.'+method,params,b.sid)
        def j(s):return b.js(s)
        def until(s):
            until=time.monotonic()+5
            while time.monotonic()<until:
                if j(s):return
                time.sleep(.05)
            raise AssertionError('Timed out on browser condition')
        def reject(method,**params):
            try:c(method,**params)
            except RuntimeError:return
            raise AssertionError('Invalid host input accepted')
        j("window.denied=false;navigator.requestMediaKeySystemAccess('com.widevine.alpha',"+CONFIG+").catch(e=>denied=e.name==='NotSupportedError');true")
        until('denied')
        c('emeEnable',epoch=17,system='org.slipmat.fixture')
        j("window.widevineDenied=false;navigator.requestMediaKeySystemAccess('com.widevine.alpha',"+CONFIG+").catch(e=>widevineDenied=e.name==='NotSupportedError');true")
        until('widevineDenied')
        j("window.persistentDenied=false;navigator.requestMediaKeySystemAccess('org.slipmat.fixture',[{initDataTypes:['cenc'],audioCapabilities:[{contentType:'audio/mp4; codecs=mp4a.40.2'}],sessionTypes:['persistent-license']}]).catch(e=>persistentDenied=e.name==='NotSupportedError');true")
        until('persistentDenied')
        j("window.ready=false;navigator.requestMediaKeySystemAccess('org.slipmat.fixture',"+CONFIG+").then(x=>{window.access=x;return x.createMediaKeys()}).then(x=>{window.keys=x;window.a=new Audio();return a.setMediaKeys(keys)}).then(()=>{window.sess=keys.createSession();window.ready=true});true")
        until('ready')
        assert j("access instanceof MediaKeySystemAccess && keys instanceof MediaKeys && sess instanceof MediaKeySession && a.mediaKeys===keys && sess.sessionId==='' && sess.keyStatuses.size===0 && access.getConfiguration().sessionTypes[0]==='temporary'")
        j("window.observed=[];window.genDone=false;window.msg=[];a.addEventListener('encrypted',e=>{observed.push(e.isTrusted && e instanceof MediaEncryptedEvent && e.initDataType==='cenc');sess.generateRequest(e.initDataType,e.initData).then(()=>genDone=true)});sess.addEventListener('message',e=>{observed.push(e.isTrusted && e instanceof MediaKeyMessageEvent && e.messageType==='license-request');msg=Array.from(new Uint8Array(e.message))});true")
        init=bytes.fromhex('00000020707373680000000000112233445566778899aabbccddeeff00000000')
        c('emeEncrypted',epoch=17,data=b64(init))
        until('observed.length===1')
        r=c('emeTake');assert r['op']=='generate' and base64.b64decode(r['data'])==init and r['epoch']==17
        assert c('emeTake')=={} and not j('genDone')
        ack=dict(epoch=r['epoch'],serial=r['serial'],ok=True,session='test-session',data=b64(b'fictional-request'),key='')
        reject('emeAck',**dict(ack,epoch=18));reject('emeAck',**dict(ack,serial=ack['serial']+1))
        c('emeAck',**ack);reject('emeAck',**ack)
        until("genDone && observed.length===2")
        assert j("observed.every(Boolean) && sess.sessionId==='test-session'") and bytes(json.loads(j('JSON.stringify(msg)')))==b'fictional-request'
        j("window.updateDenied=false;sess.update(Uint8Array.from([1,2,3])).catch(e=>updateDenied=true);true")
        r=c('emeTake');assert r['op']=='update' and base64.b64decode(r['data'])==b'\x01\x02\x03'
        c('emeAck',epoch=17,serial=r['serial'],ok=False)
        until('updateDenied')
        j("window.updated=false;sess.update(Uint8Array.from([4])).then(()=>updated=true);true")
        r=c('emeTake');assert r['op']=='update'
        reject('emeAck',epoch=17,serial=r['serial'],ok=True,key=b64(b'not-usable'))
        c('emeAck',epoch=17,serial=r['serial'],ok=True)
        until('updated')
        assert j('sess.keyStatuses.size===0')
        j("window.emeSessionClosed=false;window.closeDone=false;sess.closed.then(()=>emeSessionClosed=true);sess.close().then(()=>closeDone=true);true")
        r=c('emeTake');assert r['op']=='close' and not j('emeSessionClosed')
        c('emeAck',epoch=17,serial=r['serial'],ok=True)
        until('emeSessionClosed && closeDone')
        b.call('Page.navigate',{'url':'data:text/html,other'},b.sid)
        until("typeof window.sess==='undefined'")
        assert c('emeTake')=={}
        reject('emeEnable',epoch=18,system='org.slipmat.fixture')
        print('PASS native EME fixture: standard objects, trusted events, pending promises, rejection, close and navigation; no real key system advertised')
    finally:b.close()
if __name__=='__main__':main()
