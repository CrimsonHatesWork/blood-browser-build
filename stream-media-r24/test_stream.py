"""Feed a generated clear AAC fixture in phases; require ALSA progress prior to EOF."""
import os, pathlib, selectors, struct, subprocess, sys, time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'native-mse-r23'))
from fixture import make_fixture,verify_boxes

def chunks(f):
    at=0;parts=[]
    while at<len(f):
        n,k=struct.unpack_from('>I4s',f,at)
        parts.append((k,f[at:at+n]));at+=n
    return parts

def test():
    data=make_fixture();assert verify_boxes(data)==5
    boxes=chunks(data)
    # Explicitly allow only the exact locally generated fixture.
    early=b''.join(v for _,v in boxes[:6]);late=b''.join(v for _,v in boxes[6:])
    assert early+late==data and late
    direct=os.environ.get('R24_DECODER')
    if direct:
        process=subprocess.Popen([direct],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        sink=process
    else:
        process=subprocess.Popen(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-probesize','2048','-analyzeduration','0','-protocol_whitelist','pipe','-f','mov','-i','pipe:0','-f','s16le','pipe:1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        sink=subprocess.Popen([os.environ['R24_SINK']],stdin=process.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        process.stdout.close()
    sel=selectors.DefaultSelector();sel.register(sink.stdout,selectors.EVENT_READ)
    pending=bytearray(); last=0; ended=False
    def next_status(timeout):
        deadline=time.monotonic()+timeout
        while b'\n' not in pending:
            remaining=deadline-time.monotonic()
            assert remaining>0 and sel.select(remaining),'No progress before deadline'
            part=os.read(sink.stdout.fileno(),1024)
            assert part,'Sink closed unexpectedly'
            pending.extend(part)
            assert len(pending)<4096
        raw,_,rest=pending.partition(b'\n');pending[:]=rest
        event,n=raw.decode().split(); n=int(n)
        assert event in ('progress','end') and n>=0
        return event,n
    try:
        for i in range(0,len(early),37):
            process.stdin.write(early[i:i+37]);process.stdin.flush()
        # Deliberately withhold the remaining fragments AND EOF.
        event,n=next_status(10)
        assert event=='progress' and 8192<=n<192000,(event,n)
        last=n
        print(f'PASS {n} PCM frames submitted to ALSA null before remaining fragments or EOF',flush=True)
        for i in range(0,len(late),37):
            process.stdin.write(late[i:i+37]);process.stdin.flush()
        process.stdin.close()
        while not ended:
            event,n=next_status(10);assert n>=last
            last=n;ended=event=='end'
        assert 192000<=last<=194048
        assert process.wait(timeout=5)==0
        assert sink.wait(timeout=5)==0
        print(f'PASS {last} total decoded frames; no full-track PCM spool',flush=True)
    finally:
        for p in {process,sink}:
            if p.poll() is None:p.kill()
            p.wait(timeout=5)
        sel.close()

if __name__=='__main__':test()
