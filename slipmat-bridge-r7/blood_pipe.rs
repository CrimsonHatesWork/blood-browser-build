// SPDX-FileCopyrightText: 2027 Slipmat custom contributors
// SPDX-License-Identifier: GPL-3.0-or-later

//! Private Blood browser transport. Call only from a dedicated blocking worker.
//! No socket listener, profile sharing, account tokens or catalog requests.

use std::{
    io::{self, Read, Write},
    os::{
        fd::{AsRawFd, FromRawFd, OwnedFd},
        unix::{net::UnixStream, process::CommandExt},
    },
    path::Path,
    process::{Child, Command, Stdio},
    time::{Duration, Instant},
};

const MAX_FRAME: usize = 6 * 1024 * 1024;
const TIMEOUT: Duration = Duration::from_secs(10);

unsafe extern "C" {
    fn fcntl(fd: i32, cmd: i32, ...) -> i32;
    fn dup2(old: i32, new: i32) -> i32;
    fn kill(pid: i32, sig: i32) -> i32;
}

/// Duplicate above the two reserved child descriptors so remapping cannot alias.
fn high_fd(stream: &UnixStream) -> io::Result<OwnedFd> {
    // SAFETY: F_DUPFD_CLOEXEC takes an integer minimum, returns a new owned FD.
    let fd = unsafe { fcntl(stream.as_raw_fd(), 1030, 10) };
    if fd < 0 {
        Err(io::Error::last_os_error())
    } else {
        // SAFETY: successful fcntl returned a new descriptor.
        Ok(unsafe { OwnedFd::from_raw_fd(fd) })
    }
}

pub struct BloodPipe {
    child: Child,
    input: UnixStream,
    output: UnixStream,
    pending: Vec<u8>,
}

impl BloodPipe {
    pub fn spawn(executable: &Path) -> io::Result<Self> {
        let executable = executable.canonicalize()?;
        let (input, child_in) = UnixStream::pair()?;
        let (output, child_out) = UnixStream::pair()?;
        let read_fd = high_fd(&child_in)?;
        let write_fd = high_fd(&child_out)?;
        let mut command = Command::new(executable);
        command
            .args(["--remote-debugging-pipe", "--no-startup-window"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .process_group(0);
        // SAFETY: descriptors live until spawn returns; only async-signal-safe
        // dup2 is called in the forked child, and source FDs are disjoint.
        unsafe {
            command.pre_exec(move || {
                if dup2(read_fd.as_raw_fd(), 3) < 0 || dup2(write_fd.as_raw_fd(), 4) < 0 {
                    return Err(io::Error::last_os_error());
                }
                Ok(())
            });
        }
        let child = command.spawn()?;
        Ok(Self { child, input, output, pending: Vec::new() })
    }

    pub fn pid(&self) -> u32 { self.child.id() }

    pub fn send(&mut self, json: &str) -> io::Result<()> {
        if json.is_empty() || json.len() >= MAX_FRAME || json.as_bytes().contains(&0) {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "invalid CDP frame"));
        }
        let deadline = Instant::now() + TIMEOUT;
        for mut bytes in [json.as_bytes(), &[0]] {
            while !bytes.is_empty() {
                let timeout = remaining(deadline)?;
                self.input.set_write_timeout(Some(timeout))?;
                let n = self.input.write(bytes)?;
                if n == 0 { return Err(io::ErrorKind::WriteZero.into()); }
                bytes = &bytes[n..];
            }
        }
        Ok(())
    }

    pub fn receive(&mut self) -> io::Result<String> {
        let deadline = Instant::now() + TIMEOUT;
        loop {
            if let Some(i) = self.pending.iter().position(|&byte| byte == 0) {
                let frame: Vec<u8> = self.pending.drain(..=i).collect();
                return String::from_utf8(frame[..i].to_vec())
                    .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "non-UTF8 CDP frame"));
            }
            if self.pending.len() >= MAX_FRAME {
                return Err(io::Error::new(io::ErrorKind::InvalidData, "CDP frame exceeds limit"));
            }
            self.output.set_read_timeout(Some(remaining(deadline)?))?;
            let mut buf = [0; 8192];
            let cap = buf.len().min(MAX_FRAME - self.pending.len());
            let n = self.output.read(&mut buf[..cap])?;
            if n == 0 { return Err(io::ErrorKind::UnexpectedEof.into()); }
            self.pending.extend_from_slice(&buf[..n]);
        }
    }
}

fn remaining(deadline: Instant) -> io::Result<Duration> {
    let left = deadline.saturating_duration_since(Instant::now());
    if left.is_zero() { Err(io::ErrorKind::TimedOut.into()) } else { Ok(left) }
}

impl Drop for BloodPipe {
    fn drop(&mut self) {
        // SAFETY: this child is our dedicated, unreaped process group leader.
        // Terminate the browser and its page processes, then reap the leader.
        unsafe { kill(-(self.child.id() as i32), 9); }
        let _ = self.child.wait();
    }
}
