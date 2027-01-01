//! Temporary-session control plane. This crate never decrypts or speaks to
//! license servers. Current provider is a fictional test CDM, not Widevine.
use std::collections::BTreeMap;

pub const FIXTURE_SYSTEM: &str = "org.slipmat.abi-test";
const MAX_SESSIONS: usize = 16;
const MAX_BYTES: usize = 64 * 1024;
const MAX_ID: usize = 256;
const MAX_MESSAGES: usize = 16;
const MAX_KEYS: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Unsupported, Insecure, InvalidState, InvalidData, Capacity, Stale, Unknown, Protocol,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase { New, Opening, Active, Closing, Closed, Failed }
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Operation { Generate, Update, Close }
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MessageType { LicenseRequest, LicenseRenewal, LicenseRelease, IndividualizationRequest }
// The fixture intentionally cannot report a usable key. Neither status nor
// expiration metadata is a decryption or provider authorization signal.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum KeyStatus { Pending, Expired, InternalError, Released, OutputRestricted, OutputDownscaled }
pub struct KeyStatusEntry { pub id: Vec<u8>, pub status: KeyStatus }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Ticket {
    pub document: u64,
    pub session: u64,
    pub request: u64,
    pub operation: Operation,
}
// Intentionally not Debug: callback bytes and peer IDs must not enter logs.
pub struct Command {
    pub ticket: Ticket,
    pub peer_id: Vec<u8>,
    pub data: Vec<u8>,
}
pub enum Event {
    SessionOpened { ticket: Ticket, peer_id: Vec<u8> },
    Resolved(Ticket),
    Rejected(Ticket),
    Message { document: u64, session: u64, peer_id: Vec<u8>, kind: MessageType, data: Vec<u8> },
    Closed { document: u64, session: u64, peer_id: Vec<u8> },
    KeyStatuses { document: u64, session: u64, peer_id: Vec<u8>, entries: Vec<KeyStatusEntry> },
    Expiration { document: u64, session: u64, peer_id: Vec<u8>, seconds: Option<f64> },
}
pub enum Delivery {
    Settled { ticket: Ticket, ok: bool },
    Message { session: u64, kind: MessageType, data: Vec<u8> },
    Closed { session: u64 },
    KeyStatuses { session: u64 },
    Expiration { session: u64, seconds: Option<f64> },
}
struct Session {
    phase: Phase,
    peer_id: Vec<u8>,
    pending: Option<Ticket>,
    close_event: bool,
    close_resolved: bool,
    messages: usize,
    keys: BTreeMap<Vec<u8>, KeyStatus>,
    expiration: Option<f64>,
}
pub struct Coordinator {
    document: u64,
    next: u64,
    sessions: BTreeMap<u64, Session>,
}
impl Coordinator {
    /// Test capability is not exposed to production web pages. Never accept
    /// a real key system based solely on successful native ABI initialization.
    pub fn fixture(document: u64, secure: bool, system: &str, temporary: bool) -> Result<Self, Error> {
        if !secure { return Err(Error::Insecure); }
        if document == 0 || system != FIXTURE_SYSTEM || !temporary { return Err(Error::Unsupported); }
        Ok(Self { document, next: 0, sessions: BTreeMap::new() })
    }
    fn id(&mut self) -> Result<u64, Error> {
        self.next = self.next.checked_add(1).ok_or(Error::Capacity)?;
        Ok(self.next)
    }
    pub fn create_session(&mut self) -> Result<u64, Error> {
        // Closed objects can remain queryable while their document is alive.
        // Bound total count and never reuse IDs within a document.
        if self.sessions.len() >= MAX_SESSIONS { return Err(Error::Capacity); }
        let id = self.id()?;
        self.sessions.insert(id, Session {
            phase: Phase::New, peer_id: Vec::new(), pending: None,
            close_event: false, close_resolved: false, messages: 0, keys: BTreeMap::new(), expiration: None,
        });
        Ok(id)
    }
    pub fn phase(&self, id: u64) -> Option<Phase> { self.sessions.get(&id).map(|s|s.phase) }
    pub fn key_status(&self,id:u64,key:&[u8])->Option<KeyStatus> {
        self.sessions.get(&id)?.keys.get(key).copied()
    }
    pub fn expiration(&self,id:u64)->Option<f64> { self.sessions.get(&id)?.expiration }
    pub fn issue(&mut self, id: u64, op: Operation, data: &[u8]) -> Result<Command, Error> {
        if data.len() > MAX_BYTES || (op == Operation::Close) != data.is_empty() {
            return Err(Error::InvalidData);
        }
        let session = self.sessions.get(&id).ok_or(Error::Unknown)?;
        let legal = matches!((session.phase,op),
            (Phase::New,Operation::Generate) |
            (Phase::Active,Operation::Update | Operation::Close));
        if !legal || session.pending.is_some() { return Err(Error::InvalidState); }
        let ticket = Ticket {document:self.document,session:id,request:self.id()?,operation:op};
        let session = self.sessions.get_mut(&id).ok_or(Error::Unknown)?;
        session.pending = Some(ticket);
        session.phase = match op {
            Operation::Generate => Phase::Opening,
            Operation::Update => Phase::Active,
            Operation::Close => Phase::Closing,
        };
        Ok(Command { ticket, peer_id: session.peer_id.clone(), data: data.to_vec() })
    }
    fn by_ticket(&mut self, ticket: Ticket) -> Result<&mut Session, Error> {
        if ticket.document != self.document { return Err(Error::Stale); }
        let session = self.sessions.get_mut(&ticket.session).ok_or(Error::Unknown)?;
        if session.pending != Some(ticket) { return Err(Error::Stale); }
        Ok(session)
    }
    fn by_peer(&mut self, document: u64, id: u64, peer_id: &[u8]) -> Result<&mut Session, Error> {
        if document != self.document { return Err(Error::Stale); }
        let session = self.sessions.get_mut(&id).ok_or(Error::Unknown)?;
        if peer_id.is_empty() || peer_id.len() > MAX_ID || session.peer_id != peer_id {
            return Err(Error::Protocol);
        }
        Ok(session)
    }
    pub fn apply(&mut self, event: Event) -> Result<Vec<Delivery>, Error> {
        match event {
            Event::SessionOpened {ticket,peer_id} => {
                if ticket.operation != Operation::Generate || peer_id.is_empty() || peer_id.len() > MAX_ID {
                    return Err(Error::Protocol);
                }
                if self.sessions.values().any(|s|s.peer_id == peer_id) { return Err(Error::Protocol); }
                let s = self.by_ticket(ticket)?;
                if s.phase != Phase::Opening { return Err(Error::InvalidState); }
                s.phase = Phase::Active;
                s.peer_id = peer_id;
                s.pending = None;
                Ok(vec![Delivery::Settled{ticket,ok:true}])
            }
            Event::Resolved(ticket) => {
                let s = self.by_ticket(ticket)?;
                if ticket.operation == Operation::Generate { return Err(Error::Protocol); }
                s.pending = None;
                let mut out = vec![Delivery::Settled{ticket,ok:true}];
                if ticket.operation == Operation::Close {
                    s.close_resolved = true;
                    if s.close_event {
                        s.phase = Phase::Closed;
                        out.push(Delivery::Closed{session:ticket.session});
                    }
                }
                Ok(out)
            }
            Event::Rejected(ticket) => {
                let s = self.by_ticket(ticket)?;
                s.pending = None;
                let mut out = vec![Delivery::Settled{ticket,ok:false}];
                if s.close_event {
                    s.phase = Phase::Closed;
                    out.push(Delivery::Closed{session:ticket.session});
                } else {
                    s.phase = if ticket.operation == Operation::Generate {
                        Phase::Failed
                    } else { Phase::Active };
                }
                Ok(out)
            }
            Event::Message{document,session,peer_id,kind,data} => {
                if data.is_empty() || data.len() > MAX_BYTES { return Err(Error::InvalidData); }
                let s = self.by_peer(document,session,&peer_id)?;
                if s.phase != Phase::Active { return Err(Error::InvalidState); }
                if s.messages >= MAX_MESSAGES { return Err(Error::Capacity); }
                s.messages += 1;
                Ok(vec![Delivery::Message{session,kind,data}])
            }
            Event::KeyStatuses{document,session,peer_id,entries} => {
                if entries.len()>MAX_KEYS { return Err(Error::Capacity); }
                let mut next=BTreeMap::new();
                for entry in entries {
                    if entry.id.is_empty() || entry.id.len()>MAX_ID || next.insert(entry.id,entry.status).is_some() { return Err(Error::InvalidData); }
                }
                let s=self.by_peer(document,session,&peer_id)?;
                if s.phase!=Phase::Active { return Err(Error::InvalidState); }
                if s.keys==next { return Ok(Vec::new()); }
                s.keys=next;
                Ok(vec![Delivery::KeyStatuses{session}])
            }
            Event::Expiration{document,session,peer_id,seconds} => {
                if seconds.is_some_and(|t| !t.is_finite() || t<0.0) { return Err(Error::InvalidData); }
                let s=self.by_peer(document,session,&peer_id)?;
                if s.phase!=Phase::Active { return Err(Error::InvalidState); }
                if s.expiration==seconds { return Ok(Vec::new()); }
                s.expiration=seconds;
                Ok(vec![Delivery::Expiration{session,seconds}])
            }
            Event::Closed{document,session,peer_id} => {
                let s = self.by_peer(document,session,&peer_id)?;
                if s.close_event || !matches!(s.phase,Phase::Active|Phase::Closing) {
                    return Err(Error::Stale);
                }
                s.close_event = true;
                s.keys.clear();
                s.expiration=None;
                if s.phase == Phase::Active {
                    s.phase = Phase::Closed;
                    let mut out = Vec::new();
                    if let Some(ticket) = s.pending.take() {
                        out.push(Delivery::Settled{ticket,ok:false});
                    }
                    out.push(Delivery::Closed{session});
                    return Ok(out);
                }
                if s.close_resolved {
                    s.phase = Phase::Closed;
                    return Ok(vec![Delivery::Closed{session}]);
                }
                Ok(Vec::new())
            }
        }
    }
    /// Navigation invalidates all pending work. No callback from the old
    /// document can settle a promise in the new one.
    pub fn navigate(&mut self, next_document: u64) -> Result<Vec<Delivery>, Error> {
        if next_document <= self.document { return Err(Error::Stale); }
        let mut out = Vec::new();
        for (id,s) in std::mem::take(&mut self.sessions) {
            if let Some(ticket) = s.pending { out.push(Delivery::Settled{ticket,ok:false}); }
            if s.phase != Phase::Closed { out.push(Delivery::Closed{session:id}); }
        }
        self.document = next_document;
        Ok(out)
    }
}

// Fixture-only C ABI. Each handle is thread-confined (or externally serialized)
// by its owning C++ host. Real vendor modules never enter this adapter.
mod fixture_ffi;
pub mod init_data;

#[cfg(test)]
mod tests {
    use super::*;
    fn test_context() -> Coordinator { Coordinator::fixture(1,true,FIXTURE_SYSTEM,true).unwrap() }
    fn opened(c: &mut Coordinator) -> (u64, Ticket, Vec<u8>) {
        let id=c.create_session().unwrap();
        let cmd=c.issue(id,Operation::Generate,b"fixture-init").unwrap();
        let peer=b"fixture-session".to_vec();
        assert!(matches!(c.apply(Event::SessionOpened{ticket:cmd.ticket,peer_id:peer.clone()}).unwrap().as_slice(),
            [Delivery::Settled{ok:true,..}]));
        (id,cmd.ticket,peer)
    }
    #[test] fn capability_gate() {
        assert!(matches!(Coordinator::fixture(1,true,"com.widevine.alpha",true),Err(Error::Unsupported)));
        assert!(matches!(Coordinator::fixture(1,false,FIXTURE_SYSTEM,true),Err(Error::Insecure)));
        assert!(matches!(Coordinator::fixture(1,true,FIXTURE_SYSTEM,false),Err(Error::Unsupported)));
    }
    #[test] fn temporary_lifecycle_and_opaque_message() {
        let mut c=test_context();
        let (id,old,peer)=opened(&mut c);
        assert!(matches!(c.apply(Event::Resolved(old)),Err(Error::Stale)));
        let msg=c.apply(Event::Message{document:1,session:id,peer_id:peer.clone(),
            kind:MessageType::LicenseRequest,data:b"test-marker".to_vec()}).unwrap();
        assert!(matches!(msg.as_slice(),[Delivery::Message{data,..}] if data==b"test-marker"));
        let u=c.issue(id,Operation::Update,b"fixture-response").unwrap();
        assert!(matches!(c.issue(id,Operation::Close,b""),Err(Error::InvalidState)));
        assert!(matches!(c.apply(Event::Resolved(u.ticket)).unwrap().as_slice(),[Delivery::Settled{ok:true,..}]));
        let close=c.issue(id,Operation::Close,b"").unwrap();
        assert!(c.apply(Event::Closed{document:1,session:id,peer_id:peer.clone()}).unwrap().is_empty());
        assert!(matches!(c.apply(Event::Resolved(close.ticket)).unwrap().as_slice(),
            [Delivery::Settled{ok:true,..},Delivery::Closed{..}]));
        assert_eq!(c.phase(id),Some(Phase::Closed));
        assert!(matches!(c.apply(Event::Closed{document:1,session:id,peer_id:peer}),Err(Error::Stale)));
    }
    #[test] fn close_resolve_before_closed_event() {
        let mut c=test_context();
        let (id,_,peer)=opened(&mut c);
        let close=c.issue(id,Operation::Close,b"").unwrap();
        assert_eq!(c.apply(Event::Resolved(close.ticket)).unwrap().len(),1);
        assert_eq!(c.phase(id),Some(Phase::Closing));
        assert!(matches!(c.apply(Event::Closed{document:1,session:id,peer_id:peer}).unwrap().as_slice(),
            [Delivery::Closed{..}]));
    }
    #[test] fn navigation_and_invalid_callbacks() {
        let mut c=test_context();
        let (id,_,peer)=opened(&mut c);
        let u=c.issue(id,Operation::Update,b"x").unwrap();
        assert!(matches!(c.apply(Event::Message{document:1,session:id,peer_id:b"wrong".to_vec(),
            kind:MessageType::LicenseRenewal,data:vec![1]}),Err(Error::Protocol)));
        assert!(matches!(c.navigate(2).unwrap().as_slice(),[Delivery::Settled{ok:false,..},Delivery::Closed{..}]));
        assert!(matches!(c.apply(Event::Resolved(u.ticket)),Err(Error::Stale)));
        assert!(matches!(c.apply(Event::Closed{document:1,session:id,peer_id:peer}),Err(Error::Stale)));
    }
    #[test] fn status_and_expiration_are_scoped_and_fail_closed() {
        let mut c=test_context(); let (id,_,peer)=opened(&mut c);
        let status=|document,status|Event::KeyStatuses{document,session:id,peer_id:peer.clone(),entries:vec![KeyStatusEntry{id:b"fixture-id".to_vec(),status}]};
        assert!(matches!(c.apply(status(1,KeyStatus::Pending)).unwrap().as_slice(),[Delivery::KeyStatuses{..}]));
        assert_eq!(c.key_status(id,b"fixture-id"),Some(KeyStatus::Pending));
        assert!(c.apply(status(1,KeyStatus::Pending)).unwrap().is_empty());
        assert!(matches!(c.apply(status(1,KeyStatus::Expired)).unwrap().as_slice(),[Delivery::KeyStatuses{..}]));
        let exp=|seconds|Event::Expiration{document:1,session:id,peer_id:peer.clone(),seconds};
        assert!(matches!(c.apply(exp(Some(f64::NAN))),Err(Error::InvalidData)));
        assert!(matches!(c.apply(exp(Some(100.0))).unwrap().as_slice(),[Delivery::Expiration{..}]));
        assert_eq!(c.expiration(id),Some(100.0));
        let dupe=Event::KeyStatuses{document:1,session:id,peer_id:peer.clone(),entries:(0..2).map(|_|KeyStatusEntry{id:b"fixture-id".to_vec(),status:KeyStatus::Pending}).collect()};
        assert!(matches!(c.apply(dupe),Err(Error::InvalidData)));
        assert_eq!(c.key_status(id,b"fixture-id"),Some(KeyStatus::Expired));
        c.navigate(2).unwrap();
        assert!(matches!(c.apply(status(1,KeyStatus::Pending)),Err(Error::Stale)));
    }
    #[test] fn rejects_and_caps() {
        let mut c=test_context();
        let id=c.create_session().unwrap();
        assert!(matches!(c.issue(id,Operation::Generate,&vec![0;MAX_BYTES+1]),Err(Error::InvalidData)));
        let req=c.issue(id,Operation::Generate,b"fixture-init").unwrap();
        assert!(matches!(c.apply(Event::Rejected(req.ticket)).unwrap().as_slice(),[Delivery::Settled{ok:false,..}]));
        assert_eq!(c.phase(id),Some(Phase::Failed));
        for _ in 1..MAX_SESSIONS { c.create_session().unwrap(); }
        assert!(matches!(c.create_session(),Err(Error::Capacity)));
    }
}
