// SPDX-FileCopyrightText: 2027 Slipmat custom contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//! Explicit isolated fixture backend for the native daemon. Never an Apple
//! account session. It owns one Blood process and one native audio worker.
use super::{blood_media::{Bridge, Snapshot, State}, blood_probe::Session, protocol::{Command, Event, PlaybackState}, PlayerState};
use anyhow::{Context, Result, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde_json::{Value, json};
use std::{fs::{self, File, OpenOptions}, io::{Seek, SeekFrom, Write}, os::unix::fs::OpenOptionsExt, path::Path, thread, time::{Duration, Instant}};

pub struct BloodFixturePlayer { browser: Session, page: String, bridge: Bridge, generation:u64, model:PlayerState }
fn fixture() -> Vec<u8> {
    let size=12*48000*2_u32;
    let mut b=Vec::with_capacity(size as usize+44);
    b.extend(b"RIFF");b.extend((36+size).to_le_bytes());b.extend(b"WAVEfmt ");
    b.extend(16_u32.to_le_bytes());b.extend(1_u16.to_le_bytes());b.extend(1_u16.to_le_bytes());
    b.extend(48000_u32.to_le_bytes());b.extend(96000_u32.to_le_bytes());
    b.extend(2_u16.to_le_bytes());b.extend(16_u16.to_le_bytes());b.extend(b"data");b.extend(size.to_le_bytes());
    b.resize(44+size as usize,0);b
}
fn private_file(bytes:&[u8])->Result<File> {
    let path=std::env::temp_dir().join(format!("slipmat-blood-fixture-{}.wav",std::process::id()));
    let mut f=OpenOptions::new().read(true).write(true).create_new(true).mode(0o600).open(&path)?;
    fs::remove_file(path)?;f.write_all(bytes)?;f.seek(SeekFrom::Start(0))?;Ok(f)
}
fn eval(browser:&mut Session,page:&str,js:&str)->Result<Value>{
    let r=browser.call("Runtime.evaluate",json!({"expression":js,"returnByValue":true}),Some(page))?;
    ensure!(r.get("exceptionDetails").is_none(),"Blood script failed");Ok(r["result"]["value"].clone())
}
fn take(browser:&mut Session,page:&str,op:&str)->Result<Value>{
    let deadline=Instant::now()+Duration::from_secs(5);
    loop {
        let r=browser.call("Blood.mediaTake",json!({}),Some(page))?;
        if r.get("op").is_some(){ensure!(r["op"]==op && r["generation"].as_u64().is_some_and(|v|v>0) && r["serial"].as_u64().is_some_and(|v|v>0),"invalid Blood request");return Ok(r);}
        ensure!(Instant::now()<deadline,"Blood operation timed out");thread::sleep(Duration::from_millis(20));
    }
}
fn ack(browser:&mut Session,page:&str,r:&Value,s:Snapshot)->Result<()> {
    let state=match s.state {State::Ready=>1,State::Playing=>2,State::Paused=>3,State::Ended=>4,State::Failed=>anyhow::bail!("native decoder failed")};
    browser.call("Blood.mediaAck",json!({"generation":r["generation"],"serial":r["serial"],"ok":true,"state":state,"time":s.position_frames as f64/f64::from(s.sample_rate)}),Some(page))?;Ok(())
}
impl BloodFixturePlayer {
    pub fn open(browser:&Path,host:&Path)->Result<Self> {
        let mut browser=Session::new(browser)?;
        let target=browser.call("Target.createTarget",json!({"url":"about:blank"}),None)?;
        let target=target["targetId"].as_str().context("missing target")?;
        let page=browser.call("Target.attachToTarget",json!({"targetId":target,"flatten":true}),None)?;
        let page=page["sessionId"].as_str().context("missing session")?.to_owned();
        browser.call("Blood.mediaEnable",json!({}),Some(&page)).context("requires a native-media Blood build, R14 or later")?;
        let wav=fixture();let encoded=STANDARD.encode(&wav);
        eval(&mut browser,&page,&format!("window.a=new Audio({});document.body.appendChild(a);a.load();true",json!(format!("data:audio/wav;base64,{encoded}"))))?;
        let r=take(&mut browser,&page,"load")?;
        ensure!(r["data"].as_str()==Some(&encoded),"unexpected fixture bytes");
        let mut bridge=Bridge::new(host,"null")?;
        let snap=bridge.load(private_file(&wav)?)?;
        ensure!(snap.state==State::Ready,"decoder failed to load");
        ack(&mut browser,&page,&r,snap)?;
        let model=PlayerState::new();
        let mut player=Self{browser,page,bridge,generation:snap.generation,model};
        // Use the same existing event decoder and projection as the daemon,
        // but never emit authorization, tokens or a fake WidevineReady event.
        let item=json!({"id":"slipmat-test-fixture","title":"Synthetic silence fixture","artist":"Slipmat prototype","durationMs":snap.duration_ms()});
        let event:Event=serde_json::from_value(json!({"event":"nowPlaying","item":item,"queue":{"position":0,"items":[item]}}))?;
        player.model.apply(&event);player.publish(snap);Ok(player)
    }
    fn publish(&mut self,s:Snapshot) {
        let state=match s.state {State::Ready|State::Paused=>PlaybackState::Paused,State::Playing=>PlaybackState::Playing,State::Ended=>PlaybackState::Ended,State::Failed=>PlaybackState::Stopped};
        self.model.apply(&Event::PlaybackState{state});
        self.model.apply(&Event::Position{position_ms:s.position_ms(),duration_ms:s.duration_ms()});
    }
    pub fn command(&mut self,c:Command)->Result<()> {
        let paused=!self.model.state.is_playing();
        let (js,op)=match c {
            Command::Play if paused=>("window.played=false;window.failed=false;a.play().then(()=>played=true,()=>failed=true);true".to_owned(),"play"),
            Command::Pause if !paused=>("a.pause();true".to_owned(),"pause"),
            Command::Play|Command::Pause=>return Ok(()),
            Command::PlayPause=>return self.command(if paused {Command::Play}else{Command::Pause}),
            Command::Seek{position_ms}=>{ensure!(position_ms<=self.model.duration_ms,"seek outside fixture");(format!("a.currentTime={};true",position_ms as f64/1000.0),"seek")},
            _=>anyhow::bail!("unsupported prototype command; no catalog or Apple session"),
        };
        eval(&mut self.browser,&self.page,&js)?;
        let r=take(&mut self.browser,&self.page,op)?;
        let s=match c {Command::Play=>self.bridge.play(self.generation)?,Command::Pause=>self.bridge.pause(self.generation)?,Command::Seek{position_ms}=>self.bridge.seek_ms(self.generation,position_ms)?,_=>anyhow::bail!("unsupported command")};
        ack(&mut self.browser,&self.page,&r,s)?;
        if op=="play" {ensure!(eval(&mut self.browser,&self.page,"played && !failed && !a.paused")?==true,"Blood did not acknowledge play");}
        if op=="pause" {ensure!(eval(&mut self.browser,&self.page,"a.paused")?==true,"Blood did not acknowledge pause");}
        self.publish(s);Ok(())
    }
    pub fn report(&mut self)->Result<Value> {
        let s=self.bridge.status(self.generation)?;self.publish(s);
        Ok(json!({"backend":"blood-fixture","synthetic":true,"widevineVerified":false,"appleMusicVerified":false,
            "state":if self.model.state.is_playing(){"playing"}else if s.state==State::Ended{"ended"}else{"paused"},
            "positionMs":self.model.position_ms,"durationMs":self.model.duration_ms,"queueLength":self.model.queue.len(),"title":self.model.now_playing.as_ref().map(|i|&i.title)}))
    }
}
