//! CI diagnostic for the locally generated R15 development fixture only.
//! Outputs no PSSH bytes, IDs, keys, or license information.
use blood_eme_coordinator::init_data::cenc_init_data;
use std::{fs::File, io::Read, path::PathBuf};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let fixture=PathBuf::from(std::env::var_os("WV_SYNTHETIC_FIXTURE").ok_or("missing synthetic fixture path")?);
    if fixture.file_name().and_then(|s|s.to_str())!=Some("encrypted.mp4") {return Err("invalid fixture name".into());}
    let file=File::open(fixture)?;
    if !file.metadata()?.is_file() {return Err("fixture must be a regular file".into());}
    let mut data=Vec::new();
    file.take(524289).read_to_end(&mut data)?;
    if data.len()>524288 {return Err("fixture exceeds size bound".into());}
    let init=cenc_init_data(&data).map_err(|_|"native CENC parser rejected synthetic fixture")?.ok_or("CENC initialization data missing")?;
    // Ensure complete PSSH box data was obtained from the actual container,
    // not a magic-byte search. The parser is not a capability probe.
    if init.len()<32 || init.get(4..8)!=Some(b"pssh") {return Err("invalid initialization box".into());}
    println!("PASS native Rust CENC reader accepted generated development fixture");
    Ok(())
}
