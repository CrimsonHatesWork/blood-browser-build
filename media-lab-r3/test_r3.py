#!/usr/bin/env python3
"""Synthetic generated sample fixtures only; no internet or physical audio output."""
import fcntl
import io
import json
import os
import pathlib
import select
import shutil
import struct
import subprocess
import tempfile
import time
import wave

EXE = pathlib.Path(__file__).resolve().with_name("media-lab")

def run(args,code=0,env=None,pass_fds=()):
    p=subprocess.run([str(EXE),*map(str,args)],capture_output=True,text=True,timeout=15,env=env,pass_fds=pass_fds)
    assert p.returncode==code,(p.returncode,p.stderr)
    return p

def wav_bytes(rate,channels,width,raw):
    f=io.BytesIO()
    with wave.open(f,"wb") as w:
        w.setparams((channels,width,rate,0,"NONE","not compressed"))
        w.writeframes(raw)
    return f.getvalue()

def capture(path, temp, expected):
    dst=temp/"out.raw"
    dst.unlink(missing_ok=True)
    config=temp/"alsa.conf"
    config.write_text('pcm.null { type null }\npcm.capture { type file slave.pcm "null" file "'+str(dst)+'" format "raw" }\n')
    env=os.environ.copy();env["ALSA_CONFIG_PATH"]=str(config)
    run([path,"capture"],env=env)
    got=dst.read_bytes()
    assert got==expected,(len(got),len(expected))
    print("PASS exact 24-bit sample preservation across S32 output:",path.suffix)

def broker_test(fd):
    os.lseek(fd,100,os.SEEK_SET)
    with subprocess.Popen([str(EXE),f"fd:{fd}","null","--broker","7"],pass_fds=(fd,),
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        def req(s):
            p.stdin.write(s+b"\n");p.stdin.flush()
            assert select.select([p.stdout],[],[],5)[0],"broker timeout"
            v=json.loads(p.stdout.readline())
            assert v["generation"]==7 and v["drm"] is False and v["bits"]==32
            return v
        try:
            v=req(b"7 1 status")
            assert v["accepted"] and v["ok"] and v["state"]==1 and v["duration"]==480000
            assert os.lseek(fd,0,os.SEEK_CUR)==100
            assert req(b"7 2 play")["state"]==2
            assert req(b"7 3 pause")["state"]==3
            pos=req(b"7 4 status")["position"]
            time.sleep(.1)
            for bad in (b"6 9 play",b"7 3 play",b"7 5 open /etc/passwd",b"7 5 seek -1",b"7 5 seek 0\0",b"x"*300):
                v=req(bad);assert not v["accepted"] and not v["ok"] and v["position"]==pos
            v=req(b"7 5 seek 480001");assert v["accepted"] and not v["ok"] and v["position"]==pos
            assert req(b"7 6 seek 240000")["position"]==240000
            assert req(b"7 7 play")["state"]==2
            deadline=time.monotonic()+8;serial=8
            while True:
                v=req(f"7 {serial} status".encode());serial+=1
                if v["state"]==4:break
                assert v["state"]==2 and time.monotonic()<deadline,v
                time.sleep(.02)
            assert v["position"]==v["duration"]
            assert req(f"7 {serial} play".encode())["position"]==0
            assert req(f"7 {serial+1} quit".encode())["ok"]
            assert p.wait(timeout=5)==0
        finally:
            if p.poll() is None:p.kill()

with tempfile.TemporaryDirectory() as t:
    t=pathlib.Path(t)
    values=[0,1,-1,0x123456,-0x123456,0x7fffff,-0x800000,256,-257]*534
    raw=b"".join((v&0xffffff).to_bytes(3,"little") for v in values)
    expected=b"".join(struct.pack("<i",v<<8) for v in values)
    w=t/"sample.wav";w.write_bytes(wav_bytes(48000,1,3,raw))
    capture(w,t,expected)
    assert "PASS:" in run([w,"null","--self-test"]).stderr
    if shutil.which("ffmpeg"):
        f=t/"sample.flac"
        subprocess.run(["ffmpeg","-v","error","-i",str(w),"-c:a","flac",str(f)],check=True)
        capture(f,t,expected)
        assert "PASS:" in run([f,"null","--self-test"]).stderr
    else:print("SKIP FLAC: ffmpeg missing")
    fd=os.memfd_create("lab-synthetic",os.MFD_ALLOW_SEALING)
    try:
        content=wav_bytes(48000,2,2,bytes(480000*4))
        assert os.write(fd,content)==len(content)
        fcntl.fcntl(fd,getattr(fcntl,"F_ADD_SEALS",1033),15)
        assert fcntl.fcntl(fd,getattr(fcntl,"F_GET_SEALS",1034)) & 15 == 15
        broker_test(fd)
        print("PASS sealed inherited descriptor, unchanged parent offset, generation/serial gating, full IPC lifecycle")
    finally:os.close(fd)
    run([w,"null","--broker","7"],2)
    run(["fd:0","null","--broker","7"],2)
    run(["fd:99999","null","--broker","7"],3)
    fd=os.open(t,os.O_RDONLY)
    try:run([f"fd:{fd}","null","--broker","7"],3,pass_fds=(fd,))
    finally:os.close(fd)
    fd=os.open(w,os.O_PATH)
    try:run([f"fd:{fd}","null","--broker","7"],3,pass_fds=(fd,))
    finally:os.close(fd)
    print("PASS rejected pathname broker, invalid descriptors, directories and O_PATH")
