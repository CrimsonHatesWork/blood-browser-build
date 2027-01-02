# R28 native encrypted MSE fixture transport

Builds on the isolated R27 EME patch. It adds native MediaSource,
SourceBuffer, SourceBufferList, fixture-only object URL attachment, bounded
append transport, update events, end-of-stream acknowledgement and monotonic
encrypted-byte/PCM progress. One 64 KiB local synthetic stream, one AAC track,
one temporary session. Each operation has an epoch and serial. The public
fictional EME provider cannot acknowledge nonzero PCM progress.

The private R28 CDM host separately passed with the user-provided binary:
63 chunks of the exact locally generated encrypted fixture, 48 decrypted
AAC samples byte-checked, 8192 PCM frames submitted to ALSA null before the
final encrypted bytes arrived, 49152 total PCM frames. No decrypted bytes
returned to the browser or written to storage; no external music fetched.
It used a fixed FFmpeg CLI reference decoder, not in-process libav. The
actual existing Blood R14 runtime transported chunks via a disposable
diagnostic JS object; this is distinct from the new native MSE patch.
The private host, vendor binary and opaque license messages are not in the
public repository. The public test uses invented markers, not real media.

Local binding generation and generator freshness check passed. Native
compiler/runtime checks are pending. Production MSE time ranges, playback
clock, pause/seek, adaptive buffering, multiple tracks, real output device,
MusicKit and production authorization are not implemented by this revision.
