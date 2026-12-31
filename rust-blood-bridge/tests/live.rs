use blood_media_bridge::{Bridge,Error,State,events::{EventReducer,Event,Operation}};
use std::{fs::File,io::{Write,Seek,SeekFrom},path::PathBuf};
struct Fixture(PathBuf);
impl Drop for Fixture { fn drop(&mut self){let _=std::fs::remove_file(&self.0);} }
fn silent_wav(seconds:u32)->(Fixture,File){
    let path=std::env::temp_dir().join(format!("blood-test-{}-{seconds}.wav",std::process::id()));
    let mut f=std::fs::OpenOptions::new().read(true).write(true).create_new(true).open(&path).unwrap();
    let bytes=seconds*48000*2;
    f.write_all(b"RIFF").unwrap();f.write_all(&(36+bytes).to_le_bytes()).unwrap();
    f.write_all(b"WAVEfmt ").unwrap();f.write_all(&16u32.to_le_bytes()).unwrap();
    f.write_all(&1u16.to_le_bytes()).unwrap();f.write_all(&1u16.to_le_bytes()).unwrap();
    f.write_all(&48000u32.to_le_bytes()).unwrap();f.write_all(&96000u32.to_le_bytes()).unwrap();
    f.write_all(&2u16.to_le_bytes()).unwrap();f.write_all(&16u16.to_le_bytes()).unwrap();
    f.write_all(b"data").unwrap();f.write_all(&bytes.to_le_bytes()).unwrap();
    f.set_len(u64::from(44+bytes)).unwrap();f.seek(SeekFrom::Start(0)).unwrap();
    (Fixture(path),f)
}
#[test]
fn real_blood_host(){
    let exe=std::env::var("BLOOD_MEDIA_HOST").expect("set BLOOD_MEDIA_HOST");
    let mut bridge=Bridge::new(exe,"null").unwrap();
    let (_a,a)=silent_wav(30);let first=bridge.load(a).unwrap();
    assert_eq!(first.state,State::Ready);assert_eq!(first.duration_ms(),30000);
    let g=first.generation;
    let mut reducer=EventReducer::default();
    assert_eq!(reducer.acknowledge(Operation::Load,first).unwrap(),[Event::DurationChange,Event::LoadedMetadata]);
    let play=bridge.play(g).unwrap();
    assert_eq!(play.state,State::Playing);
    assert_eq!(reducer.acknowledge(Operation::Play,play).unwrap(),[Event::Play,Event::Playing]);
    let pause=bridge.pause(g).unwrap();
    assert_eq!(pause.state,State::Paused);
    assert!(reducer.acknowledge(Operation::Pause,pause).unwrap().contains(&Event::Pause));
    let s=bridge.seek_ms(g,5000).unwrap();assert_eq!(s.position_frames,240000);
    assert_eq!(reducer.acknowledge(Operation::Seek,s).unwrap(),[Event::Seeking,Event::TimeUpdate,Event::Seeked]);
    assert_eq!(bridge.status(g).unwrap().position_ms(),5000);
    assert!(matches!(bridge.seek_ms(g,30001),Err(Error::Range)));
    let (_b,b)=silent_wav(12);let second=bridge.load(b).unwrap();
    assert_eq!(second.generation,g+1);assert_eq!(second.duration_ms(),12000);
    assert!(matches!(bridge.play(g),Err(Error::Stale)));
    bridge.close();assert!(bridge.snapshot().is_none());
    assert!(matches!(bridge.status(second.generation),Err(Error::NoSource)));
}

#[test]
fn broken_host_is_never_success(){
    let mut bridge=Bridge::new("/bin/false","null").unwrap();
    let (_fixture,file)=silent_wav(3);
    assert!(bridge.load(file).is_err());
    assert!(bridge.snapshot().is_none());
    assert!(matches!(bridge.status(1),Err(Error::NoSource)));
}
