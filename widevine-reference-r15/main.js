// Supported reference host only. All media is generated locally by CI.
// No Apple Music account, third-party content, keys or license bytes logged.
const {app, BrowserWindow, components} = require('electron');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const profile = process.env.CDM_BASELINE_PROFILE;
const media = process.env.WV_SYNTHETIC_FIXTURE;
if (!profile || !media || !path.isAbsolute(profile) || !path.isAbsolute(media))
  throw Error('isolated profile and generated fixture required');
app.setPath('userData', profile);
const LIMIT = 512 * 1024;
const TEST_SERVER = 'https://proxy.uat.widevine.com/proxy?provider=widevine_test';
let server, win;
let licensed = 0;
function timeout(promise, ms, label) {
  let timer;
  return Promise.race([promise, new Promise((_,reject)=>{
    timer=setTimeout(()=>reject(Error(label)),ms);
  })]).finally(()=>clearTimeout(timer));
}
async function readBounded(stream, cap) {
  const chunks=[]; let size=0;
  for await (const chunk of stream) {
    const bytes=Buffer.from(chunk);
    size+=bytes.length;
    if(size>cap) throw Error('bounded transfer rejected');
    chunks.push(bytes);
  }
  return Buffer.concat(chunks);
}
async function serve(req,res) {
  res.setHeader('Cache-Control','no-store');
  const origin='http://127.0.0.1:'+server.address().port;
  if(req.headers.host!=='127.0.0.1:'+server.address().port) {
    res.writeHead(403).end();return;
  }
  if(req.method==='GET' && req.url==='/') {
    res.setHeader('Content-Type','text/html');
    res.setHeader('Content-Security-Policy',"default-src 'none'; media-src blob:; connect-src 'self'");
    res.end('<!doctype html><title>Local generated Widevine test</title><audio></audio>');return;
  }
  if(req.method==='GET' && req.url==='/fixture.mp4') {
    const data=fs.readFileSync(media);
    if(data.length>LIMIT || !data.includes(Buffer.from('pssh')) || !data.includes(Buffer.from('tenc')))
      throw Error('not the expected generated encrypted fixture');
    res.setHeader('Content-Type','audio/mp4');res.end(data);return;
  }
  if(req.method==='POST' && req.url==='/license' && req.headers.origin===origin && licensed<3) {
    const body=await readBounded(req,LIMIT);
    if(!body.length) throw Error('empty request');
    licensed++;
    // Only the explicitly documented development endpoint, no redirects,
    // arbitrary URLs, cookies, authentication headers, or user credentials.
    const reply=await fetch(TEST_SERVER,{
      method:'POST',body,headers:{'Content-Type':'application/octet-stream'},
      redirect:'error',signal:AbortSignal.timeout(20000)
    });
    if(!reply.ok || !reply.body) {
      console.log('Development license endpoint HTTP status:',reply.status);
      res.writeHead(502).end();return;
    }
    const response=await readBounded(reply.body,LIMIT);
    res.setHeader('Content-Type','application/octet-stream');res.end(response);return;
  }
  res.writeHead(404).end();
}
async function run() {
  await app.whenReady();
  await timeout(components.whenReady(),120000,'component updater timeout');
  server=http.createServer((req,res)=>serve(req,res).catch(()=>{
    if(!res.headersSent) res.writeHead(502);
    res.end();
  }));
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)});
  win=new BrowserWindow({show:false,webPreferences:{contextIsolation:true,nodeIntegration:false,sandbox:true}});
  await win.loadURL('http://127.0.0.1:'+server.address().port);
  const result=await timeout(win.webContents.executeJavaScript(`(async()=>{
    const out={stage:'access',encrypted:false,licenseAccepted:false,usable:false,playedSeconds:0,widevinePlayback:false};
    let session, url;
    const audio=document.querySelector('audio');
    try {
      const access=await navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{
        initDataTypes:['cenc'],sessionTypes:['temporary'],
        audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}]
      }]);
      const keys=await access.createMediaKeys();
      await audio.setMediaKeys(keys);
      session=keys.createSession('temporary');
      const ready=new Promise((resolve,reject)=>{
        session.addEventListener('message',async event=>{
          try {
            out.stage='license';
            const response=await fetch('/license',{method:'POST',body:event.message,
              headers:{'Content-Type':'application/octet-stream'}});
            if(!response.ok) throw Error('test license HTTP '+response.status);
            await session.update(await response.arrayBuffer());
            out.licenseAccepted=true;
          }catch(e){reject(e)}
        });
        session.addEventListener('keystatuseschange',()=>{
          if([...session.keyStatuses.values()].includes('usable')) {out.usable=true;resolve()}
        });
        audio.addEventListener('encrypted',async event=>{
          if(out.encrypted)return;
          out.encrypted=true;out.stage='generateRequest';
          try {await session.generateRequest(event.initDataType,event.initData)}
          catch(e){reject(e)}
        });
        audio.addEventListener('error',()=>reject(Error('media error '+audio.error?.code)));
      });
      // Attach a rejection handler immediately: encrypted/event errors can
      // arrive before the SourceBuffer append completes.
      ready.catch(()=>{});
      const source=new MediaSource();
      url=URL.createObjectURL(source);
      audio.src=url;
      audio.muted=true;
      out.stage='sourceopen';
      await new Promise(resolve=>source.addEventListener('sourceopen',resolve,{once:true}));
      out.stage='append';
      const sb=source.addSourceBuffer('audio/mp4; codecs="mp4a.40.2"');
      const bytes=await (await fetch('/fixture.mp4')).arrayBuffer();
      await new Promise((resolve,reject)=>{
        sb.addEventListener('updateend',resolve,{once:true});
        sb.addEventListener('error',()=>reject(Error('SourceBuffer error')),{once:true});
        sb.appendBuffer(bytes);
      });
      source.endOfStream();
      await ready;
      // Ensure promise resolved after both update and key status.
      if(!out.licenseAccepted) await new Promise(resolve=>setTimeout(resolve,50));
      out.stage='play';
      await audio.play();
      const deadline=performance.now()+10000;
      while(audio.currentTime<1 && performance.now()<deadline) await new Promise(r=>setTimeout(r,50));
      out.playedSeconds=audio.currentTime;
      out.widevinePlayback=out.encrypted&&out.licenseAccepted&&out.usable&&out.playedSeconds>=1;
      out.stage='close';
      audio.pause();
      await session.close();
      await session.closed;
      out.stage='complete';
    }catch(e){out.error=e.name;out.detail=String(e.message).slice(0,160)}
    finally {
      audio.pause();audio.removeAttribute('src');audio.load();
      if(session){try{await session.close()}catch{}}
      if(url)URL.revokeObjectURL(url);
    }
    return out;
  })()`,true),60000,'reference playback timed out');
  console.log(JSON.stringify({...result,host:'official-electron',synthetic:true,appleMusicVerified:false}));
  if(!result.widevinePlayback) throw Error('supported reference playback did not verify');
}
run().then(()=>{win?.destroy();server?.close();app.exit(0)},err=>{
  console.error('Reference test failed:',err.message);win?.destroy();server?.close();app.exit(1);
});
