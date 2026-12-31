"""Trusted Linux supervisor for Blood Media Lab R3. Not a web/DRM backend."""
import json
import os
import select
import stat
import subprocess
import tempfile
from pathlib import Path

MAX_BYTES = 64 * 1024 * 1024
MAX_REPLY = 4096
MAX_SAFE_JS_INT = (1 << 53) - 1

class BridgeError(Exception):
    pass

class Bridge:
    def __init__(self, executable, sources, device="null", timeout=3):
        self.executable = str(Path(executable).resolve(strict=True))
        # Paths/device originate from trusted invocation, not renderer requests.
        self.sources = dict(sources)
        self.device = device
        self.timeout = timeout
        self.generation = 0
        self.serial = 0
        self.proc = None
        self.snapshot = None
        self.buffer = bytearray()

    def _close(self):
        p, self.proc = self.proc, None
        self.snapshot = None
        self.buffer.clear()
        if p is None:
            return
        try:
            p.stdin.close()
            p.wait(timeout=0.3)
        except (OSError, subprocess.TimeoutExpired):
            p.terminate()
            try:
                p.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        finally:
            p.stdout.close()

    def close(self):
        self._close()

    def _spool(self, source):
        """Copy at most 64 MiB to private anonymous temporary storage.
        Decoder receives a read-only regular FD, never a caller-supplied pathname.
        """
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_BYTES:
                raise BridgeError("resource must be a bounded regular file")
            with tempfile.TemporaryFile(mode="w+b") as tmp:
                n = 0
                while True:
                    chunk = os.read(fd, min(65536, MAX_BYTES + 1 - n))
                    if not chunk:
                        break
                    n += len(chunk)
                    if n > MAX_BYTES:
                        raise BridgeError("resource exceeds limit")
                    tmp.write(chunk)
                if n != st.st_size or os.fstat(fd).st_mtime_ns != st.st_mtime_ns:
                    raise BridgeError("resource changed during acquisition")
                tmp.flush()
                return os.open(f"/proc/self/fd/{tmp.fileno()}", os.O_RDONLY | os.O_CLOEXEC)
        finally:
            os.close(fd)

    def _read_reply(self):
        import time
        deadline = time.monotonic() + self.timeout
        fd = self.proc.stdout.fileno()
        while b"\n" not in self.buffer:
            remain = deadline - time.monotonic()
            if remain <= 0 or not select.select([fd], [], [], remain)[0]:
                raise BridgeError("native host timed out")
            data = os.read(fd, MAX_REPLY + 1 - len(self.buffer))
            if not data:
                raise BridgeError("native host disconnected")
            self.buffer.extend(data)
            if len(self.buffer) > MAX_REPLY:
                raise BridgeError("native host reply too large")
        line, rest = self.buffer.split(b"\n", 1)
        self.buffer = bytearray(rest)
        try:
            v = json.loads(line)
        except (ValueError, UnicodeError):
            raise BridgeError("invalid native host reply") from None
        keys = ("generation", "serial", "state", "position", "duration", "rate", "channels", "bits")
        if (not isinstance(v, dict) or any(type(v.get(k)) is not int for k in keys)
            or v["generation"] != self.generation or v["serial"] != self.serial
            or v.get("accepted") is not True or type(v.get("ok")) is not bool
            or v["state"] not in range(1, 6) or not 0 <= v["position"] <= v["duration"] <= MAX_SAFE_JS_INT
            or not 8000 <= v["rate"] <= 192000 or v["channels"] not in (1, 2)
            or v["bits"] != 32 or v.get("drm") is not False):
            raise BridgeError("invalid or stale native host acknowledgment")
        return {k:v[k] for k in (*keys, "ok", "drm")}

    def _command(self, command, frame=None):
        if self.proc is None:
            raise BridgeError("no media loaded")
        self.serial += 1
        line = f"{self.generation} {self.serial} {command}"
        if frame is not None:
            line += f" {frame}"
        try:
            self.proc.stdin.write((line+"\n").encode("ascii"))
            self.proc.stdin.flush()
            reply = self._read_reply()
        except (BridgeError, OSError):
            self._close()
            raise BridgeError("native host transport failed") from None
        self.snapshot = reply
        if not reply["ok"]:
            raise BridgeError("native host rejected operation")
        return reply

    def load(self, source_id):
        if not isinstance(source_id, str) or source_id not in self.sources:
            raise BridgeError("unknown authorized source ID")
        try:
            fd = self._spool(self.sources[source_id])
        except OSError:
            raise BridgeError("cannot acquire authorized source") from None
        self._close()
        self.generation += 1
        self.serial = 0
        try:
            self.proc = subprocess.Popen(
                [self.executable, f"fd:{fd}", self.device, "--broker", str(self.generation)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                pass_fds=(fd,), close_fds=True, bufsize=0)
        finally:
            os.close(fd)
        try:
            return self._command("status")
        except BridgeError:
            self._close()
            raise

    def request(self, request):
        if not isinstance(request, dict):
            raise BridgeError("malformed request")
        op = request.get("op")
        if op == "load" and set(request) == {"op", "source"}:
            return self.load(request["source"])
        if op in ("status", "play", "pause", "seek") and type(request.get("generation")) is int:
            if request["generation"] != self.generation:
                raise BridgeError("stale source generation")
            if op == "seek" and set(request) == {"op", "generation", "frame"}:
                frame = request["frame"]
                if type(frame) is not int or not self.snapshot or not 0 <= frame <= self.snapshot["duration"]:
                    raise BridgeError("seek outside source")
                return self._command("seek", frame)
            if op != "seek" and set(request) == {"op", "generation"}:
                return self._command(op)
        raise BridgeError("unsupported request")
