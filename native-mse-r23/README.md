# R23: clear fragmented AAC browser experiment

R14 native audio (previously compiled and tested) is the base. R18 failed
during full browser compilation; its additional EME patch is not included.
R23 adds an opt-in, bounded, one-SourceBuffer MediaSource binding, blob URL
attachment, generation/serial-checked append acknowledgments and update events.
It remains disabled outside a private about:blank test document.

CI creates four seconds of silence locally, sends the fragment bytes through
the actual browser bindings, verifies exact byte identity, decodes using libav,
and hands verified 48 kHz mono PCM to the existing Rust/Blood audio worker.
The decoder is intentionally fixture-only. No network, account tokens, keys,
protected media or DRM bypass are used. ALSA null is the test sink.

Local: binding generation passed; FFmpeg CLI decoded 2,372 bytes in 5
fragments into 193,536 samples; Rust bridge and the real R14 Blood worker
accepted load, play, pause and seek. The C libav path and browser compiler
are CI checks, not locally verified.

This is append-then-decode, not production streaming MSE. It does not implement
buffered time ranges, seek/eviction in SourceBuffer, adaptive streaming,
MusicKit authorization or an authorized CDM. Widevine playback is unsupported.
Do not install as a replacement for the working Slipmat Electron backend.
