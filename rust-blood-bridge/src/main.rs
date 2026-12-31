//! Test/diagnostic native CLI. In Slipmat use the library directly.
use blood_media_bridge::{Bridge,Error,Snapshot,State};
use std::{collections::BTreeMap,fs::OpenOptions,io::{self,BufRead,Write},os::unix::fs::OpenOptionsExt,path::PathBuf};
fn json(s:Snapshot)->String{
    let state=match s.state{State::Ready=>1,State::Playing=>2,State::Paused=>3,State::Ended=>4,State::Failed=>5};
    format!("{{\"generation\":{},\"serial\":{},\"state\":{state},\"position\":{},\"duration\":{},\"rate\":{},\"channels\":{},\"bits\":{},\"ok\":true,\"drm\":false}}",s.generation,s.serial,s.position_frames,s.duration_frames,s.sample_rate,s.channels,s.output_bits)
}
fn main()->Result<(),Box<dyn std::error::Error>>{
    let mut args=std::env::args().skip(1);
    let exe=args.next().ok_or("usage: blood-media-bridge HOST DEVICE ID PATH [ID PATH ...]")?;
    let device=args.next().ok_or("missing device")?;
    let mut sources:BTreeMap<String,PathBuf>=BTreeMap::new();
    while let Some(id)=args.next(){
        if id.len()>64 || !id.bytes().all(|x|x.is_ascii_alphanumeric()||x==b'_') || id.is_empty(){return Err("invalid source ID".into());}
        let path=args.next().ok_or("missing path")?;
        if sources.insert(id,path.into()).is_some(){return Err("duplicate source".into());}
    }
    let mut bridge=Bridge::new(exe,device)?;
    let stdin=io::stdin(); let mut input=stdin.lock(); let mut out=io::stdout().lock();
    loop {
        // Read bounded line without allocating attacker-sized buffers.
        let mut line=Vec::new();
        loop {
            let buf=input.fill_buf()?;
            if buf.is_empty(){return Ok(());}
            let end=buf.iter().position(|&b|b==b'\n');
            let n=end.map_or(buf.len(),|i|i+1);
            if line.len()+n>256{return Err("command too long".into());}
            line.extend_from_slice(&buf[..n]);input.consume(n);
            if end.is_some(){break;}
        }
        let text=std::str::from_utf8(&line)?;
        let fields:Vec<_>=text.split_ascii_whitespace().collect();
        let num=|s:&str|s.parse::<u64>().map_err(|_|Error::Range);
        let result=(||match fields.as_slice(){
            ["load",id]=>{
                let path=sources.get(*id).ok_or(Error::Range)?;
                // Linux O_NOFOLLOW | O_NONBLOCK; caller's configuration owns path.
                let f=OpenOptions::new().read(true).custom_flags(0x20000|0x800).open(path)?;
                bridge.load(f)
            },
            ["status",g]=>bridge.status(num(g)?),
            ["play",g]=>bridge.play(num(g)?),
            ["pause",g]=>bridge.pause(num(g)?),
            ["seek",g,frame]=>bridge.seek_frames(num(g)?,num(frame)?),
            _=>Err(Error::Protocol("unsupported request"))
        })();
        match result {Ok(s)=>writeln!(out,"{}",json(s))?,Err(_)=>writeln!(out,"{{\"ok\":false,\"error\":\"native media request rejected\"}}")?}
        out.flush()?;
    }
}
