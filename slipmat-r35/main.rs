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
    io::{self, Read, Seek, SeekFrom, Write},
    os::unix::fs::OpenOptionsExt,
    path::Path,
    thread,
    time::{Duration, Instant},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn require(condition: bool, reason: &'static str) -> Result<()> {
    if condition { Ok(()) } else { Err(reason.into()) }
}

fn silence(seconds:u32, tone:Option<f64>) -> Vec<u8> {
    let bytes = seconds * 48000 * 2_u32;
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
    if let Some(freq)=tone{
        for (i,sample) in wav[44..].chunks_exact_mut(2).enumerate(){
            let t=i as f64/48000.0;
            let env=(t/0.02).min(1.0).min((f64::from(seconds)-t)/0.02);
            let value=(1000.0*env*(std::f64::consts::TAU*freq*t).sin()) as i16;
            sample.copy_from_slice(&value.to_le_bytes());
        }
    }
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

mod queue;
use queue::{Queue,Repeat,FIXTURES};
use std::os::{fd::AsFd,unix::{fs::PermissionsExt,net::{UnixListener,UnixStream}}};

struct Player{browser:Session,page:String,bridge:Bridge,queue:Queue,snap:Option<Snapshot>,audible:bool}
impl Player{
    fn new(browser:&Path,host:&Path,audible:bool)->Result<Self>{
        let mut browser=Session::new(browser)?;
        let t=browser.call("Target.createTarget",json!({"url":"about:blank"}),None)?;
        let id=t["targetId"].as_str().ok_or("missing target")?;
        let a=browser.call("Target.attachToTarget",json!({"targetId":id,"flatten":true}),None)?;
        let page=a["sessionId"].as_str().ok_or("missing session")?.to_owned();
        browser.call("Blood.mediaEnable",json!({}),Some(&page))?;
        require(browser.call("Blood.emeEnable",json!({"epoch":35,"system":"com.widevine.alpha"}),Some(&page)).is_err(),"clear and encrypted provider collision")?;
        let mut p=Self{browser,page,bridge:Bridge::new(host,if audible{"default"}else{"null"})?,queue:Queue::new(),snap:None,audible};
        p.load(false)?;Ok(p)
    }
    fn js(&mut self,code:&str)->Result<Value>{evaluate(&mut self.browser,&self.page,code)}
    fn load(&mut self,start:bool)->Result<()>{
        let Some(id)=self.queue.current()else{self.pause()?;self.bridge.close();self.snap=None;return Ok(())};
        let index=FIXTURES.iter().position(|x|*x==id).ok_or("unknown fixture")?;
        let bytes=silence(4+index as u32,self.audible.then_some(330.0+110.0*index as f64));
        let encoded=STANDARD.encode(&bytes);
        self.js(&format!("if(!window.a){{window.a=new Audio();document.body.appendChild(a)}};a.src={};a.load();true",json!(format!("data:audio/wav;base64,{encoded}"))))?;
        let r=take(&mut self.browser,&self.page,"load")?;
        require(r["data"].as_str()==Some(&encoded),"unexpected fixture data")?;
        let s=self.bridge.load(private_fixture(&bytes)?)?;
        ack(&mut self.browser,&self.page,&r,s)?;
        self.snap=Some(s);
        if start{self.play()?}Ok(())
    }
    fn play(&mut self)->Result<()>{
        let Some(s)=self.snap else{return Ok(())};
        if s.state==State::Playing{return Ok(())}
        self.js("window.r35Played=false;window.r35Failed=false;a.play().then(()=>r35Played=true,()=>r35Failed=true);true")?;
        let r=take(&mut self.browser,&self.page,"play")?;
        let s=self.bridge.play(s.generation)?;
        ack(&mut self.browser,&self.page,&r,s)?;
        require(self.js("r35Played && !r35Failed && !a.paused")?==true,"unconfirmed play")?;
        self.snap=Some(s);Ok(())
    }
    fn pause(&mut self)->Result<()>{
        let Some(s)=self.snap else{return Ok(())};
        if s.state!=State::Playing{return Ok(())}
        self.js("a.pause();true")?;
        let r=take(&mut self.browser,&self.page,"pause")?;let s=self.bridge.pause(s.generation)?;
        ack(&mut self.browser,&self.page,&r,s)?;self.snap=Some(s);Ok(())
    }
    fn seek(&mut self,ms:u64)->Result<()>{
        let Some(s)=self.snap else{return Ok(())};
        require(ms<=s.duration_ms(),"seek exceeds fixture")?;
        self.js(&format!("a.currentTime={};true",ms as f64/1000.0))?;
        let r=take(&mut self.browser,&self.page,"seek")?;
        let s=self.bridge.seek_ms(s.generation,ms)?;
        ack(&mut self.browser,&self.page,&r,s)?;self.snap=Some(s);Ok(())
    }
    fn playing(&self)->bool{self.snap.is_some_and(|s|s.state==State::Playing)}
    fn tick(&mut self)->Result<bool>{
        let Some(old)=self.snap else{return Ok(false)};
        if old.state!=State::Playing{return Ok(false)}
        let s=self.bridge.status(old.generation)?;
        if s.state==State::Ended{
            // Update the DOM only after the sink reports its real end.
            self.js("a.currentTime=a.duration;true")?;
            let r=take(&mut self.browser,&self.page,"seek")?;
            ack(&mut self.browser,&self.page,&r,s)?;self.snap=Some(s);
            if self.queue.next(true){self.load(true)?;return Ok(true)}
        }else{self.snap=Some(s)}
        Ok(false)
    }
    fn snapshot(&self)->Value{
        let id=self.queue.current();
        json!({"event":"snapshot","track_id":id,"title":id.map(title).unwrap_or(""),
         "artist":"R35 local fixture","album":"","art_path":null,
         "position_ms":self.snap.map_or(0,|s|s.position_ms()),"duration_ms":self.snap.map_or(0,|s|s.duration_ms()),
         "playing":self.playing(),"busy":false,"volume":1.0,"shuffle":self.queue.shuffle,"repeat":self.queue.repeat.text(),
         "can_next":self.queue.index.is_some_and(|i|i+1<self.queue.ids.len()||self.queue.repeat==Repeat::All),
         "can_previous":self.queue.index.is_some_and(|i|i>0||self.queue.repeat==Repeat::All)})
    }
    fn queue_event(&self)->Value{
        let items:Vec<_>=self.queue.ids.iter().map(|id|json!({"id":id,"title":title(id),"artist":"R35 local fixture","album":"","duration_ms":duration(id)})).collect();
        json!({"event":"queue","items":items,"position":self.queue.index.unwrap_or(0)})
    }
    fn request(&mut self,r:&Value)->Result<Vec<Value>>{
        let was=self.playing();
        let idx=|key:&str|->Result<usize>{Ok(usize::try_from(r[key].as_u64().ok_or("invalid index")?)?)};
        let ids=||->Result<Vec<String>>{let a=r["ids"].as_array().ok_or("invalid ids")?;require(a.len()<=128,"queue limit")?;a.iter().map(|v|v.as_str().map(str::to_owned).ok_or_else(||"invalid id".into())).collect()};
        let mut changed=false;
        match r["req"].as_str().unwrap_or(""){
            "stage"=>return Ok(vec![json!({"event":"stage","stage":"prototype"})]),
            "snapshot"|"subscribe"=>return Ok(vec![self.snapshot()]),
            "queue"=>return Ok(vec![self.queue_event()]),
            "setAutoplay"=>self.queue.autoplay=r["enabled"].as_bool().ok_or("invalid autoplay")?,
            "jumpTo"=>{let i=idx("index")?;require(i<self.queue.ids.len(),"index outside queue")?;self.queue.index=Some(i);self.load(was)?;changed=true;},
            "play"=>{let list=ids()?;let i=usize::try_from(r["index"].as_u64().unwrap_or(0))?;
                require(r["start"]!="shuffled","Shuffle is not implemented in this fixture backend")?;
                require(self.queue.replace(list,i),"local fixture ids only")?;self.load(true)?;changed=true;},
            "enqueue"=>{let was_empty=self.queue.index.is_none();require(self.queue.enqueue(ids()?,r["next"].as_bool().unwrap_or(false)),"invalid local queue")?;if was_empty{self.load(false)?}changed=true;},
            "removeFromQueue"=>{let(ok,current)=self.queue.remove(idx("index")?);require(ok,"invalid queue index")?;if current{self.load(was)?}changed=true;},
            "moveInQueue"=>{require(self.queue.move_item(idx("from")?,idx("to")?),"invalid queue move")?;changed=true;},
            "clearQueue"=>{self.pause()?;self.queue.ids.clear();self.queue.index=None;self.load(false)?;changed=true;},
            "fetchAppleLyrics"=>return Ok(vec![json!({"event":"appleLyrics","generation":r["generation"],"trackId":r["trackId"],"ttml":null})]),
            "transport"=>match r["cmd"].as_str().unwrap_or(""){
                "play"=>self.play()?,
                "pause"=>self.pause()?,
                "playPause"=>if was{self.pause()?}else{self.play()?},
                "seek"=>self.seek(r["position_ms"].as_u64().ok_or("invalid seek")?)?,
                "next"=>{if self.queue.next(false){self.load(was)?;changed=true}},
                "previous"=>{if self.queue.previous(){self.load(was)?;changed=true}},
                "setRepeat"=>self.queue.repeat=match r["mode"].as_str(){Some("none")=>Repeat::None,Some("one")=>Repeat::One,Some("all")=>Repeat::All,_=>return Err("invalid repeat".into())},
                "setShuffle"=>return Err("Shuffle is not implemented in this fixture backend".into()),
                _=>return Err("Unsupported local transport".into())
            },
            _=>return Err("Apple Music session/playback unavailable in this fixture backend".into())
        }
        let mut events=vec![];if changed{events.push(self.queue_event())}events.push(self.snapshot());Ok(events)
    }
}
fn title(id:&str)->&'static str{match id{"fixture-a"=>"Synthetic fixture A","fixture-b"=>"Synthetic fixture B","fixture-c"=>"Synthetic fixture C",_=>""}}
fn duration(id:&str)->u64{FIXTURES.iter().position(|x|*x==id).map_or(0,|i|4000+i as u64*1000)}
fn send(stream:&mut UnixStream,v:&Value)->Result<()>{let mut bytes=serde_json::to_vec(v)?;bytes.push(b'\n');stream.write_all(&bytes)?;Ok(())}
fn client(mut stream:UnixStream,p:&mut Player)->Result<bool>{
    stream.set_read_timeout(Some(Duration::from_millis(150)))?;stream.set_write_timeout(Some(Duration::from_secs(2)))?;
    let mut pending=Vec::new();let mut chunk=[0;4096];let mut subscribed=false;let mut last=Instant::now();
    loop{
        match stream.read(&mut chunk){
            Ok(0)=>{p.pause()?;return Ok(false)},
            Ok(n)=>{pending.extend_from_slice(&chunk[..n]);if pending.len()>16384{return Err("oversize client request".into())}},
            Err(e) if matches!(e.kind(),io::ErrorKind::WouldBlock|io::ErrorKind::TimedOut)=>{},
            Err(e)=>return Err(e.into())
        }
        while let Some(i)=pending.iter().position(|&b|b==b'\n'){
            let line:Vec<_>=pending.drain(..=i).collect();
            let r:Value=match serde_json::from_slice(&line){Ok(r)=>r,Err(_)=>{send(&mut stream,&json!({"event":"error","detail":"Invalid request"}))?;continue}};
            if r["req"]=="quit"{p.pause()?;return Ok(true)}
            if r["req"]=="subscribe"{subscribed=true}
            match p.request(&r){Ok(events)=>for e in events{send(&mut stream,&e)?},Err(e)=>send(&mut stream,&json!({"event":"error","detail":e.to_string()}))?}
        }
        if last.elapsed()>=Duration::from_millis(250)&&p.playing(){
            let changed=p.tick()?;
            if subscribed{if changed{send(&mut stream,&p.queue_event())?}send(&mut stream,&p.snapshot())?}
            last=Instant::now();
        }
    }
}
fn main()->Result<()>{
    let mut a=std::env::args_os().skip(1);
    let browser=a.next().ok_or("browser required")?;let host=a.next().ok_or("media host required")?;
    let mut pipe=false;let mut audible=false;
    for arg in a{if arg=="--pipe"{pipe=true}else if arg=="--audible"{audible=true}else{return Err("unknown argument".into())}}
    let mut p=Player::new(Path::new(&browser),Path::new(&host),audible)?;
    if pipe{
        let stream=UnixStream::from(std::io::stdin().as_fd().try_clone_to_owned()?);
        client(stream,&mut p)?;return Ok(())
    }
    let path=std::path::PathBuf::from(std::env::var_os("SLIPMAT_BLOOD_PROTOTYPE_SOCKET").ok_or("private socket required")?);
    require(path.is_absolute()&&path.file_name().is_some_and(|s|s=="blood-prototype.sock"),"invalid prototype socket")?;
    require(path.parent().ok_or("socket parent")?.metadata()?.permissions().mode()&0o777==0o700,"private socket directory required")?;
    let listener=UnixListener::bind(&path)?;
    let result=(||->Result<()>{for conn in listener.incoming(){if client(conn?,&mut p)?{break}}Ok(())})();
    let _=fs::remove_file(path);result
}
