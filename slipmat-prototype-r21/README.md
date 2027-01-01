# R21 Slipmat daemon prototype

Builds into Slipmat's actual `slipmatd`, not a substitute diagnostic binary.
Explicit `--blood-prototype /path/to/blood-browser /path/to/media-lab` mode
loads a generated 12-second PCM silence fixture and uses the established
`Command`, `Event` and `PlayerState` types. One private Blood browser and one
native decoder worker are used. Input: play, pause, toggle, seek milliseconds,
status, quit. It starts paused. The ALSA null device prevents audio output in
CI. No account session, ordinary daemon socket, GTK UI, MusicKit, Widevine,
copyrighted media is involved. The usual
Slipmat launch and Electron configuration remain unchanged.

Apply R7 then this patch to r27 and build `cargo build -p slipmatd --release`.
`test.py` uses the actual daemon binary, checks its state and advancing audio
position, and samples proportional set size from the process tree when procfs
permits. The fixture is not subscription playback and cannot be used for catalog
IDs. It is the native player transport wired into the real daemon code.

## Local integration result

Built the release slipmatd offline in an Arch Linux x86_64 environment and
ran test.py against the checksum-verified R14 browser/native media worker.
See test-results.json. Full sampled process tree: 68.38 MiB PSS.
This is a synthetic null-output fixture, not a MusicKit/Widevine benchmark.
