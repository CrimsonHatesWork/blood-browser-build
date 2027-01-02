# R29 private fixture playback control

R29 separates decode progress from playback position and adds a private
host-acknowledged play/pause/seek control plane, monotonic presentation reports,
epoch/serial rejection, buffering/seekable range, currentTime and ended.
A pending play promise resolves only on a real accepted playing state.
The public non-decrypting fixture can only exercise waiting, rejection and
pause; it cannot acknowledge PCM playback or nonzero position.

The standalone C++ generated-silence test uses a fixed 60,000-frame retained
buffer (120,000 bytes), one paced worker, and ALSA null. It checks starvation,
pause, bounded backward seek, resumption, and end with real sink submissions.
The private CDM test separately passed 63 encrypted appends, 49,152 decoded
frames, PCM output before end of input, actual pause/seek/resume/ended, and
genuine temporary session closure. It uses the existing R14 Blood diagnostic
bridge, not the pending native R29 browser binary. No decrypted samples leave
the private sandbox; no production media is retrieved.

This is still a fixture-only clock with retained-window seeking, not a
production stream demuxer or real audio-device implementation. No physical
audio device was available. In-process decoding, seek outside the retained
window, real output timing and production MusicKit compatibility remain open.
Local IDL generation and C++ tests passed; full browser compiler/runtime
tests are separate gates.
