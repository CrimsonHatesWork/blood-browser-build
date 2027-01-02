# R36: registered MusicKit account authorization and encrypted-media boundary

The goal is real authorized Apple Music playback without Electron. **It is not achieved by this revision.**

## Authorization path

1. A registered MusicKit developer token explicitly scoped to the local application origin is required. The website token from Slipmat's Electron application cannot authorize a different origin.
2. The local process serves a one-time consent page. The user explicitly opens it in a supported browser and authorizes through Apple's documented MusicKit JS flow.
3. A one-time same-origin callback returns the Apple-issued Music User Token to the local process. No Apple ID password, Electron cookies, browser profile inspection, token output or permanent token storage.
4. Blood opens a disposable profile on the exact same origin and sends two read-only official metadata requests: storefront and at most one library song. Only status codes and verification flags are returned. A successful result verifies metadata authentication, not playback or in-Blood SDK authorization.

Run from the repo root with your own registered developer token:
```sh
python3 music-auth-r36/auth.py --browser /path/to/blood-browser
```
Enter the developer token locally, open the one-time URL printed in the terminal, and grant permission. Do not send tokens to CI, this chat, or the repository. The default origin is http://127.0.0.1:8765. A different port must match the developer token's permitted origin. The authorization flow is not yet tested with an actual Apple account.

Check production API capabilities without a token:
```sh
python3 music-auth-r36/auth.py --browser /path/to/blood-browser --capabilities-only
```

The compiled R34/R35 Blood binary has public EME/MSE method names but returns false for ordinary-origin AAC MSE, CENC Widevine and CBCS Widevine. Its private fixture APIs aren't activated or used here. A licensed provider and a functioning normal-origin media pipeline remain prerequisites. No production media or DRM license is requested.

## Encrypted HLS scheduling

`encrypted-hls-r36` adds bounded, standalone Rust parsing for fMP4 HLS VOD, maps, explicit and implicit byte ranges, sequence numbers, per-segment keys, CENC/CBCS descriptors and discontinuities. It rejects unsupported encryption, unknown EXT-X features, live/unfinished playlists and malformed input. The opaque key descriptor is not opened. The submission gate requires a licensed provider to attest both scheme support and readiness for the initialization and media descriptor. This does not implement the actual provider, manifest fetching, adaptive/master/live HLS, integration into Blood MSE, or encrypted playback. Tested only with invented playlist data.

## Verification

```sh
BLOOD_BROWSER=/path/to/blood-browser python3 -m unittest discover -s music-auth-r36 -v
cargo test --manifest-path encrypted-hls-r36/Cargo.toml
```

The local cross-origin fetch test uses invented headers and a loopback server, not Apple's API. The real account test is strictly local and requires user consent and a valid registered token. Apple Developer documentation: https://developer.apple.com/documentation/applemusicapi/user-authentication-for-musickit
