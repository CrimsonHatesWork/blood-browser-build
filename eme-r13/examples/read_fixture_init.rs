//! Private CI transport for a self-generated input container. No licenses,
//! decryption, or network access. stdout is a captured binary pipe, not a log.
use blood_eme_coordinator::init_data::cenc_init_data;
use std::io::{self, Read, Write};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut encoded = Vec::new();
    io::stdin().take(524289).read_to_end(&mut encoded)?;
    if encoded.len() > 524288 { return Err("fixture too large".into()); }
    let data = cenc_init_data(&encoded).map_err(|_| "invalid fixture")?.ok_or("no CENC data")?;
    io::stdout().write_all(&data)?;
    Ok(())
}
