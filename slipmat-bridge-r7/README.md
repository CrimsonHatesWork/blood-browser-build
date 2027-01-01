# R7: native private browser transport for Slipmat
Status: transport verified against baseline Blood 0.1.1; daemon capability probe pending full Cargo build.
No Apple Music or DRM playback is claimed. No account/profile data is used.

`python3 slipmat-bridge-r7/apply.py /path/to/slipmat-r27-source` adds the Linux-only
Rust transport and capability probe to the player module, plus an explicit diagnostic
entry point. Normal Electron startup, playback, queues and settings are unchanged.
After building slipmatd, run `slipmatd --blood-browser-check /path/to/blood-browser`.
The isolated browser uses inherited private descriptors, not a TCP listener.

The independent transport test uses only Rust std and the baseline compiled browser:
`rustc --edition 2024 test_pipe.rs -o test_pipe && ./test_pipe /path/to/blood-browser`.

Exposed JavaScript interfaces are not proof of usable CDM/EME or MusicKit.
The probe explicitly reports both unverified.
