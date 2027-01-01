# R8 native-only integration harness

R7 uses a private pipe to control a real browser and checks its capabilities.
R8 joins that transport to the R5 native Rust audio bridge and the R6 patched browser.
It requires the R6 binary; it uses only a generated 12-second PCM silence resource
and the ALSA null device. It checks actual decoder acknowledgments before DOM
play promises resolve, and handles load, play, pause and seek.

This harness is not an Apple Music player. The media request adapter is intentionally
restricted to exact generated fixture bytes. DRM, network media, MSE, and actual
MusicKit compatibility remain independently required.

R16 adds an explicit fail-closed Widevine capability check. Push regressions
use the known-good R14 browser artifact (run 53160064662); workflow_run
and manual invocations continue testing their selected browser builds.
