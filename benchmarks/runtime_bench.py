import os,time,subprocess,json,tempfile,statistics,psutil,urllib.request,sys,wave,select
from playwright.sync_api import sync_playwright
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
root=Path(os.environ.get("BLOOD_BENCH_BIN_DIR", Path.cwd())).resolve()
def snap(pid):
    items=[]
    try: procs=[psutil.Process(pid)]+psutil.Process(pid).children(recursive=True)
    except psutil.Error: return {}
    for p in procs:
        try:
            m=p.memory_full_info()
            cpu=p.cpu_times()
            items.append(dict(pid=p.pid,rss=m.rss,pss=m.pss,cpu=cpu.user+cpu.system))
        except (psutil.Error,OSError): pass
    return dict(processes=len(items),pss_mib=round(sum(x["pss"] for x in items)/2**20,2),rss_mib=round(sum(x["rss"] for x in items)/2**20,2),cpu_s=sum(x["cpu"] for x in items),cpu_by_pid={x["pid"]: x["cpu"] for x in items})
def sample(pid, seconds=3):
    t=time.monotonic(); first=snap(pid); rows=[first]
    while time.monotonic()-t<seconds:
        time.sleep(.2); rows.append(snap(pid))
    stable = set(first["cpu_by_pid"]) == set(rows[-1]["cpu_by_pid"])
    cpu = round((rows[-1]["cpu_s"]-first["cpu_s"])/(time.monotonic()-t)*100,2) if stable else None
    return dict(pss_median_mib=statistics.median(x["pss_mib"] for x in rows),pss_peak_mib=max(x["pss_mib"] for x in rows),rss_median_mib=statistics.median(x["rss_mib"] for x in rows),cpu_pct_one_core=cpu,processes=max(x["processes"] for x in rows))
result={}
with tempfile.TemporaryDirectory() as tmp:
  port=0
  import socket
  with socket.socket() as s: s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
  with open(root/"cdp.log","w") as log:
    start=time.monotonic()
    proc=subprocess.Popen([str(root/"blood-browser"),"serve","--cdp","--port",str(port),"--no-startup-window","--user-data-dir="+tmp],stdout=log,stderr=log)
    try:
      deadline=time.monotonic()+10
      while True:
        try: urllib.request.urlopen("http://127.0.0.1:%d/json/version"%port,timeout=.5).read(); break
        except Exception:
          if time.monotonic()>deadline: raise
          time.sleep(.025)
      result["cdp_ready_ms"]=round((time.monotonic()-start)*1000,2)
      with sync_playwright() as p:
        browser=p.chromium.connect_over_cdp("http://127.0.0.1:%d"%port)
        ctx=browser.contexts[0]
        result["no_page"]=sample(proc.pid)
        page=ctx.new_page()
        page.goto("about:blank")
        result["blank_tab"]=sample(proc.pid)
        html="<html><head><style>body{font-family:sans-serif} .row{display:flex;gap:10px;padding:4px;border-bottom:1px solid gray}</style></head><body><main>"+''.join(f'<div class="row"><span>Item {i}</span><button>Play</button></div>' for i in range(500))+"</main></body></html>"
        t=time.monotonic(); page.set_content(html); result["500_rows_load_ms"]=round((time.monotonic()-t)*1000,2)
        result["500_rows_idle"]=sample(proc.pid,5)
        result["500_rows_count"]=page.locator(".row").count()
        result["capabilities"]=page.evaluate("""async () => {let a=document.createElement('audio'); let play; try {await a.play();play='resolved'}catch(e){play=e.name};let eme;try {await navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{initDataTypes:['cenc'],audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}]}]);eme='resolved'}catch(e){eme=e.name}; return {Audio:typeof Audio,MediaSource:typeof MediaSource,AudioContext:typeof AudioContext,WebAssembly:typeof WebAssembly,fetch:typeof fetch,crypto:typeof crypto,WebSocket:typeof WebSocket,canPlayAAC:a.canPlayType('audio/mp4; codecs="mp4a.40.2"'),canPlayWav:a.canPlayType('audio/wav'),play,eme}}""")
        page.close()
        result["after_tab_close"]=sample(proc.pid,3)
        browser.close()
    finally:
      proc.terminate()
      try: proc.wait(timeout=5)
      except subprocess.TimeoutExpired:proc.kill();proc.wait()
    # Generate silence only for local synthetic media resource.
    path=Path(tmp)/"silence.wav"
    with wave.open(str(path),"wb") as w: w.setparams((2,3,48000,0,"NONE","not compressed")); w.writeframes(bytes(48000*6*20))
    fd=os.open(path,os.O_RDONLY)
    with subprocess.Popen([str(root/"media-lab"),f"fd:{fd}","null","--broker","7"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(fd,)) as p:
      def req(s):
        p.stdin.write((s+"\n").encode()); p.stdin.flush()
        if not select.select([p.stdout],[],[],5)[0]:raise RuntimeError("timeout")
        return json.loads(p.stdout.readline())
      try:
        result["media_status"]=req("7 1 status")
        result["media_idle"]=sample(p.pid,3)
        result["media_play"]=req("7 2 play")
        result["media_playing"]=sample(p.pid,5)
        result["media_position"]=req("7 3 status")
        req("7 4 quit");p.wait(timeout=5)
      finally:
        if p.poll() is None:p.kill()
        os.close(fd)
print(json.dumps(result,indent=2))
(Path.cwd()/"benchmark-results.json").write_text(json.dumps(result,indent=2)+"\n")
