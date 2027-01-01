//! Isolated CI harness for the exact modules copied into Slipmat.
mod blood_pipe;
mod blood_probe;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os().nth(1).ok_or("browser binary required")?;
    let report = blood_probe::probe(std::path::Path::new(&path))?;
    assert!(report["browser"]["protocolVersion"].is_string());
    assert!(report["interfaces"]["audio"].is_boolean());
    assert_eq!(report["appleMusicVerified"], false);
    assert_eq!(report["cdmVerified"], false);
    println!("{}", serde_json::to_string_pretty(&report)?);
    Ok(())
}
