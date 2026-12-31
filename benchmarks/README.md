# Runtime baseline: build 1

Artifact from Actions run 53004778341; both archive SHA-256 checksums matched. Blood Browser 0.1.1, pinned upstream 9c506754218e68f97ae8f6f254641bc4c00d6dac. AMD EPYC 9V74 virtual host, Linux x86_64. Not measured on the target AMD A6.

## Reproduce

Extract the two binary tarballs in a directory. Install Python dependencies psutil and playwright, and the R3 runtime libraries (ALSA and libsndfile). No Chromium download is necessary: Playwright connects to Blood's own local CDP endpoint.

    BLOOD_BENCH_BIN_DIR=/path/to/binaries python3 runtime_bench.py

Runs only local synthetic HTML and a generated silent WAV; no external traffic or protected content. Samples Linux PSS/RSS across each process tree every 200 ms, with 3-second idle windows and 5-second loaded windows. CPU is sampled process CPU time over wall-clock time as percentage of one core, omitted when membership changes. Two runs gave loaded-page median PSS 23.79 and 24.16 MiB. Results JSON is the second run.

| Scenario | PSS (MiB) |
|---|---:|
| Browser server, no page | 7.37 |
| Blank live tab | 18.25 |
| Local HTML 500-row page | 24.16 |
| After tab closure | 9.30 |
| R3 media host ready | 2.56 |
| R3 media host during null-output sample window | 2.57 |

The separate browser and media-host numbers sum to ~26.7 MiB, but the components were NOT integrated or measured together. The browser workload is static, not MusicKit; no network streaming, DRM, album art or real audio output. ALSA null consumed the 20-second test stream faster than real time, so the host's CPU figure is not representative of real-time playback. Current environment's Chromium executable was unavailable; do not report a controlled Chromium comparison. User's prior Electron sidecar PSS of ~500 MiB was from an entirely different real playback workload.

R3 regression suite on downloaded binary passed exact 24-bit WAV and FLAC sample capture, sealed FD IPC lifecycle, and malformed/unauthorized FD rejection.

## Actual browser capability probes

- Audio constructor, fetch, crypto, WebSocket and WebAssembly exist (not full conformance tests).
- Calling play() rejects with NotSupportedError. HTMLMediaElement implementation is a metadata-only stub.
- MediaSource and AudioContext are undefined.
- navigator.requestMediaKeySystemAccess exists but Widevine request rejects NotSupportedError; upstream unconditionally rejects valid configurations.
- AAC canPlayType says probably, but upstream explicitly reports codec types without decoding them. Do not trust this capability claim.

## Integration milestone

Build an unprotected audio bridge first. Keep the browser's resource loader as authorization boundary; pass a bounded, authorized audio file descriptor to a native host; make playback/pause/seek acknowledge actual host state and source generation. Preserve existing sandbox/process separation, cancel pending requests on navigation/source replacement, avoid unbounded memory buffering, and test event/Promise behavior with generated WAV and FLAC. Only report codecs supported by the real decoder. Then add AAC/fMP4 and MSE streaming semantics; investigate legitimate CDM licensing/integration afterward. No DRM bypass or protected-content acquisition is included.

The next benchmark must measure the actual integrated browser/host on the same reproducible workload against Chromium and on the target laptop. A 24 MiB static-page baseline does not establish a 95% saving for Apple Music.
