"""Exercise the compiled daemon using the real frontend's newline JSON protocol."""
import json, os, pathlib, select, socket, subprocess, sys, tempfile, time

def main():
    daemon,browser,host=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:4])
    pipe="--pipe" in sys.argv[4:]
    tone="--tone-null" in sys.argv[4:]
    with tempfile.TemporaryDirectory(prefix="blood-ipc-") as td:
        path=td+"/blood-prototype.sock"
        env=dict(os.environ, SLIPMAT_BLOOD_PROTOTYPE_SOCKET=path, XDG_CONFIG_HOME=td+"/config",XDG_DATA_HOME=td+"/data",XDG_CACHE_HOME=td+"/cache")
        if tone:
            alsa=pathlib.Path(td)/"asound.conf"
            alsa.write_text("pcm.!default { type null }\n")
            env["ALSA_CONFIG_PATH"]=str(alsa)
        audio_args=["--audible"] if tone else []
        if pipe:
            parent,child=socket.socketpair()
            p=subprocess.Popen([daemon,"--blood-prototype-ipc-pipe",browser,host,*audio_args],env=env,stdin=child)
            child.close()
            parent.settimeout(15)
        else:
            p=subprocess.Popen([daemon,"--blood-prototype-ipc",browser,host,*audio_args],env=env)
        def connect():
            if pipe:return parent
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                s=socket.socket(socket.AF_UNIX)
                try:s.connect(path);s.settimeout(15);return s
                except OSError:
                    s.close()
                    if p.poll() is not None:raise RuntimeError("daemon exited")
                    time.sleep(.05)
            raise RuntimeError("daemon socket timed out")
        try:
            with connect() as s:
                f=s.makefile("rb")
                def send(req,**kw):s.sendall(json.dumps(dict(req=req,**kw)).encode()+b"\n")
                def read():
                    raw=f.readline();assert raw,"connection closed";return json.loads(raw)
                def wait(event,condition=lambda x:True):
                    for _ in range(20):
                        r=read()
                        if r["event"]==event and condition(r):return r
                    raise AssertionError("expected event not received: "+event)
                send("subscribe");a=wait("snapshot",lambda x:not x["playing"])
                assert a["duration_ms"]==12000 and a["title"]==("Synthetic 440 Hz test tone" if tone else "Synthetic silence fixture")
                send("stage");assert wait("stage")["stage"]=="prototype"
                send("queue");q=wait("queue");assert len(q["items"])==1 and q["position"]==0
                send("transport",cmd="play");wait("snapshot",lambda x:x["playing"])
                t=wait("snapshot",lambda x:x["playing"] and x["position_ms"]>0)
                send("transport",cmd="pause");a=wait("snapshot",lambda x:not x["playing"])
                assert a["position_ms"]>=t["position_ms"]
                # The daemon must not poll/broadcast while paused.
                assert not select.select([s],[],[],.7)[0]
                send("transport",cmd="seek",position_ms=5000)
                a=wait("snapshot",lambda x:x["position_ms"]==5000)
                assert not a["playing"]
                send("signIn");assert "unavailable" in wait("error")["detail"]
                send("search",query="not sent",filter="all",offset=0);assert wait("error")
                send("fetchAppleLyrics",generation=9,trackId="1")
                assert wait("appleLyrics")["ttml"] is None
                send("transport",cmd="playPause");wait("snapshot",lambda x:x["playing"])
                wait("snapshot",lambda x:x["position_ms"]>5000)
                # Finish the fixture and replay from the start.
                send("transport",cmd="seek",position_ms=11900)
                wait("snapshot",lambda x:x["playing"] and x["position_ms"]>=11900)
                wait("snapshot",lambda x:not x["playing"] and x["position_ms"]==12000)
                send("transport",cmd="play")
                wait("snapshot",lambda x:x["playing"] and x["position_ms"]<1000)
                if pipe:send("quit")
                # Disconnect while playing; the daemon pauses rather than
                # leaving audio running without its prototype client.
                f.close()
            if not pipe:
                with connect() as s:
                    s.sendall(b'{"req":"snapshot"}\n')
                    f=s.makefile("rb");a=json.loads(f.readline());assert not a["playing"]
                    s.sendall(b'{"req":"quit"}\n');f.close()
            assert p.wait(timeout=10)==0 and not pathlib.Path(path).exists()
            assert not pathlib.Path(td+"/config").exists()
            print(json.dumps({"ipcPassed":True,"actualSlipmatDaemon":True,"frontendWireProtocol":True,"stage":"prototype","playPauseSeek":True,"playingTicks":True,"replayAfterEnd":True,"pausedIdle":True,"queue":True,"rejectsAppleCommands":True,"disconnectPauses":not pipe,"listenerVerified":not pipe,"inheritedSocketpair":pipe,"cleanShutdown":True,"audibleToneFixture":tone,"physicalAudioVerified":False,"appleMusicVerified":False,"widevineVerified":False}))
        finally:
            if p.poll() is None:
                p.terminate();p.wait(timeout=10)
if __name__=="__main__":main()
