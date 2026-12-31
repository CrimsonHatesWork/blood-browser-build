# R5: native Rust ↔ Blood media bridge

A Linux Rust library intended for Slipmat's daemon, not its GTK main thread. It uses the compiled Blood R3 media host directly (no Electron, Python, or Playwright in the library). The renderer remains unprivileged. The trusted caller supplies an already-authorized File, not a page-selected path; the Rust library copies a bounded finite file into private anonymous temporary storage, then passes a read-only inherited descriptor to the native Blood process. Source generations and serials are strictly checked, with bounded reply parsing, timeout, host termination and typed frame/millisecond conversion. No crates beyond Rust std; the test CLI is separate from the library.

## Reproduce

With the build-1 media host artifact and Rust 2024 toolchain:
    
    BLOOD_MEDIA_HOST=/absolute/path/to/media-lab cargo test
    cargo build --release

For the browser integration regression, put blood-browser, media-lab and the compiled CLI blood-media-bridge in a directory (rename the CLI to rust-media-bridge for this test). Install the R4 test dependency (Playwright) and run:

    BLOOD_BENCH_BIN_DIR=/path/to/bin python tests/browser.py

The browser test reuses R4's custom CDP binding only as a test harness, replacing Python's media supervisor with the Rust CLI. Test fixtures are generated silent WAV routed solely to ALSA null. No external network and no protected music.

## Tested

- Rust 1.100.1, actual compiled Blood R3 host: load, play, pause, seek in milliseconds, status, source replacement, stale generation rejection and failed process cleanup.
- Wire acknowledgment validation rejects stale/duplicate/malformed fields and DRM flags.
- Event reducer produces typed duration/load/play/playing/pause/seek/timeupdate/end transitions only from acknowledgments; rejects stale states. These are model events, not browser DOM events yet.
- Actual Blood Browser page to CDP test binding to compiled Rust supervisor to Blood R3, including navigation cleanup. Standard HTMLMediaElement.play still rejects NotSupportedError.
- PSS single sample, synthetic null audio: idle Rust CLI 0.178 MiB, loaded CLI 0.672 MiB + audio host 2.566 MiB, playing CLI 0.672 MiB + host 2.578 MiB. Not a production playback comparison. When linked into Slipmat, no separate CLI is needed; incremental memory not measured.

## Slipmat integration

Use the crate as a local Rust dependency. The library is synchronous and should run on a dedicated blocking worker or background task, never the GTK thread. The daemon should own one Bridge instance, mapping its validated Snapshot to the player's own duration/position/state and EventReducer outputs to the daemon event bus. Keep Electron as the default for Apple Music and retain queue, preferences and credential storage. No authenticated streaming, MusicKit API compatibility, MSE, or CDM implemented yet. Do not route Apple catalog IDs into a local file path or advertise support for protected content. This commit does not modify Slipmat itself.

Remaining: implement the real browser media loader boundary and native DOM play/pause/seek promise/event dispatch, rather than installing a page-level shim. The existing Blood engine intentionally has no host capability. The next patch must retain that isolation, handle origin policy and navigation explicitly, and test actual HTMLMediaElement operations against a rebuilt upstream browser. R5 provides the trusted Rust host and acknowledgment contract for this work.
