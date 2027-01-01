//! Standalone integration probe using the same Rust module as Slipmat.
mod blood_pipe;
use blood_pipe::BloodPipe;
use std::{io, path::Path};

fn main() -> io::Result<()> {
    let browser = std::env::args_os().nth(1)
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "browser binary required"))?;
    let mut pipe = BloodPipe::spawn(Path::new(&browser))?;
    let pid = pipe.pid();
    pipe.send(r#"{"id":1,"method":"Browser.getVersion"}"#)?;
    let version = pipe.receive()?;
    assert!(version.contains("\"id\":1") && version.contains("protocolVersion") && !version.contains("\"error\""), "{version}");
    println!("PASS private native CDP pipe: {version}");
    assert!(pipe.send("bad\0frame").is_err());
    pipe.send(r#"{"id":2,"method":"Target.getTargets"}"#)?;
    let targets = pipe.receive()?;
    assert!(targets.contains("\"id\":2") && targets.contains("targetInfos"), "{targets}");
    println!("PASS bounded frame transport and target discovery");
    drop(pipe);
    assert!(!Path::new(&format!("/proc/{pid}")).exists());
    println!("PASS browser process reaped");
    Ok(())
}
