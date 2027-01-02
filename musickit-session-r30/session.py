"""Consent-based handoff of Slipmat's existing MusicKit token event.
No cookie DB, browser profile scraping, impersonation, or credential persistence.
"""
import base64
import json
import os
import select
import signal
import subprocess
import time
from pathlib import Path

LIMIT = 65536

class Unavailable(Exception):
    """Carrying a fixed, non-secret diagnostic code only."""

def parse_session(event):
    if not isinstance(event, dict) or event.get("event") != "tokens" or event.get("authorized") is not True:
        return None
    dev = event.get("developerToken")
    user = event.get("musicUserToken")
    if not all(isinstance(v, str) and 0 < len(v) <= 16384 and all(32 < ord(c) < 127 for c in v) for v in (dev, user)):
        return None
    return dev, user

def origin_gate(developer_token, origin):
    """JWT claims are only a conservative preflight, never proof of validity."""
    try:
        parts = developer_token.split(".")
        if len(parts) != 3 or not all(parts):
            return "invalid-developer-token"
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        if not isinstance(payload, dict):
            return "invalid-developer-token"
        expiry = payload.get("exp")
        if type(expiry) not in (int, float) or not time.time() < expiry:
            return "expired-or-invalid-developer-token"
        if "root_https_origin" in payload:
            return "root-https-origin-restricted"
        origins = payload.get("origin")
        if not isinstance(origins, list) or origin not in origins:
            return "origin-not-explicitly-authorized"
        return "origin-claim-matches"
    except (ValueError, TypeError, UnicodeError):
        return "invalid-developer-token"

def assert_sidecar_stopped(sidecar):
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            comm = (proc / "comm").read_text().strip()
            if comm in ("slipmatd", "slipmat"):
                raise Unavailable("stop-slipmat-first")
            if comm.lower() == "electron":
                cwd = (proc / "cwd").resolve()
                if cwd == sidecar or "slipmat" in str(cwd).lower():
                    raise Unavailable("stop-slipmat-electron-first")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue

def collect(command, cwd, timeout=60):
    # The child is the existing sidecar, speaking its own private NDJSON protocol.
    # Never forward or log the raw stream.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLIPMAT_", "ELECTRON_", "NODE_"))}
    child = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             start_new_session=True)
    try:
        pending = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([child.stdout], [], [], min(0.5, max(0, deadline-time.monotonic())))
            if not ready:
                continue
            data = os.read(child.stdout.fileno(), 8192)
            if not data:
                break
            pending += data
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                if len(line) > LIMIT:
                    continue
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                session = parse_session(event)
                if session:
                    return session
            if len(pending) > LIMIT:
                raise Unavailable("sidecar-protocol-limit")
        raise Unavailable("no-authorized-session")
    finally:
        # EOF is the supported graceful shutdown. Escalate only our child group.
        child.stdin.close()
        try:
            child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        child.stdout.close()
