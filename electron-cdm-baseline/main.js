// No Apple account, media URLs, license-server traffic or protected content.
const {app, BrowserWindow, components} = require('electron');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const profile = process.env.CDM_BASELINE_PROFILE;
if (!profile || !path.isAbsolute(profile)) throw new Error('isolated profile required');
fs.mkdirSync(profile, {recursive: true, mode: 0o700});
app.setPath('userData', profile);
let server;
let win;
function timeout(promise, ms, label) {
  let timer;
  return Promise.race([
    promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(label)), ms);
    })
  ]).finally(() => clearTimeout(timer));
}
async function run() {
  await app.whenReady();
  await timeout(components.whenReady(), 120000, 'component updater timed out');
  console.log('PASS official Electron component updater ready');
  server = http.createServer((req, res) => {
    res.writeHead(200, {'Content-Type': 'text/html', 'Cache-Control':'no-store'});
    res.end('<!doctype html><title>Local EME capability check</title>');
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  win = new BrowserWindow({
    show: false,
    webPreferences: {contextIsolation: true, nodeIntegration: false, sandbox: true}
  });
  await win.loadURL('http://127.0.0.1:' + server.address().port);
  const result = await timeout(win.webContents.executeJavaScript(`(async()=>{
    let result={secureContext:isSecureContext,eme:false,mediaKeys:false};
    try {
      const access=await navigator.requestMediaKeySystemAccess('com.widevine.alpha', [{
        initDataTypes:['cenc'], sessionTypes:['temporary'],
        audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}]
      }]);
      result.eme=true;
      const keys=await access.createMediaKeys();
      result.mediaKeys=!!keys;
    } catch (err) { result.error=err.name; }
    return result;
  })()`), 30000, 'EME probe timed out');
  console.log(JSON.stringify({electron:process.versions.electron,...result,appleMusicVerified:false}));
  if (!result.eme || !result.mediaKeys) throw new Error('Widevine unavailable through official Electron');
  // Standard EME request generation on an invented key ID. No license server
  // is contacted, and no opaque message bytes or session IDs leave the page.
  const sessionResult = await timeout(win.webContents.executeJavaScript(`(async()=>{
    const out={requestGenerated:false,temporaryClosed:false,messageReceived:false,licenseSent:false,playbackVerified:false,stage:"access"};
    let session;
    try {
      const access=await navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{
        initDataTypes:['cenc'], sessionTypes:['temporary'],
        distinctiveIdentifier:'not-allowed', persistentState:'not-allowed',
        audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}]
      }]);
      out.stage="createMediaKeys";
      const keys=await access.createMediaKeys();
      out.stage="createSession";
      session=keys.createSession('temporary');
      // W3C Common SystemID PSSH v1, one arbitrary test KID, zero data.
      const pssh=Uint8Array.from([
        0,0,0,52,112,115,115,104,1,0,0,0,
        16,119,239,236,192,178,77,2,172,227,60,30,82,226,251,75,
        0,0,0,1,83,76,73,80,77,65,84,45,84,69,83,84,45,48,48,49,
        0,0,0,0
      ]);
      out.stage="message-listener";
      let timer;
      const message=new Promise(resolve=>{
        session.addEventListener('message',event=>{
          clearTimeout(timer);
          resolve(event.messageType==='license-request' && event.message.byteLength>0);
        },{once:true});
        timer=setTimeout(()=>resolve(false),5000);
      });
      out.stage="generateRequest";
      await session.generateRequest('cenc',pssh);
      out.requestGenerated=!!session.sessionId;
      out.stage="message";
      out.messageReceived=await message;
      out.stage="close";
      await session.close();
      await session.closed;
      out.temporaryClosed=true;
      out.stage="complete";
    } catch(err) {
      out.error=err.name;
      out.detail=String(err.message).slice(0,160);
      if(session) { try { await session.close(); } catch {} }
    }
    return out;
  })()`), 25000, 'temporary EME session timed out');
  console.log(JSON.stringify({supportedElectronTemporarySession:sessionResult}));
  if (!sessionResult.requestGenerated || !sessionResult.messageReceived || !sessionResult.temporaryClosed) {
    console.log('Temporary session probe did not pass; no protected playback capability claimed.');
  }

}
run().then(() => {
  if (win) win.destroy();
  if (server) server.close();
  app.exit(0);
}, err => {
  console.error('Baseline failed:', err.message);
  if (win) win.destroy();
  if (server) server.close();
  app.exit(1);
});
