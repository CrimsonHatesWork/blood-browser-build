// No Apple account, media URLs, licence requests or protected content.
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
