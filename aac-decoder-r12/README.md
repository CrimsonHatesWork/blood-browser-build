# R12 native AAC decoding proof

Pure Blood R10 framer emits complete init/media segments from the generated
fixture to stdout. Native libavformat/libavcodec read that bounded forward-only
stream over stdin, demux AAC and decode actual float PCM into an in-memory
statistics callback. Checks rate, channels, sample count, peak and rejects
encrypted packet metadata. No browser, network, license, media extraction or
protected content. The source is a generated four-second silence fixture.
No decoded audio is saved. This is not a general player or MSE implementation.
A future supported audio pipeline must negotiate format, buffering, clock,
seek and cancellation, and pass PCM to a playback sink.
