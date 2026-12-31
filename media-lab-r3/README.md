# Blood Media Lab R3

R3 advances R2's native audio backend with high-resolution PCM output and a separately compilable, capability-free browser-facing protocol. Slipmat and upstream Blood Browser sources remain unmodified. The browser DOM, network transport, MSE and DRM are not implemented by this release.

## Build investigation

The checked-out upstream Blood Browser contains 390,367 lines of Blood within pkg, including 209,351 in pkg/engine. Its install.sh and .github/workflows/programs.yml document approximately 17 GB compiler peak and recommend 20 GB RAM+swap. The comment explicitly says the peak is independent of thread count. The exact allocation breakdown of a full browser build has not been measured here.

This execution environment exposed 10,206,448 KiB RAM and no swap. Attempted pinned dependency fetch with Blood 0.0.21; Git failed certificate verification for the official GitHub repository. No TLS verification was disabled. No full build attempted as both dependencies and memory were blockers. Compiling by isolated package makes incremental work possible.

R3 fresh workspace and object-cache build: 4.9 s elapsed, compiler self-profile peak RSS 171.1 MiB. Standard library prebuilt store remained available. Blood compiler 0.0.21, Clang 23.1.7, BLOOD_CPU=generic.

## Changes

- PCM conversion now uses sf_readf_int and ALSA S32_LE, 8 KiB maximum 1024-frame stereo sample block. This preserves 24-bit integer sample precision in the tested capture route. Actual device formats, mixer, volume controls, resampling and bit-perfect hardware output remain unverified.
- Native audio broker mode requires an inherited readable regular-file descriptor, not a pathname. It reopens /proc/self/fd/N for independent file position, rejects stdin/stdout/stderr, directories, pipes and O_PATH descriptors, then closes the child's inherited copy. Trusted launch code must authorize the descriptor and device and terminate old processes. A local-file CLI remains available separately for trusted use.
- Pure pkg/mediaproto package has caps: [] and no FFI. Request parser, generation/serial gate and browser-side snapshot reducer compile and pass tests independently. Stale generations, duplicate/out-of-order replies, unissued serials and malformed states are rejected.
- Host mode requests include generation and monotonically increasing serial. Responses differentiate accepted from successful commands. Rejected messages cannot apply to client state.
- No DRM; reported capability remains false.

## Verified

1. Exact signed 24-bit raw synthetic sample pattern through WAV -> libsndfile -> S32 ALSA file plugin; every sample matched expected left-aligned 32-bit representation.
2. Same sample pattern through lossless FLAC -> ALSA file plugin; exact match.
3. Native local-file self-test from R2: seek, pause, end, restart and DRM denial.
4. IPC from a sealed Linux memfd passed from a separate process, with parent descriptor offset unchanged. Invalid generation, duplicate serial, malformed commands, invalid seek, overlong input, embedded NUL and forbidden pathname broker were rejected.
5. Two Blood protocol tests passed, one for the gate and one for stale/unsolicited snapshot rejection.
6. ALSA output went to null or captured raw bytes, never to physical speakers; protected music was not used.

The memfd test holds the entire 10-second synthetic fixture in memory. This is a proof of safe source handoff, not a low-memory streaming design. Future streaming should use bounded buffering or controlled disk spooling; do not accumulate unlimited streams in memfds. Broker currently handles one source and polls status; no asynchronous notifications. A trusted host must manage process isolation, origin/resource policy and lifecycle. The inherited descriptor is not automatically guaranteed sealed; the caller provided a sealed descriptor for the test. Do not claim this is a hardened decoder sandbox.

## Run/build

The included generic x86-64 executable was tested on Debian 13. Dependencies: glibc, libsndfile.so.1, libasound.so.2. On Arch, install libsndfile and alsa-lib if missing.
Local authorized file playback (actual physical playback untested):

    ./media-lab "/path/to/local.flac" default

Automated synthetic tests (Python 3, FFmpeg for FLAC fixture):

    python3 test_r3.py

From this directory, with Blood 0.0.21 and Clang:

    BLOOD_CPU=generic blood build media_lab.main -o media-lab
    blood test pkg/mediaproto

## Browser-facing API

A trusted supervisor launches the media host with an inherited file descriptor (N >= 3), audio device and nonzero generation:

    media-lab fd:N default --broker 7

For example, commands on stdin:

    7 1 status
    7 2 play
    7 3 pause
    7 4 seek 24000
    7 5 quit

JSON response includes generation, serial, accepted, ok, state, position, duration, rate, channels, bits, drm. Positions and durations are frames; divide by sample rate for seconds. State: 0 empty, 1 ready, 2 playing, 3 paused, 4 ended, 5 failed. A generation identifies a specific source lifetime; serials must increase. On replacing a source, increment generation, close old host and ignore old results. The pkg/mediaproto View applies only accepted, valid responses from issued requests in the current generation.

## Integration status / next

The small packages are ready for integration but have not been added to the full browser tree. Upstream pkg/engine/web/html_media.blood already tags loads with source generations, and loader_events.blood routes responses there. Add a mediaproto package dependency, bridge the element's source generation, resolve audio bytes through the existing netio policy, hand an authorized bounded resource to mediahost, and dispatch playback events from accepted snapshots via the page event loop. Support cancellation on source changes or navigation and process failure. HTMLMediaElement.play() currently throws; keep it that way until a real host acknowledgment exists rather than falsely signaling playback. Need full browser build and real HTML5 playback testing before claiming integration. MSE, AAC/fMP4 coverage, authorized CDM/EME and Apple Music are subsequent milestones.
