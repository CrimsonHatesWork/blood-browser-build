# Slipmat Blood R35 (diagnostic)
This is **not** an Apple Music playback client. It runs the native Slipmat UI against an isolated, fixture-only Rust daemon and the actual combined R34 Blood browser binary. No Electron fallback, no account data, no remote music. Requires x86_64 Linux; the bundled GTK UI is built for Arch Linux. The native sink defaults to null; `./launch.sh --audible` selects the ALSA default and plays quiet generated test tones. The UI is not visually verified in this environment.

## Test
Extract the bundle and run `./launch.sh --audible`. Disable --audible for a silent timing test. Use the player queue buttons to test transport. The native UI may show an empty library: only the three generated fixtures exist. Your installed Slipmat is not altered. Shuffle, volume control, persistence, catalog access and account sign-in inside the app are not supported here.
Run `python3 slipmat-r35/test_queue_ipc.py ./slipmat-blood-r35 ./blood-browser ./media-lab` to test headless queue behavior.

## Authentication
Run `python3 slipmat-r35/authorize.py` with your own registered MusicKit developer token for the exact loopback origin (default http://127.0.0.1:8765). Open the shown URL in a supported browser and authorize through Apple's own flow. The token stays local; the script does not collect your Apple password or export your Music User Token. Successful storefront verification applies only to that browser. The existing R31 `auth-registration-r31/check.py --browser ./blood-browser` separately probes configuration in Blood, not full authorization. The account test needs a valid developer token and has not been run with a real account.

## HLS
`python3 slipmat-r35/test_hls.py` uses FFmpeg to generate and decode local, unencrypted fMP4 HLS with an 8 KiB PCM read buffer. Not production HLS, not integrated with Blood.
## Known blockers
Blood's private EME provider is limited to a controlled local document. Production MusicKit needs the supported web origin authentication flow and compatible licensed encrypted media streaming, media pipeline and real output. None of these has been verified for Apple Music. No protected music or proprietary CDM is in this archive.
