# Native Blood fragmented MP4 framing

Incremental top-level ISO BMFF framing for the future MediaSource implementation.
Accepts arbitrarily split header/body input, returns complete init/media segments,
and rejects malformed order, indefinite box sizes and oversized buffered input.
R10 is not a full demuxer or decoder, nor does it implement encrypted media.
The integration test produces four seconds of silence encoded as fragmented AAC
using FFmpeg, and passes the result through Blood in 37-byte chunks.
