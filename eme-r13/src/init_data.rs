//! Extract standard CENC initialization data from a bounded ISO BMFF init
//! segment. PSSH payloads remain opaque; this never parses licenses or keys.
use super::{Error, MAX_BYTES};
const MAX_INIT: usize = 8 * 1024 * 1024;
const MAX_BOXES: usize = 4096;
const MAX_PSSH: usize = 64;

fn u32_at(bytes: &[u8], at: usize) -> Result<u32, Error> {
    let end = at.checked_add(4).ok_or(Error::InvalidData)?;
    let n: [u8; 4] = bytes.get(at..end).ok_or(Error::InvalidData)?.try_into().map_err(|_| Error::InvalidData)?;
    Ok(u32::from_be_bytes(n))
}
fn validate_pssh(body: &[u8]) -> Result<(), Error> {
    // FullBox version/flags + system ID + optional KID table + data length.
    if body.len() < 24 || body[0] > 1 || body[1..4] != [0, 0, 0] { return Err(Error::InvalidData); }
    let mut at = 20usize;
    if body[0] == 1 {
        let count = u32_at(body, at)? as usize;
        at = at.checked_add(4).and_then(|n|count.checked_mul(16).and_then(|k|n.checked_add(k))).ok_or(Error::InvalidData)?;
    }
    let length = u32_at(body, at)? as usize;
    let end = at.checked_add(4).and_then(|n|n.checked_add(length)).ok_or(Error::InvalidData)?;
    if end != body.len() { return Err(Error::InvalidData); }
    Ok(())
}
fn scan(mut bytes: &[u8], top: bool, out: &mut Vec<u8>, boxes: &mut usize, pssh: &mut usize) -> Result<(), Error> {
    while !bytes.is_empty() {
        *boxes += 1;
        if *boxes > MAX_BOXES { return Err(Error::Capacity); }
        let short = u32_at(bytes, 0)?;
        let kind = bytes.get(4..8).ok_or(Error::InvalidData)?;
        let (header, size) = match short {
            0 => return Err(Error::InvalidData), // streaming length must be explicit
            1 => {
                let wide: [u8; 8] = bytes.get(8..16).ok_or(Error::InvalidData)?.try_into().map_err(|_| Error::InvalidData)?;
                (16, usize::try_from(u64::from_be_bytes(wide)).map_err(|_| Error::InvalidData)?)
            }
            n => (8, n as usize),
        };
        if size < header || size > bytes.len() { return Err(Error::InvalidData); }
        let (item, rest) = bytes.split_at(size);
        if kind == b"pssh" {
            *pssh += 1;
            if *pssh > MAX_PSSH || out.len()+size > MAX_BYTES { return Err(Error::Capacity); }
            validate_pssh(&item[header..])?;
            out.extend_from_slice(item);
        } else if top && kind == b"moov" {
            scan(&item[header..], false, out, boxes, pssh)?;
        }
        bytes = rest;
    }
    Ok(())
}
/// Return concatenated PSSH boxes in source order, or None when the init
/// segment carries no CENC initialization data. Do not infer key support.
pub fn cenc_init_data(segment: &[u8]) -> Result<Option<Vec<u8>>, Error> {
    if segment.len() > MAX_INIT { return Err(Error::Capacity); }
    let mut data = Vec::new();
    scan(segment, true, &mut data, &mut 0, &mut 0)?;
    Ok((!data.is_empty()).then_some(data))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn box_of(kind: &[u8;4], body: &[u8]) -> Vec<u8> {
        let mut b = ((8 + body.len()) as u32).to_be_bytes().to_vec();
        b.extend(kind); b.extend(body); b
    }
    fn fake_pssh(version: u8) -> Vec<u8> {
        let mut body=vec![version,0,0,0];
        body.extend([0x75;16]); // fictional system ID
        if version==1 {body.extend(1u32.to_be_bytes());body.extend([0x11;16]);}
        body.extend(4u32.to_be_bytes());body.extend(b"TEST");
        box_of(b"pssh",&body)
    }
    #[test] fn preserve_boxes_and_order() {
        let a=fake_pssh(0);let b=fake_pssh(1);
        let mut init=box_of(b"ftyp",b"test");
        init.extend(&a);init.extend(box_of(b"moov",&b));
        assert_eq!(cenc_init_data(&init),Ok(Some([a,b].concat())));
        assert_eq!(cenc_init_data(&box_of(b"free",b"pssh")),Ok(None));
    }
    #[test] fn reject_truncation_and_malformed_count() {
        let mut p=fake_pssh(1);assert_eq!(cenc_init_data(&p[..p.len()-1]),Err(Error::InvalidData));
        p[28..32].copy_from_slice(&u32::MAX.to_be_bytes());
        assert_eq!(cenc_init_data(&p),Err(Error::InvalidData));
        let mut p=fake_pssh(0);p[8]=2;
        assert_eq!(cenc_init_data(&p),Err(Error::InvalidData));
        assert_eq!(cenc_init_data(&[0,0,0,0,b'p',b's',b's',b'h']),Err(Error::InvalidData));
    }
    #[test] fn reject_excess_count_and_parse_large_header() {
        let p=fake_pssh(0);
        assert_eq!(cenc_init_data(&p.repeat(MAX_PSSH+1)),Err(Error::Capacity));
        let mut wide=vec![0,0,0,1,b'p',b's',b's',b'h'];
        wide.extend(((p.len()+8) as u64).to_be_bytes());wide.extend(&p[8..]);
        assert_eq!(cenc_init_data(&wide),Ok(Some(wide)));
    }
}
