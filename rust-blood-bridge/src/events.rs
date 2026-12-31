//! Browser-facing acknowledged playback lifecycle. A native DOM integration
//! must deliver these as events on its own event loop, not on GTK's thread.
use super::{Error,Snapshot,State};

#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub enum Operation { Load, Play, Pause, Seek, Status }
#[derive(Debug,Clone,Copy,PartialEq,Eq)]
pub enum Event { DurationChange, LoadedMetadata, Play, Playing, Pause, Seeking, TimeUpdate, Seeked, Ended, Error }
#[derive(Debug,Default)]
pub struct EventReducer { current:Option<Snapshot> }
impl EventReducer {
    pub fn current(&self)->Option<Snapshot>{self.current}
    pub fn reset(&mut self){self.current=None;}
    /// Accept only acknowledgments from the active source. The Load operation
    /// establishes a strictly newer generation. Failed requests return errors
    /// without emitting fake playback events.
    pub fn acknowledge(&mut self,op:Operation,s:Snapshot)->Result<Vec<Event>,Error>{
        if op==Operation::Load {
            if self.current.is_some_and(|old| s.generation<=old.generation){return Err(Error::Stale);}
            if s.state!=State::Ready{return Err(Error::Protocol("load not ready"));}
            self.current=Some(s);
            return Ok(vec![Event::DurationChange,Event::LoadedMetadata]);
        }
        let old=self.current.ok_or(Error::NoSource)?;
        if old.generation!=s.generation || old.serial>=s.serial{return Err(Error::Stale);}
        if old.sample_rate!=s.sample_rate || old.duration_frames!=s.duration_frames {return Err(Error::Protocol("source metadata changed"));}
        let mut events=vec![];
        if s.state==State::Failed {
            if old.state!=State::Failed{events.push(Event::Error);}
        }else{
            if op==Operation::Seek {
                events.push(Event::Seeking);
                events.push(Event::TimeUpdate);
                events.push(Event::Seeked);
            }else if old.position_frames!=s.position_frames {events.push(Event::TimeUpdate);}
            if old.state!=s.state {
                match s.state {
                    State::Playing=>{events.push(Event::Play);events.push(Event::Playing);}
                    State::Paused=>events.push(Event::Pause),
                    State::Ended=>events.push(Event::Ended),
                    _=>{},
                }
            }
        }
        self.current=Some(s);
        Ok(events)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn s(g:u64,n:u64,state:State,position:u64)->Snapshot{
        Snapshot{generation:g,serial:n,state,position_frames:position,duration_frames:48000,sample_rate:48000,channels:2,output_bits:32}
    }
    #[test] fn acknowledged_lifecycle(){
        let mut r=EventReducer::default();
        assert_eq!(r.acknowledge(Operation::Load,s(1,1,State::Ready,0)).unwrap(),[Event::DurationChange,Event::LoadedMetadata]);
        assert_eq!(r.acknowledge(Operation::Play,s(1,2,State::Playing,0)).unwrap(),[Event::Play,Event::Playing]);
        assert_eq!(r.acknowledge(Operation::Status,s(1,3,State::Playing,120)).unwrap(),[Event::TimeUpdate]);
        assert_eq!(r.acknowledge(Operation::Pause,s(1,4,State::Paused,120)).unwrap(),[Event::Pause]);
        assert_eq!(r.acknowledge(Operation::Seek,s(1,5,State::Paused,24000)).unwrap(),[Event::Seeking,Event::TimeUpdate,Event::Seeked]);
        assert!(r.acknowledge(Operation::Status,s(1,4,State::Playing,120)).is_err());
        assert_eq!(r.current().unwrap().position_frames,24000);
        assert_eq!(r.acknowledge(Operation::Status,s(1,6,State::Ended,48000)).unwrap(),[Event::TimeUpdate,Event::Ended]);
        assert_eq!(r.acknowledge(Operation::Status,s(1,7,State::Ended,48000)).unwrap(),[]);
        assert!(r.acknowledge(Operation::Load,s(2,1,State::Ready,0)).is_ok());
        assert!(r.acknowledge(Operation::Status,s(1,8,State::Ended,48000)).is_err());
    }
}
