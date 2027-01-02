# R37 local-origin media and CDM integration

**Not a production Apple Music client.** The local CDM path has an actual
native ABI-10 worker that initializes an operator-supplied Widevine binary.
It accepts only a known generated test PSSH, returns the real opaque session
message through the existing native EME pipe and closes the temporary session.
No license server, content retrieval, or decryption is part of the new worker.
The CDM binary is not included in this repository or CI.

The browser patch adds explicit local-origin host registration (exact loopback
URL, document generation and epoch). The clear MSE provider is independent of
EME; an EME provider must be explicitly registered by a trusted host. Normal
unregistered web pages continue to reject Widevine. The private local CDM
host must not be treated as production provider certification. It has no
output protection implementation or authorized vendor/service integration.
The PCM worker provides a bounded generated-silence test sink; its clear AAC
test decodes a local fMP4 prefix and full stream via FFmpeg, submits actual
PCM to ALSA null, and checks end-of-stream and navigation isolation. This is
not a production streaming decoder (one track and 60,000 frames maximum).

## Build and validation

CI builds the patched browser with a non-decrypting test EME provider and clear
AAC fixture. The vendor binary and private account data are never sent to CI.
Run the private test only with your licensed local CDM, the pinned public
Chromium CDM ABI headers, and a network-denying sandbox filter:
```sh
clang++ -std=c++20 -O2 -I /path/to/cdm/headers -I cdm-host-r9 \
 normal-mse-r37/cdm_request_worker.cc -ldl -pthread -o cdm-request-worker
BLOOD_BROWSER=/path/to/r37/blood-browser python3 normal-mse-r37/test_cdm_local.py \
 --worker ./cdm-request-worker --cdm /path/to/libwidevinecdm.so \
 --seccomp /path/to/network-deny.bpf
```
The `--legacy-blank` switch exercises the already-built R34 baseline.
GCC may require a warning adjustment for the pinned vendor header's
ColorSpace declaration.

## MusicKit dependencies

R36 provides authenticated metadata via the official MusicKit JS consent
page, registered developer token, and Apple-issued Music User Token. The
normal-origin provider must still support a real licensed CDM integration,
standard EME configuration/session behaviors (CBCS, multiple keys, renewal
and certificates), full MSE streaming and audio output. The current local
test provider has none of those production guarantees. See Apple's MusicKit
developer documentation and the Widevine access program. No Apple account,
production license or protected music is requested by this revision.
