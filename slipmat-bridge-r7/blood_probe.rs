// SPDX-FileCopyrightText: 2027 Slipmat custom contributors
// SPDX-License-Identifier: GPL-3.0-or-later

//! Capability probe, not an Apple Music playback backend.
use super::blood_pipe::BloodPipe;
use serde_json::{Value, json};
use std::{io, path::Path};

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

pub(crate) struct Session {
    pipe: BloodPipe,
    id: u64,
}
impl Session {
    pub(crate) fn new(executable: &Path) -> io::Result<Self> {
        Ok(Self { pipe: BloodPipe::spawn(executable)?, id: 0 })
    }
    pub(crate) fn call(&mut self, method: &str, params: Value, session: Option<&str>) -> io::Result<Value> {
        self.id += 1;
        let mut request = json!({"id": self.id, "method": method, "params": params});
        if let Some(session) = session {
            request["sessionId"] = json!(session);
        }
        self.pipe.send(&request.to_string())?;
        for _ in 0..64 {
            let reply: Value = serde_json::from_str(&self.pipe.receive()?)
                .map_err(|_| invalid("invalid CDP JSON"))?;
            if reply.get("id").is_none() {
                continue;
            }
            if reply["id"].as_u64() != Some(self.id) {
                return Err(invalid("unexpected CDP response id"));
            }
            if reply.get("error").is_some() {
                return Err(invalid("CDP method failed"));
            }
            return reply.get("result").cloned().ok_or_else(|| invalid("missing CDP result"));
        }
        Err(invalid("too many unsolicited CDP events"))
    }
}

/// Inspect only an isolated blank page. Never load Apple Music or copy profiles.
pub fn probe(executable: &Path) -> io::Result<Value> {
    let mut client = Session::new(executable)?;
    let pid = client.pipe.pid();
    let version = client.call("Browser.getVersion", json!({}), None)?;
    let target = client.call("Target.createTarget", json!({"url":"about:blank"}), None)?;
    let target = target["targetId"].as_str().ok_or_else(|| invalid("missing target"))?;
    let attached = client.call("Target.attachToTarget", json!({"targetId":target,"flatten":true}), None)?;
    let session = attached["sessionId"].as_str().ok_or_else(|| invalid("missing session"))?;
    let result = client.call("Runtime.evaluate", json!({
        "expression": "JSON.stringify({audio:typeof Audio==='function',mediaSource:typeof MediaSource==='function',eme:typeof navigator.requestMediaKeySystemAccess==='function',webAudio:typeof AudioContext==='function'})",
        "returnByValue": true
    }), Some(session))?;
    let caps: Value = serde_json::from_str(result["result"]["value"].as_str()
        .ok_or_else(|| invalid("missing capability report"))?)
        .map_err(|_| invalid("invalid capability report"))?;
    client.call("Target.closeTarget", json!({"targetId":target}), None)?;
    Ok(json!({"browser":version,"probePid":pid,"interfaces":caps,"appleMusicVerified":false,"cdmVerified":false}))
}
