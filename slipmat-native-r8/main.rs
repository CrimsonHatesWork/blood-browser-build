//! Native-only end-to-end diagnostic. No TCP listener, JS playback shim,
//! Python runtime, external media retrieval, credentials or protected media.
#[path = "../slipmat-bridge-r7/blood_pipe.rs"]
mod blood_pipe;
#[path = "../slipmat-bridge-r7/blood_probe.rs"]
mod blood_probe;

use base64::{Engine, engine::general_purpose::STANDARD};
use blood_media_bridge::{Bridge, Snapshot, State};
use blood_probe::Session;
use serde_json::{Value, json};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Seek, SeekFrom, Write},
    os::unix::fs::OpenOptionsExt,
    path::Path,
    thread,
    time::{Duration, Instant},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn require(condition: bool, reason: &'static str) -> Result<()> {
    if condition { Ok(()) } else { Err(reason.into()) }
}

fn silence() -> Vec<u8> {
    let bytes = 12 * 48000 * 2_u32;
    let mut wav = Vec::with_capacity(44 + bytes as usize);
    wav.extend(b"RIFF");
    wav.extend((36 + bytes).to_le_bytes());
    wav.extend(b"WAVEfmt ");
    wav.extend(16_u32.to_le_bytes());
    wav.extend(1_u16.to_le_bytes());
    wav.extend(1_u16.to_le_bytes());
    wav.extend(48000_u32.to_le_bytes());
    wav.extend(96000_u32.to_le_bytes());
    wav.extend(2_u16.to_le_bytes());
    wav.extend(16_u16.to_le_bytes());
    wav.extend(b"data");
    wav.extend(bytes.to_le_bytes());
    wav.resize(44 + bytes as usize, 0);
    wav
}

fn private_fixture(bytes: &[u8]) -> io::Result<File> {
    let path = std::env::temp_dir().join(format!("slipmat-blood-check-{}.wav", std::process::id()));
    let mut file = OpenOptions::new().read(true).write(true).create_new(true)
        .mode(0o600).open(&path)?;
    fs::remove_file(path)?;
    file.write_all(bytes)?;
    file.seek(SeekFrom::Start(0))?;
    Ok(file)
}

fn evaluate(client: &mut Session, page: &str, expression: &str) -> Result<Value> {
    let result = client.call("Runtime.evaluate", json!({
        "expression":expression,"returnByValue":true
    }), Some(page))?;
    require(result.get("exceptionDetails").is_none(), "JavaScript evaluation failed")?;
    Ok(result["result"]["value"].clone())
}

fn take(client: &mut Session, page: &str, expected: &str) -> Result<Value> {
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        let request = client.call("Blood.mediaTake", json!({}), Some(page))?;
        if request.get("op").is_some() {
            require(request["op"] == expected, "unexpected native media operation")?;
            require(request["generation"].as_u64().is_some_and(|x| x>0), "invalid generation")?;
            require(request["serial"].as_u64().is_some_and(|x| x>0), "invalid serial")?;
            return Ok(request);
        }
        require(Instant::now()<deadline, "native media operation timed out")?;
        thread::sleep(Duration::from_millis(20));
    }
}

fn ack(client: &mut Session, page: &str, request: &Value, snapshot: Snapshot) -> Result<()> {
    let state = match snapshot.state {
        State::Ready=>1, State::Playing=>2, State::Paused=>3, State::Ended=>4, State::Failed=>5
    };
    require(state != 5, "native decoder failed")?;
    let params = json!({
        "generation":request["generation"],"serial":request["serial"],"ok":true,
        "state":state,"time": snapshot.position_frames as f64 / f64::from(snapshot.sample_rate)
    });
    client.call("Blood.mediaAck", params.clone(), Some(page))?;
    require(client.call("Blood.mediaAck", params, Some(page)).is_err(), "duplicate acknowledgment accepted")
}

fn main() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let browser = args.next().ok_or("browser binary required")?;
    let host = args.next().ok_or("audio host binary required")?;
    require(args.next().is_none(), "unexpected argument")?;
    let browser = Path::new(&browser);
    println!("{}", blood_probe::probe(browser)?);
    let mut client = Session::new(browser)?;
    let target = client.call("Target.createTarget", json!({"url":"about:blank"}), None)?;
    let target = target["targetId"].as_str().ok_or("missing target")?;
    let attached = client.call("Target.attachToTarget", json!({"targetId":target,"flatten":true}), None)?;
    let page = attached["sessionId"].as_str().ok_or("missing session")?;
    client.call("Blood.mediaEnable", json!({}), Some(page))?;
    // Until a supported native provider is integrated, never claim Widevine
    // capability to web content merely because a native library initializes.
    evaluate(&mut client,page,"window.emeState='pending';if(typeof navigator.requestMediaKeySystemAccess!=='function'){emeState='absent'}else{navigator.requestMediaKeySystemAccess('com.widevine.alpha',[{initDataTypes:['cenc'],audioCapabilities:[{contentType:'audio/mp4; codecs=\"mp4a.40.2\"'}],sessionTypes:['temporary']}]).then(()=>emeState='unexpected-access',e=>emeState=e.name)};true")?;
    let deadline=Instant::now()+Duration::from_secs(2);
    loop {
        let state=evaluate(&mut client,page,"emeState")?;
        if state=="NotSupportedError" || state=="absent" { break; }
        require(state=="pending" && Instant::now()<deadline,"unapproved EME capability advertised")?;
        thread::sleep(Duration::from_millis(20));
    }
    println!("PASS native browser does not advertise unsupported Widevine");
    let wav = silence();
    let encoded = STANDARD.encode(&wav);
    let src = format!("data:audio/wav;base64,{encoded}");
    evaluate(&mut client, page, &format!(
        "window.a=new Audio({});document.body.appendChild(a);a.load();true",json!(src)))?;
    let request = take(&mut client, page, "load")?;
    // Only our original finite synthetic fixture is authorised. Browser data
    // must match byte-for-byte, never open arbitrary paths or route network media.
    require(request["data"].as_str()==Some(&encoded), "browser returned different fixture bytes")?;
    let mut bridge = Bridge::new(Path::new(&host), "null")?;
    let loaded = bridge.load(private_fixture(&wav)?)?;
    let generation = loaded.generation;
    require(loaded.state==State::Ready, "decoder not ready")?;
    ack(&mut client, page, &request, loaded)?;
    require(evaluate(&mut client,page,"a.readyState===4 && a.duration===12 && a.paused")?==true,
        "browser did not observe decoder readiness")?;
    println!("PASS real native HTML media load via Rust and private pipe");

    evaluate(&mut client,page,"window.played=false;window.failed=false;a.play().then(()=>played=true,()=>failed=true);true")?;
    let request=take(&mut client,page,"play")?;
    require(evaluate(&mut client,page,"!played && !failed && a.paused")?==true,"premature play")?;
    let played=bridge.play(generation)?;
    ack(&mut client,page,&request,played)?;
    require(evaluate(&mut client,page,"played && !failed && !a.paused")?==true,"unconfirmed play")?;
    evaluate(&mut client,page,"a.pause();true")?;
    let request=take(&mut client,page,"pause")?;
    ack(&mut client,page,&request,bridge.pause(generation)?)?;
    require(evaluate(&mut client,page,"a.paused")?==true,"unconfirmed pause")?;
    evaluate(&mut client,page,"a.currentTime=5;true")?;
    let request=take(&mut client,page,"seek")?;
    require(request["target"].as_f64()==Some(5.0),"wrong seek target")?;
    ack(&mut client,page,&request,bridge.seek_ms(generation,5000)?)?;
    require(evaluate(&mut client,page,"a.currentTime===5 && !a.seeking")?==true,"unconfirmed seek")?;
    client.call("Target.closeTarget",json!({"targetId":target}),None)?;
    bridge.close();
    println!("PASS native Rust/Blood play, pause and seek; no DRM or Apple Music claim");
    Ok(())
}
