//! Native, synchronous Linux bridge. Run on Slipmat's blocking worker, never GTK.
//! Only pre-authorized file descriptors enter the media process.
#![cfg(target_os = "linux")]
pub mod events;

use std::{
    collections::BTreeMap, fs::{self, File, OpenOptions}, io::{self, Read, Seek, SeekFrom, Write},
    os::{fd::{AsRawFd, RawFd}, unix::{fs::OpenOptionsExt, process::CommandExt}},
    path::{Path, PathBuf}, process::{Child, ChildStdin, ChildStdout, Command, Stdio},
    sync::atomic::{AtomicU64, Ordering}, time::{Duration, Instant},
};

const MAX_BYTES: u64 = 64 * 1024 * 1024;
const MAX_REPLY: usize = 4096;
const MAX_SAFE: u64 = (1 << 53) - 1;
static NONCE: AtomicU64 = AtomicU64::new(0);
#[repr(C)]
struct PollFd { fd: i32, events: i16, revents: i16 }
unsafe extern "C" {
    fn poll(fds: *mut PollFd, nfds: usize, timeout: i32) -> i32;
    fn dup2(oldfd: i32, newfd: i32) -> i32;
    fn fcntl(fd: i32, cmd: i32, ...) -> i32;
}
const POLLIN: i16 = 1;
const F_SETFD: i32 = 2;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State { Ready, Playing, Paused, Ended, Failed }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Snapshot {
    pub generation: u64,
    pub serial: u64,
    pub state: State,
    pub position_frames: u64,
    pub duration_frames: u64,
    pub sample_rate: u32,
    pub channels: u32,
    pub output_bits: u32,
}
impl Snapshot {
    pub fn position_ms(self) -> u64 { self.position_frames * 1000 / u64::from(self.sample_rate) }
    pub fn duration_ms(self) -> u64 { self.duration_frames * 1000 / u64::from(self.sample_rate) }
}
#[derive(Debug)]
pub enum Error { Io(io::Error), Protocol(&'static str), NoSource, Stale, Rejected, Range, TooLarge }
impl From<io::Error> for Error { fn from(e: io::Error) -> Self { Self::Io(e) } }
impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { write!(f, "{self:?}") }
}
impl std::error::Error for Error {}
type Result<T> = std::result::Result<T, Error>;

// Strict decoder for the R3 flat JSON record only. No general JSON parser or
// arbitrary commands: exact key set, boolean and unsigned integer fields.
fn decode(line: &[u8], generation: u64, serial: u64) -> Result<(Snapshot, bool)> {
    let s = std::str::from_utf8(line).map_err(|_| Error::Protocol("non-UTF8"))?.trim();
    let body = s.strip_prefix('{').and_then(|v| v.strip_suffix('}')).ok_or(Error::Protocol("object"))?;
    let mut fields = BTreeMap::new();
    for pair in body.split(',') {
        let (key, value) = pair.split_once(':').ok_or(Error::Protocol("field"))?;
        let key = key.trim().strip_prefix('"').and_then(|v| v.strip_suffix('"')).ok_or(Error::Protocol("key"))?;
        if fields.insert(key, value.trim()).is_some() { return Err(Error::Protocol("duplicate")); }
    }
    if fields.len()!=11 {return Err(Error::Protocol("field count"));}
    let n = |k:&str| -> Result<u64> {
        let v = fields.get(k).ok_or(Error::Protocol("missing field"))?;
        if v.is_empty() || !v.bytes().all(|b|b.is_ascii_digit()) || (v.len()>1 && v.starts_with('0')) {return Err(Error::Protocol("integer"));}
        v.parse().map_err(|_| Error::Protocol("integer overflow"))
    };
    let b= |k:&str| -> Result<bool> {
        match fields.get(k).copied() {Some("true")=>Ok(true),Some("false")=>Ok(false),_=>Err(Error::Protocol("boolean"))}
    };
    if n("generation")? != generation || n("serial")? != serial || !b("accepted")? || b("drm")? {
        return Err(Error::Protocol("stale or invalid acknowledgment"));
    }
    let state=match n("state")? {1=>State::Ready,2=>State::Playing,3=>State::Paused,4=>State::Ended,5=>State::Failed,_=>return Err(Error::Protocol("state"))};
    let position=n("position")?; let duration=n("duration")?; let rate=n("rate")?; let channels=n("channels")?; let bits=n("bits")?;
    if position>duration || duration>MAX_SAFE || !(8000..=192000).contains(&rate) || !(1..=2).contains(&channels) || bits!=32 {
        return Err(Error::Protocol("invalid media properties"));
    }
    Ok((Snapshot{generation,serial,state,position_frames:position,duration_frames:duration,sample_rate:rate as u32,channels:channels as u32,output_bits:bits as u32}, b("ok")?))
}

/// Trusted caller owns authorization. Copy a finite source into a private,
/// immediately unlinked tempfile in chunks, with a hard byte cap.
fn spool(mut source: File) -> Result<File> {
    let meta=source.metadata()?;
    if !meta.is_file() || meta.len()==0 {return Err(Error::Range);}
    if meta.len()>MAX_BYTES {return Err(Error::TooLarge);}
    source.seek(SeekFrom::Start(0))?;
    let (mut tmp,path) = loop {
        let id=NONCE.fetch_add(1,Ordering::Relaxed);
        let path=std::env::temp_dir().join(format!("blood-media-{}-{id}",std::process::id()));
        match OpenOptions::new().read(true).write(true).create_new(true).mode(0o600).open(&path) {
            Ok(file)=>break(file,path),
            Err(e) if e.kind()==io::ErrorKind::AlreadyExists=>continue,
            Err(e)=>return Err(e.into()),
        }
    };
    fs::remove_file(path)?;
    let count = io::copy(&mut (&mut source).take(MAX_BYTES+1), &mut tmp)?;
    if count>MAX_BYTES {return Err(Error::TooLarge);}
    let after=source.metadata()?;
    if count!=meta.len() || after.len()!=meta.len() || after.modified()?!=meta.modified()? {return Err(Error::Protocol("source changed during acquisition"));}
    tmp.flush()?;
    // New read-only description; no filename provided by the renderer.
    Ok(File::open(format!("/proc/self/fd/{}",tmp.as_raw_fd()))?)
}

struct Worker { child: Child, input: ChildStdin, output: ChildStdout, buffer: Vec<u8> }
impl Drop for Worker {
    fn drop(&mut self) {
        let _=self.child.kill();
        let _=self.child.wait();
    }
}
impl Worker {
    fn spawn(executable:&Path, device:&str, source:File, generation:u64)->Result<Self> {
        let fd:RawFd=source.as_raw_fd();
        let mut cmd=Command::new(executable);
        cmd.arg("fd:3").arg(device).arg("--broker").arg(generation.to_string())
          .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        // SAFETY: only async-signal-safe syscalls in the child after fork;
        // the referenced FD remains open through spawn. Parent CLOEXEC unchanged.
        unsafe {cmd.pre_exec(move || {
            if fd!=3 && dup2(fd,3)<0 {return Err(io::Error::last_os_error());}
            if fcntl(3,F_SETFD,0)<0 {return Err(io::Error::last_os_error());}
            Ok(())
        });}
        let mut child=cmd.spawn()?;
        let input=child.stdin.take().ok_or(Error::Protocol("stdin"))?;
        let output=child.stdout.take().ok_or(Error::Protocol("stdout"))?;
        Ok(Self{child,input,output,buffer:Vec::new()})
    }
    fn line(&mut self, timeout:Duration)->Result<Vec<u8>> {
        let until=Instant::now()+timeout;
        loop {
            if let Some(i)=self.buffer.iter().position(|&b|b==b'\n') {
                return Ok(self.buffer.drain(..=i).collect());
            }
            if self.buffer.len()>=MAX_REPLY {return Err(Error::Protocol("reply too large"));}
            let remaining=until.saturating_duration_since(Instant::now());
            if remaining.is_zero(){return Err(Error::Protocol("timeout"));}
            let mut p=PollFd{fd:self.output.as_raw_fd(),events:POLLIN,revents:0};
            // SAFETY: valid single pollfd, live output descriptor.
            let r=unsafe{poll(&mut p,1,remaining.as_millis().clamp(1,i32::MAX as u128) as i32)};
            if r==0{return Err(Error::Protocol("timeout"));}
            if r<0 {
                let e=io::Error::last_os_error();
                if e.kind()==io::ErrorKind::Interrupted {continue;}
                return Err(e.into());
            }
            let mut bytes=[0;1024];
            let max=bytes.len().min(MAX_REPLY-self.buffer.len());
            let n=self.output.read(&mut bytes[..max])?;
            if n==0{return Err(Error::Protocol("host exited"));}
            self.buffer.extend_from_slice(&bytes[..n]);
        }
    }
}

pub struct Bridge {
    executable:PathBuf, device:String, timeout:Duration, generation:u64, serial:u64,
    worker:Option<Worker>, snapshot:Option<Snapshot>,
}
impl Bridge {
    pub fn new(executable:impl AsRef<Path>, device:impl Into<String>)->Result<Self> {
        Ok(Self{executable:executable.as_ref().canonicalize()?,device:device.into(),timeout:Duration::from_secs(3),generation:0,serial:0,worker:None,snapshot:None})
    }
    pub fn snapshot(&self)->Option<Snapshot>{self.snapshot}
    pub fn close(&mut self){self.worker=None;self.snapshot=None;}
    pub fn load(&mut self, source:File)->Result<Snapshot>{
        let source=spool(source)?;
        self.close();
        self.generation=self.generation.checked_add(1).ok_or(Error::Range)?;
        self.serial=0;
        self.worker=Some(Worker::spawn(&self.executable,&self.device,source,self.generation)?);
        self.command(self.generation,"status",None)
    }
    pub fn status(&mut self,generation:u64)->Result<Snapshot>{self.command(generation,"status",None)}
    pub fn play(&mut self,generation:u64)->Result<Snapshot>{self.command(generation,"play",None)}
    pub fn pause(&mut self,generation:u64)->Result<Snapshot>{self.command(generation,"pause",None)}
    pub fn seek_frames(&mut self,generation:u64,frame:u64)->Result<Snapshot>{
        if generation!=self.generation {return Err(Error::Stale);}
        if frame>self.snapshot.ok_or(Error::NoSource)?.duration_frames {return Err(Error::Range);}
        self.command(generation,"seek",Some(frame))
    }
    pub fn seek_ms(&mut self,generation:u64,ms:u64)->Result<Snapshot>{
        if generation!=self.generation{return Err(Error::Stale);}
        let rate=self.snapshot.ok_or(Error::NoSource)?.sample_rate;
        let frame=ms.checked_mul(u64::from(rate)).ok_or(Error::Range)?/1000;
        self.seek_frames(generation,frame)
    }
    fn command(&mut self,generation:u64,op:&str,frame:Option<u64>)->Result<Snapshot>{
        if generation!=self.generation {return Err(Error::Stale);}
        let w=self.worker.as_mut().ok_or(Error::NoSource)?;
        self.serial=self.serial.checked_add(1).ok_or(Error::Range)?;
        let line=if let Some(frame)=frame {format!("{generation} {} {op} {frame}\n",self.serial)}
            else {format!("{generation} {} {op}\n",self.serial)};
        let result=(|| {
            w.input.write_all(line.as_bytes())?;
            w.input.flush()?;
            let data=w.line(self.timeout)?;
            decode(&data,generation,self.serial)
        })();
        match result {
            Ok((snapshot,ok))=>{self.snapshot=Some(snapshot);if ok {Ok(snapshot)} else {Err(Error::Rejected)}}
            Err(e)=>{self.close();Err(e)}
        }
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    const REPLY:&[u8]=br#"{"generation":1,"serial":1,"accepted":true,"ok":true,"state":1,"position":0,"duration":48000,"rate":48000,"channels":2,"bits":32,"drm":false}"#;
    #[test] fn validates_ack(){
        let (s,ok)=decode(REPLY,1,1).unwrap();
        assert!(ok);assert_eq!(s.duration_ms(),1000);assert_eq!(s.state,State::Ready);
        assert!(decode(REPLY,2,1).is_err());assert!(decode(REPLY,1,2).is_err());
        let dup=String::from_utf8(REPLY.to_vec()).unwrap().replace("\"serial\":1","\"serial\":1,\"serial\":2");
        assert!(decode(dup.as_bytes(),1,1).is_err());
        let drm=String::from_utf8(REPLY.to_vec()).unwrap().replace("false","true");
        assert!(decode(drm.as_bytes(),1,1).is_err());
    }
}
