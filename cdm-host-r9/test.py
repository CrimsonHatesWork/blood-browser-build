import json, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
probe = root/'cdm-probe'
fixture = root/'libabi-fixture.so'
def run(mode,path,ok,reason=None):
    p=subprocess.run([str(probe),mode,str(path)],capture_output=True,text=True,timeout=8)
    v=json.loads(p.stdout)
    assert (p.returncode==0)==ok, (p.returncode,p.stdout,p.stderr)
    assert v['initialized']==ok and not v['playbackVerified'],v
    if ok:
        assert v['fixture'] and not v['widevineVerified'] and v['abi']==10,v
        assert v['sessionFixtureVerified'] == (mode == '--session-fixture'),v
    if reason:
        assert reason in v['reason'],v
    print(v)
run('--abi-fixture',fixture,True)
run('--session-fixture',fixture,True)
run('--licensed-cdm',fixture,False,'rejected')
run('--licensed-cdm',root/'missing.so',False,'regular file')
run('--licensed-cdm',Path('/bin/true'),False,'loader rejected')
run('--unexpected',fixture,False,'unknown')
print('PASS CDM ABI initialization, callback timers, and refusal paths')
