"""Actual Blood Browser -> existing trusted CDP test interface -> Rust -> Blood R3.
Python is only the test driver; Rust owns and supervises the native player.
"""
import asyncio
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from playwright.async_api import async_playwright

R4 = Path(__file__).resolve().parents[2] / "media-bridge-r4"
sys.path.insert(0, str(R4))
from cdp_bridge import CDPBridge
from bridge import BridgeError
BIN = Path(os.environ["BLOOD_BENCH_BIN_DIR"]).resolve()

class RustDriver:
    def __init__(self, source):
        self.p = subprocess.Popen([str(BIN/"rust-media-bridge"),str(BIN/"media-lab"),"null","fixture",str(source)],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    def request(self, r):
        op=r.get("op")
        if op=="load" and set(r)=={"op","source"} and isinstance(r["source"],str) and r["source"].isalnum():
            cmd=f"load {r['source']}"
        elif op in ("play","pause","status","seek") and type(r.get("generation")) is int:
            if op=="seek" and set(r)=={"op","generation","frame"} and type(r["frame"]) is int:
                cmd=f"seek {r['generation']} {r['frame']}"
            elif op!="seek" and set(r)=={"op","generation"}:
                cmd=f"{op} {r['generation']}"
            else:raise BridgeError("bad request")
        else:raise BridgeError("bad request")
        self.p.stdin.write((cmd+"\n").encode());self.p.stdin.flush()
        if not select.select([self.p.stdout],[],[],4)[0]:raise BridgeError("native timeout")
        s=json.loads(self.p.stdout.readline())
        if not s.get("ok"):raise BridgeError("Rust bridge rejected request")
        return s
    def close(self):
        if self.p.poll() is None:
            self.p.stdin.close()
            try:self.p.wait(timeout=4)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()

async def main():
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);path=d/"fixture.wav"
        with wave.open(str(path),"wb") as w:
            w.setparams((1,2,48000,0,"NONE","not compressed"))
            for _ in range(30):w.writeframes(bytes(96000))
        bridge=RustDriver(path)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        proc=subprocess.Popen([str(BIN/"blood-browser"),"serve","--cdp","--port",str(port),"--no-startup-window"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            deadline=time.monotonic()+10
            while True:
                try:urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",timeout=.2).read();break
                except Exception:
                    assert time.monotonic()<deadline
                    await asyncio.sleep(.025)
            async with async_playwright() as pw:
                browser=await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                page=await browser.contexts[0].new_page();await page.goto("about:blank")
                cdp=CDPBridge(page,bridge);await cdp.install()
                async def call(expr):return await asyncio.wait_for(page.evaluate(expr),8)
                assert (await call("mediaBridge.load('fixture')"))["duration"]==1440000
                assert (await call("mediaBridge.play()"))["state"]==2
                assert (await call("mediaBridge.pause()"))["state"]==3
                assert (await call("mediaBridge.seek(48000)"))["position"]==48000
                assert await call("mediaBridge.load('unknown').then(()=>false,()=>true)")
                assert await call("mediaBridge.seek(-1).then(()=>false,()=>true)")
                assert (await call("mediaBridge.status()"))["position"]==48000
                print("PASS actual Blood Browser -> Rust native supervisor -> Blood R3 load/play/pause/seek/status")
                # This is explicitly not yet the browser's native HTML media API.
                assert await call("new Audio().play().then(()=>false,e=>e.name==='NotSupportedError')")
                print("CONFIRMED upstream HTMLMediaElement.play remains unimplemented")
                await page.goto("data:text/html,closed")
                await cdp.close()
                assert bridge.p.poll() is not None
                print("PASS navigation closes Rust supervisor and its owned Blood media host")
                await browser.close()
        finally:
            bridge.close()
            proc.terminate()
            try:proc.wait(timeout=3)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=="__main__":asyncio.run(main())
