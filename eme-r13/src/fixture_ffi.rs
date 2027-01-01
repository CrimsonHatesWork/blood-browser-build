use super::*;
use std::slice;

pub struct Fixture {
    state: Coordinator,
    session: u64,
    pending: Option<(u32, Ticket)>,
    delivered: usize,
    rejected: usize,
    statuses: usize,
    expirations: usize,
}

#[unsafe(no_mangle)]
pub extern "C" fn r13_fixture_create() -> *mut Fixture {
    let Ok(mut state) = Coordinator::fixture(1,true,FIXTURE_SYSTEM,true) else { return std::ptr::null_mut(); };
    let Ok(session) = state.create_session() else { return std::ptr::null_mut(); };
    Box::into_raw(Box::new(Fixture{state,session,pending:None,delivered:0,rejected:0,statuses:0,expirations:0}))
}

// Safety: the host owns a live, uniquely borrowed handle, and the byte range
// remains readable until this call returns. A zero-length range may be null.
unsafe fn bytes<'a>(p: *const u8, n: u32, cap: usize) -> Option<&'a [u8]> {
    if n as usize > cap { return None; }
    if n == 0 { return Some(&[]); }
    if p.is_null() { return None; }
    Some(unsafe { slice::from_raw_parts(p,n as usize) })
}

/// # Safety
/// Caller supplies a live fixture handle with exclusive access and valid byte ranges.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn r13_fixture_issue(h:*mut Fixture, code:u32, promise:u32, p:*const u8, n:u32) -> bool {
    let Some(f)=(unsafe{h.as_mut()}) else {return false;};
    let Some(data)=(unsafe{bytes(p,n,MAX_BYTES)}) else {return false;};
    if f.pending.is_some() || promise==0 {return false;}
    let op=match code {1=>Operation::Generate,2=>Operation::Update,3=>Operation::Close,_=>return false};
    let Ok(command)=f.state.issue(f.session,op,data) else{return false;};
    f.pending=Some((promise,command.ticket));
    true
}

/// # Safety
/// Caller supplies a live fixture handle with exclusive access and valid byte ranges.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn r13_fixture_event(h:*mut Fixture, code:u32, promise:u32,
    id:*const u8,id_n:u32, data:*const u8,data_n:u32) -> bool {
    let Some(f)=(unsafe{h.as_mut()}) else{return false;};
    let Some(peer)=(unsafe{bytes(id,id_n,MAX_ID)}) else{return false;};
    let Some(message)=(unsafe{bytes(data,data_n,MAX_BYTES)}) else{return false;};
    let ticket=if let Some((expected,ticket))=f.pending {
        if expected==promise {Some(ticket)} else{None}
    }else{None};
    let event=match code {
        1=>{let Some(ticket)=ticket else{return false;}; Event::SessionOpened{ticket,peer_id:peer.to_vec()}},
        2=>Event::Message{document:1,session:f.session,peer_id:peer.to_vec(),kind:MessageType::LicenseRequest,data:message.to_vec()},
        3=>{let Some(ticket)=ticket else{return false;}; Event::Resolved(ticket)},
        4=>{let Some(ticket)=ticket else{return false;}; Event::Rejected(ticket)},
        5=>Event::Closed{document:1,session:f.session,peer_id:peer.to_vec()},
        6=>{
            let Some((&tag, id))=message.split_first() else{return false;};
            let status=match tag {1=>KeyStatus::Pending,2=>KeyStatus::Expired,_=>return false};
            Event::KeyStatuses{document:1,session:f.session,peer_id:peer.to_vec(),entries:vec![KeyStatusEntry{id:id.to_vec(),status}]}
        },
        7=>{
            let Ok(raw)=<[u8;8]>::try_from(message) else{return false;};
            Event::Expiration{document:1,session:f.session,peer_id:peer.to_vec(),seconds:Some(f64::from_le_bytes(raw))}
        },
        _=>return false,
    };
    let Ok(out)=f.state.apply(event) else{return false;};
    for delivered in out {
        match delivered {
            Delivery::Settled{ok,..} => { f.pending=None; if !ok { f.rejected+=1; } },
            Delivery::Message{data,..} => {
                // Verify bytes arrived unchanged from the actual test CDM.
                if data!=b"TEST" {return false;}
                f.delivered+=1;
            }
            Delivery::Closed{..}=>(),
            Delivery::KeyStatuses{session}=>{
                let want=if f.statuses==0 {KeyStatus::Pending} else {KeyStatus::Expired};
                if f.state.key_status(session,b"FIXTURE")!=Some(want) {return false;}
                f.statuses+=1;
            },
            Delivery::Expiration{seconds,..}=>{
                if seconds!=Some(100.0) {return false;}
                f.expirations+=1;
            },
        }
    }
    true
}

/// # Safety
/// Caller supplies a live fixture handle with exclusive access and valid byte ranges.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn r13_fixture_completed(h:*mut Fixture) -> bool {
    let Some(f)=(unsafe{h.as_ref()}) else{return false;};
    f.state.phase(f.session)==Some(Phase::Closed)&&f.pending.is_none()&&f.delivered==1&&f.rejected==1&&f.statuses==2&&f.expirations==1
}

/// # Safety
/// Caller supplies a live fixture handle with exclusive access and valid byte ranges.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn r13_fixture_destroy(h:*mut Fixture) {
    if !h.is_null() {drop(unsafe{Box::from_raw(h)});}
}
