//! R24 private synthetic-fixture transport. An append acknowledgment means
//! bytes entered the decoder pipe; ALSA progress is a separate message.
use std::{io::{self,Read,Write},os::fd::AsRawFd,path::Path,
    process::{Child,ChildStdin,ChildStdout,Command,Stdio},time::{Duration,Instant}};

const MAX_FIXTURE: usize=4096;
const MAX_CHUNK: usize=65536;
const MAX_SAMPLES:u64=194048;
#[repr(C)]
struct PollFd { fd:i32,events:i16,revents:i16 }
unsafe extern "C" { fn poll(fds:*mut PollFd,nfds:usize,timeout:i32)->i32; }
#[derive(Debug,PartialEq,Eq)]
pub enum Error { Stale, Range, Sequence, State, Mismatch, Protocol, Timeout, Io }
impl From<io::Error> for Error {fn from(_:io::Error)->Self{Self::Io}}
pub type Result<T>=std::result::Result<T,Error>;
#[derive(Debug,PartialEq,Eq)]
pub enum Progress { Submitted(u64),Ended(u64) }

pub struct Stream {
    generation:u64,serial:u64,fixture:Vec<u8>,at:usize,
    child:Child,input:Option<ChildStdin>,output:ChildStdout,
    pending:Vec<u8>,submitted:u64,ended:bool,
}
impl Stream {
    /// Trusted test harness supplies its own generated silence, never a URL.
    pub fn start(decoder:&Path,generation:u64,fixture:Vec<u8>)->Result<Self>{
        if generation==0||fixture.is_empty()||fixture.len()>MAX_FIXTURE{return Err(Error::Range)}
        let mut child=Command::new(decoder).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit()).spawn()?;
        let input=child.stdin.take().ok_or(Error::State)?;
        let output=child.stdout.take().ok_or(Error::State)?;
        Ok(Self{generation,serial:0,fixture,at:0,child,input:Some(input),output,pending:Vec::new(),submitted:0,ended:false})
    }
    fn check(&self,g:u64,s:u64)->Result<()>{
        if g!=self.generation{return Err(Error::Stale)}
        if self.ended||self.input.is_none(){return Err(Error::State)}
        if self.serial.checked_add(1)!=Some(s){return Err(Error::Sequence)}
        Ok(())
    }
    pub fn append(&mut self,g:u64,s:u64,data:&[u8])->Result<usize>{
        self.check(g,s)?;
        if data.is_empty()||data.len()>MAX_CHUNK{return Err(Error::Range)}
        let end=self.at.checked_add(data.len()).ok_or(Error::Range)?;
        if self.fixture.get(self.at..end)!=Some(data){return Err(Error::Mismatch)}
        // The fixture is capped at 4096 total bytes, fitting Linux's minimum
        // pipe capacity. A generic stream must instead use nonblocking writes.
        if self.input.as_mut().ok_or(Error::State)?.write_all(data).is_err(){
            self.input.take();return Err(Error::Io)
        }
        self.at=end;self.serial=s;
        Ok(self.at)
    }
    pub fn finish(&mut self,g:u64,s:u64)->Result<()>{
        self.check(g,s)?;
        if self.at!=self.fixture.len(){return Err(Error::Mismatch)}
        self.input.take();self.serial=s;Ok(())
    }
    pub fn progress(&mut self,timeout:Duration)->Result<Progress>{
        if self.ended{return Err(Error::State)}
        let end=Instant::now()+timeout;
        loop {
            if let Some(i)=self.pending.iter().position(|&b|b==b'\n'){
                let line:Vec<_>=self.pending.drain(..=i).collect();
                let line=std::str::from_utf8(&line).map_err(|_|Error::Protocol)?.trim_end_matches('\n');
                let (event,value)=line.split_once(' ').ok_or(Error::Protocol)?;
                let n:u64=value.parse().map_err(|_|Error::Protocol)?;
                if n<self.submitted||n>MAX_SAMPLES{return Err(Error::Protocol)}
                match event {
                    "progress" if n>self.submitted => {self.submitted=n;return Ok(Progress::Submitted(n))}
                    "end" if self.input.is_none() && n>=192000 => {
                        self.submitted=n;self.ended=true;return Ok(Progress::Ended(n))
                    }
                    _=>return Err(Error::Protocol)
                }
            }
            if self.pending.len()>=256{return Err(Error::Protocol)}
            let left=end.saturating_duration_since(Instant::now());
            if left.is_zero(){return Err(Error::Timeout)}
            let mut p=PollFd{fd:self.output.as_raw_fd(),events:1,revents:0};
            let rc=unsafe{poll(&mut p,1,left.as_millis().clamp(1,i32::MAX as u128) as i32)};
            if rc==0{return Err(Error::Timeout)}
            if rc<0{if io::Error::last_os_error().kind()==io::ErrorKind::Interrupted{continue}return Err(Error::Io)}
            let mut b=[0u8;128];let n=self.output.read(&mut b)?;
            if n==0{return Err(Error::Protocol)}
            self.pending.extend_from_slice(&b[..n]);
        }
    }
    pub fn join(mut self)->Result<()>{
        if !self.ended{return Err(Error::State)}
        let deadline=Instant::now()+Duration::from_secs(5);
        loop{
            if let Some(status)=self.child.try_wait()?{return if status.success(){Ok(())}else{Err(Error::Protocol)}}
            if Instant::now()>=deadline{return Err(Error::Timeout)}
            std::thread::sleep(Duration::from_millis(10));
        }
    }
}
impl Drop for Stream{
    fn drop(&mut self){self.input.take();let _=self.child.kill();let _=self.child.wait();}
}
