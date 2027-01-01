"""Exercise the actual slipmatd binary, isolated fixture only; no account access."""
import json, pathlib, select, subprocess, sys, time

def children(pid):
    result=set()
    for task in pathlib.Path(f'/proc/{pid}/task').glob('*/children'):
        try:result.update(int(x) for x in task.read_text().split())
        except OSError:pass
    # Some sandbox procfs implementations omit task/children.
    for proc in pathlib.Path('/proc').glob('[0-9]*/status'):
        try:
            if next(v for v in proc.read_text().splitlines() if v.startswith('PPid:')).split()[1]==str(pid):
                result.add(int(proc.parent.name))
        except (OSError,StopIteration):pass
    return list(result)
def memory(pid):
    todo=[pid]; done=set();out=[]
    while todo:
        p=todo.pop()
        if p in done:continue
        done.add(p);todo.extend(children(p))
        try:
            name=pathlib.Path(f'/proc/{p}/comm').read_text().strip()
            line=next(x for x in pathlib.Path(f'/proc/{p}/smaps_rollup').read_text().splitlines() if x.startswith('Pss:'))
            out.append({'name':name,'pssMiB':round(int(line.split()[1])/1024,2)})
        except (OSError,StopIteration):pass
    return out

def main():
    daemon,browser,host=sys.argv[1:4]
    p=subprocess.Popen([daemon,'--blood-prototype',browser,host],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
    def read():
        assert select.select([p.stdout],[],[],15)[0], 'daemon reply timed out'
        line=p.stdout.readline(); assert line,'daemon died'; r=json.loads(line)
        assert r['backend']=='blood-fixture' and r['synthetic'] and not r['appleMusicVerified'] and not r['widevineVerified']; return r
    def cmd(s):p.stdin.write(s+'\n');p.stdin.flush();return read()
    try:
        ready=read();assert ready['state']=='paused' and ready['durationMs']==12000 and ready['queueLength']==1,ready
        assert cmd('play')['state']=='playing'
        time.sleep(.5);playing=cmd('status');assert playing['state']=='playing' and playing['positionMs']>0,playing
        measurements=memory(p.pid)
        assert cmd('pause')['state']=='paused'
        before=cmd('status')['positionMs'];time.sleep(.2);assert cmd('status')['positionMs']==before
        seek=cmd('seek 5000');assert seek['positionMs']==5000,seek
        assert cmd('toggle')['state']=='playing'
        time.sleep(.25);assert cmd('status')['positionMs']>5000
        assert cmd('pause')['state']=='paused';p.stdin.write('quit\n');p.stdin.flush();assert p.wait(timeout=10)==0
        print(json.dumps({'prototypePassed':True,'actualSlipmatDaemon':True,'synthetic':True,'appleMusicVerified':False,'widevineVerified':False,'processPss':measurements,'sampledTotalPssMiB':round(sum(x['pssMiB'] for x in measurements),2),'fullProcessTreeSampled':{'slipmatd','blood-browser','media-lab'}.issubset({x['name'] for x in measurements})}))
    finally:
        if p.poll() is None:p.terminate();p.wait(timeout=5)
if __name__=='__main__':main()
