# R4: trusted audio bridge prototype

Two milestones: (1) authorize and hand off bounded local audio resources, (2) acknowledge actual native playback state, pause and seek. This is an end-to-end integration test using the already compiled Blood Browser 0.1.1 and R3 Blood/C audio host from build 1. No upstream browser binary rebuild.

The page calls a **custom** mediaBridge JS interface. A CDP binding in exactly one trusted blank browsing context passes requests to a Python supervisor. That supervisor uses the existing Blood R3 generation/serial broker and native decoder. The supervisor owns the resource allowlist and output device. It rejects unknown resource IDs, symlinks, non-regular files and files larger than 64 MiB; copies in 64 KiB chunks to anonymous temporary storage and passes a read-only inherited descriptor. Temporary storage may be disk or tmpfs depending on host configuration. One host per source; replacement or page navigation tears down the old process. Responses must match generation and request serial and contain a valid position, duration, sample rate and state; process exit rejects the operation, not success. A 16-task bound revokes a flooding binding.

## Run

Extract both build-1 binary archives. In this directory, install the dependency in a Python virtual environment, then run:
    
    python -m pip install -r requirements.txt
    BLOOD_BENCH_BIN_DIR=/absolute/path/to/extracted/binaries python test_bridge.py

Playwright connects to Blood over local CDP; it does not launch or download Chromium. Tests generate silence only and route ALSA output to null. R3 WAV/FLAC bit-exact data tests were run in the previous benchmark. CDP is local and unauthenticated in this test; do not expose it over a network or navigate the trusted bridge page to arbitrary content. This proof of concept is not a hardened media sandbox.

## Limits and next steps

- No modification of HTMLMediaElement, no browser network-origin media handoff, no AudioContext/MSE or Widevine, no Apple Music. No claim that standard browser audio is implemented.
- Python supervisor / Playwright is test/host glue, not target production architecture. The media engine itself is Blood plus C FFI. There is extra driver memory; no integrated runtime PSS measurements recorded in R4. The intent is to port this supervisor boundary into the existing native trusted browser frontend, preserving the capability-free renderer.
- The 64 MiB cap is for finite local test resources; a streaming design needs bounded partial buffering rather than full-source spool. Physical playback and ALSA hardware timing are unverified.
- Next two work items: route actual HTMLMediaElement load requests through the existing netio authorization boundary to a native supervisor, and implement real play/pause/seek events and promise acknowledgments, including cancellation and failure propagation. The custom bridge tests are a reference for this port. Do not fake support via canPlayType or synthetic state.
