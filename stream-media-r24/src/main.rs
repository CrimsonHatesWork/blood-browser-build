//! Standalone test driver: no MusicKit, no web credentials, no arbitrary media.
use blood_stream_fixture::{Error,Progress,Stream};
use std::{path::Path, time::Duration};
fn main(){
    let args:Vec<_>=std::env::args().collect();
    assert_eq!(args.len(),4,"decoder fixture early-byte-count");
    let fixture=std::fs::read(&args[2]).unwrap();
    let early:usize=args[3].parse().unwrap();
    assert!(early<fixture.len()&&early>0);
    let mut s=Stream::start(Path::new(&args[1]),7,fixture.clone()).unwrap();
    assert_eq!(s.append(8,1,&fixture[..1]),Err(Error::Stale));
    assert_eq!(s.append(7,2,&fixture[..1]),Err(Error::Sequence));
    assert_eq!(s.append(7,1,&[fixture[0]^1]),Err(Error::Mismatch));
    assert_eq!(s.finish(7,1),Err(Error::Mismatch));
    let mut serial=0;let mut at=0;
    for chunk in fixture[..early].chunks(37){
        serial+=1;at+=chunk.len();assert_eq!(s.append(7,serial,chunk).unwrap(),at);
        assert_eq!(s.append(7,serial,chunk),Err(Error::Sequence));
    }
    let Progress::Submitted(n)=s.progress(Duration::from_secs(10)).unwrap() else{panic!("early end")};
    assert!(n>=8192&&n<192000);
    println!("PASS Rust coordinator: {n} ALSA frames before remaining input or EOF");
    for chunk in fixture[early..].chunks(37){
        serial+=1;at+=chunk.len();assert_eq!(s.append(7,serial,chunk).unwrap(),at);
    }
    s.finish(7,serial+1).unwrap();
    assert_eq!(s.append(7,serial+2,b"x"),Err(Error::State));
    loop {
        if let Progress::Ended(n)=s.progress(Duration::from_secs(10)).unwrap(){
            println!("PASS Rust coordinator: {n} total samples, stale/duplicate/corrupt appends rejected");break
        }
    }
    s.join().unwrap();
}
