"""Real daemon + Blood + native PCM worker; only generated fixture tracks."""
import json,os,socket,subprocess,sys,time

def test(daemon,browser,worker):
    a,z=socket.socketpair()
    p=subprocess.Popen([daemon,browser,worker,'--pipe'],stdin=z,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    z.close();a.settimeout(8);f=a.makefile('rb')
    def send(**x):a.sendall(json.dumps(x).encode()+b'\n')
    def receive(wanted):
        end=time.monotonic()+8
        while time.monotonic()<end:
            line=f.readline()
            if not line:raise RuntimeError('daemon disconnected')
            r=json.loads(line)
            if r['event']==wanted:return r
            if r['event']=='error':raise RuntimeError(r['detail'])
        raise RuntimeError('event timed out')
    def req(event='snapshot',**x):send(**x);return receive(event)
    def transport(cmd,**kw):return req(req='transport',cmd=cmd,**kw)
    def wait_track(id):
        end=time.monotonic()+7
        while time.monotonic()<end:
            s=req(req='snapshot')
            if s['track_id']==id and s['playing'] and s['position_ms']<1500:return s
            time.sleep(.1)
        raise AssertionError(('expected playing',id,s))
    try:
        assert req(req='snapshot')['track_id']=='fixture-a'
        assert req('queue',req='queue')['position']==0
        transport('setRepeat',mode='one')
        assert transport('play')['playing']
        transport('seek',position_ms=3800)
        time.sleep(.6);wait_track('fixture-a')
        transport('setRepeat',mode='none')
        transport('seek',position_ms=3800);wait_track('fixture-b')
        req(req='setAutoplay',enabled=True)
        transport('seek',position_ms=4800);wait_track('fixture-c')
        transport('setRepeat',mode='all')
        transport('seek',position_ms=5800);wait_track('fixture-a')
        transport('pause')
        req(req='enqueue',ids=['fixture-a'],next=True)
        assert len(req('queue',req='queue')['items'])==4
        req(req='moveInQueue',**{'from':0,'to':2})
        assert req('queue',req='queue')['position']==2
        req(req='removeFromQueue',index=2)
        assert len(req('queue',req='queue')['items'])==3
        assert req(req='clearQueue')['track_id'] is None
        send(req='play',ids=['123456789'],index=0)
        assert 'fixture' in receive('error')['detail']
        send(req='quit')
        assert p.wait(timeout=5)==0
        print('PASS actual Blood/native sink IPC: repeat one, repeat all, autoplay, seek, enqueue, move, remove, clear, reject catalog')
    finally:
        f.close();a.close()
        if p.poll() is None:p.kill();p.wait()
        if p.returncode:print(p.stderr.read().decode(),file=sys.stderr)
if __name__=='__main__':test(*map(os.path.abspath,sys.argv[1:]))
