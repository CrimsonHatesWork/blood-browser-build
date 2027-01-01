# R24: incremental clear AAC test pipeline

R23's staging path waits for endOfStream before decoding a complete WAV.
This separate experiment instead uses a single native libav decoder with
blocking pipe input, a 4096-byte AVIO buffer and a 1024-sample PCM conversion
block. ALSA null accepts bounded chunks directly; no full-track PCM spool.
No additional Chromium/Electron process, codec reinitialization per fragment,
or polling timer in the GTK UI is introduced. The Rust fixture coordinator
validates generation, monotonically increasing serial, exact locally generated
fixture bytes, bounded cumulative input and distinct PCM progress reports.
A general streaming transport will need nonblocking writes, cancellation,
time-based buffering, seek and pause controls, and a real output device.

Local verification: FFmpeg CLI reference decoder (headers unavailable in
workspace) -> compiled native C ALSA sink. Both the Python driver and compiled
Rust coordinator observed 8192 submitted samples before feeding the remaining
fragments (or EOF), then 193536 total samples. The ALSA null sink does not
measure actual audible presentation. Direct native libav integration is a
separate CI gate using the same sink. R24 does not modify the R23 browser
patch or the installed Slipmat binary; browser integration depends on R23.

This is four seconds of generated silence only. No account or DRM code,
license requests, media fetching or arbitrary playback.
