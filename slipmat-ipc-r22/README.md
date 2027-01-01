# R22 native Slipmat frontend protocol prototype

The R21 standalone console remains available. R22 adds a private Unix socket
for the existing GTK frontend's IPC and a distinct Prototype stage. It uses
the same Blood browser, native Rust bridge and native audio worker; no
Electron, account authorization, Apple catalog, protected media, or fake Ready.
The frontend uses its existing bottom bar and expanded player. Normal library,
search, Apple lyrics, writes and authentication remain unavailable in the
prototype. No new visualizer capture or lyrics requests are started there.

Use the provided launch-prototype.sh beside the four compiled files. It
isolates config/cache/data into a disposable directory while preserving
Wayland and PipeWire's real runtime paths. Default playback is a silent
fixture; pass --audible for a low amplitude 440 Hz test tone on ALSA default.
That is a test signal, not music. It starts paused. Closing the launcher
terminates the backend, and it never starts the installed Electron daemon.

Apply slipmat-r22.patch to the exact source from R21 with patch -p1 and build
cargo build --release -p slipmat -p slipmatd. The Rust/GTK build does not need
the Blood compiler; use the checksum-verified R14 browser/media host.
The compiled frontend has not been interactively exercised in the build
environment, which has neither a desktop display nor permission to create
AF_UNIX listening sockets. The normal socket test is test_ipc.py (run on
a desktop with Unix sockets). The --pipe flag uses exactly the same handler
over an inherited connected Unix socketpair in restricted environments.
No listener/reconnect claim is made on the basis of a socketpair test.

The R22 MusicKit SDK bootstrap CI run 53166552814 independently loaded the
public SDK and saw its loaded event, configure/getInstance functions, Web
Crypto, WebAssembly, and EME entry point. MediaSource was undefined. There
was no configured account or playback and the unsupported Widevine
provider wasn't enabled. Real MediaSource/SourceBuffer playback and an
approved Widevine integration remain required.

Local release builds and socketpair regression results are recorded in
test-results.json. The tests include natural end/replay, idle publication
suppression, and an audible-tone fixture directed to an ALSA null output.
The latter tests the tone path, not actual laptop speakers.
