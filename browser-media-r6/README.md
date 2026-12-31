# R6 experimental native HTML media bridge

This iteration modifies the pinned upstream Blood Browser via an exact-match patch script. The original baseline workflow and R3/R5 are unchanged.

The renderer remains capability-free. A trusted local DevTools client explicitly enables a bridge only on a blank top-level document. The existing media resource loader parses a complete 16-bit WAV and transfers at most 4 MiB of inline WAV bytes through private CDP. It never hands page-specified paths to a process. The Rust bridge owns a preauthorized temporary resource and the R3 host. Native HTMLMediaElement.load/play/pause/currentTime now have an experimental acknowledgment path; a play Promise should stay pending until real native host acknowledgement. A separate CI test verifies actual browser operations, exact bytes, stale acks, source lifecycle and navigation behavior.

This is an **unverified candidate** until the R6 CI build and browser tests pass. The local patch application was checked, not the compiled browser. Only the explicitly enabled inline PCM WAV path is intended. No general HTTP media, MSE, live timing updates, natural-end polling, autoplay, multi-element, arbitrary source mutation, complete async cancellation, CDM or MusicKit support. Never expose the debug interface to the web. No Apple Music credentials or protected media.

The next iteration must fix compile/test failures, then strengthen the native state machine and extend Rust host transport. Keep the default disabled and do not replace Slipmat's existing backend.
