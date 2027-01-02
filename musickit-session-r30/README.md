# R30 MusicKit authorization compatibility probe

R30 consumes the existing Slipmat Electron sidecar's authorized `tokens`
NDJSON event over its private stdout pipe, not cookies or a token database.
It starts the sidecar only when Slipmat is stopped and closes it before opening
Blood. No user token is stored, printed, passed on argv, or used in CI.

The developer JWT's claims are inspected locally as a conservative origin
preflight, not as signature verification. Slipmat's current website developer
token is known to carry an Apple-only `root_https_origin` claim; this cannot
authorize an HTTP loopback app. R30 will not falsify the browser origin,
rewrite JWT claims, or forward this token to a different origin. In that case
it still exercises the public SDK with a deliberately invalid synthetic JWT.

For an app developer token explicitly authorizing the exact loopback origin,
the experiment configures the official MusicKit JS SDK and tries its public
`api.music` method on the read-only `/v1/me/storefront` endpoint with the
existing user token in the documented fetchOptions parameter. The API, not
the JWT preflight, decides whether the credential is valid. SDK authorization,
metadata success, and playback are separate flags. No media, license, playback,
or library modifications are requested. No private SDK setter is used.

The SDK loads only from Apple's public CDN. The probe uses a private debugging
pipe, a disposable tmpfs browser profile and a restrictive page CSP. No
user token is put in the page HTML. The SDK may reject the synthetic JWT,
reject the origin or not honor the per-request header; this is a compatibility
test, not a working authentication migration.

## Local usage

From the repository root, after quitting Slipmat and its daemon, with the
existing local subscription session (do not sign in or submit credentials
during the test):

    python3 musickit-session-r30/probe.py --browser /path/to/blood-browser --sidecar /opt/slipmat-custom/sidecar --electron /usr/share/slipmat/sidecar/node_modules/electron/dist/electron

The executable/path arguments are optional only where a default is specified
by the script. The default loopback port is 8765. Use `--port 0` for an
ephemeral SDK-only test. The script's stdout is a redacted status report.
Stop the daemon first; the probe will otherwise refuse. A separate registered
developer token must authorize that exact origin for the live handoff to be
eligible. It does not extract or emulate DRM or account cookies.

## Tests

    cd musickit-session-r30
    python3 -m unittest -v test_session.py

Public CI uses the checksum-verified compiled R28 browser, not Electron or
account credentials. It checks SDK loading and configuration with a fake token.
The local environment does not have network access to Apple's CDN or an
authenticated Electron profile. Real account reuse is not established.
