"""End-to-end regression using actual compiled Blood Browser and R3 host.
All sound is synthetic silence routed to ALSA null; no network music.
"""
import asyncio
import os
import socket
import subprocess
import tempfile
import time
import urllib.request
import wave
from pathlib import Path
from playwright.async_api import async_playwright
from bridge import Bridge, BridgeError, MAX_BYTES
from cdp_bridge import CDPBridge

BIN = Path(os.environ["BLOOD_BENCH_BIN_DIR"]).resolve()
def fixture(path, seconds):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 3, 48000, 0, "NONE", "not compressed"))
        for _ in range(seconds):
            w.writeframes(bytes(48000*3))

def reject(f):
    try:
        f()
    except BridgeError:
        return
    raise AssertionError("operation unexpectedly accepted")

async def main():
    with tempfile.TemporaryDirectory() as directory:
        d=Path(directory)
        fixture(d/"a.wav",30)
        fixture(d/"b.wav",12)
        (d/"large.wav").touch()
        os.truncate(d/"large.wav",MAX_BYTES+1)
        (d/"symlink.wav").symlink_to(d/"a.wav")
        os.mkfifo(d/"fifo.wav")
        sources={"a":d/"a.wav","b":d/"b.wav","large":d/"large.wav","link":d/"symlink.wav","fifo":d/"fifo.wav"}
        bridge=Bridge(BIN/"media-lab",sources)
        try:
            for source in ("/etc/passwd","large","link","fifo"):
                reject(lambda: bridge.load(source))
            assert bridge.proc is None
            print("PASS rejected unknown, oversized, symlink and FIFO resources")
            v=bridge.load("a")
            assert v["state"]==1 and v["duration"]==30*48000
            old=bridge.proc
            assert bridge.request({"op":"seek","generation":1,"frame":48000})["position"]==48000
            reject(lambda:bridge.request({"op":"seek","generation":1,"frame":-1}))
            v=bridge.load("b")
            assert v["generation"]==2 and old.poll() is not None
            reject(lambda:bridge.request({"op":"play","generation":1}))
            assert bridge.request({"op":"status","generation":2})["state"]==1
            bridge.close()
            print("PASS private bounded FD acquisition, source replacement, stale generation and validated seek")
            # Fresh independent browser session and bridge.
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            proc=subprocess.Popen([str(BIN/"blood-browser"),"serve","--cdp","--port",str(port),"--no-startup-window","--user-data-dir="+str(d/"profile")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                deadline=time.monotonic()+10
                while True:
                    try: urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",timeout=.2).read();break
                    except Exception:
                        assert time.monotonic()<deadline
                        await asyncio.sleep(.025)
                async with async_playwright() as pw:
                    browser=await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                    page=await browser.contexts[0].new_page()
                    await page.goto("about:blank")
                    cdp=CDPBridge(page,bridge)
                    await cdp.install()
                    async def call(expression):
                        return await asyncio.wait_for(page.evaluate(expression),timeout=8)
                    v=await call("mediaBridge.load('a')")
                    assert v["state"]==1 and v["duration"]==1440000
                    v=await call("mediaBridge.play()")
                    assert v["state"]==2
                    v=await call("mediaBridge.pause()")
                    assert v["state"]==3
                    v=await call("mediaBridge.seek(240000)")
                    assert v["position"]==240000
                    v=await call("mediaBridge.status()")
                    assert v["position"]==240000 and v["state"]==3
                    assert await call("mediaBridge.load('/etc/passwd').then(()=>false,()=>true)")
                    assert await call("mediaBridge.seek(-1).then(()=>false,()=>true)")
                    old=bridge.proc
                    v=await call("mediaBridge.load('b')")
                    assert v["duration"]==576000 and old.poll() is not None
                    print("PASS real Blood page -> CDP binding -> native host load/play/pause/seek/status and source replacement")
                    failed=bridge.proc
                    failed.kill();failed.wait()
                    assert await call("mediaBridge.status().then(()=>false,()=>true)")
                    assert bridge.proc is None
                    assert (await call("mediaBridge.load('a')"))["state"]==1
                    print("PASS host death is rejected, never reported as successful; reload recovers")
                    old=bridge.proc
                    await page.goto("data:text/html,revoked")
                    await asyncio.sleep(.2)
                    await cdp.close()
                    assert cdp.revoked and old.poll() is not None and bridge.proc is None
                    assert await page.evaluate("typeof window.__nativeAudio")=="undefined"
                    print("PASS navigation revokes the binding and terminates native host")
                    await browser.close()
            finally:
                proc.terminate()
                try: proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        finally:
            bridge.close()
if __name__=="__main__":
    asyncio.run(main())
