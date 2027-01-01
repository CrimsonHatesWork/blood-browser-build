# R15 authorized development reference

Uses the official CastLabs Electron release already used by Slipmat and the
public Widevine developer packaging/test-license service documented by Shaka
Packager. CI generates four seconds of silence, packages it with zero clear
lead, and verifies standard EME + MSE playback with genuine CDM license
processing, usable key status and media clock progress. No external media,
real songs, production content IDs, Apple accounts or license dumps.
No test keys, vendor binary or license response are distributed.
This is a reference test on the supported Electron host, not a custom Blood
Widevine integration or approval. A passing test would distinguish fixture
and service behavior from missing Blood browser support.
