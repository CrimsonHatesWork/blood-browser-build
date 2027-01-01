# R9: CDM ABI initialization probe

This is not a Widevine implementation. The C++ virtual ABI is defined by
Chromium's public CDM interface, so even a Blood application needs a small
native adapter or equivalent C++ ABI host. The pinned header is fetched from
the official Chromium CDM repository (BSD license); no proprietary binary
is included, retrieved or distributed.

Tests use a non-decrypting module under a distinct test key-system name.
The probe negotiates ABI 10, handles bounded allocation, initialization and timer callbacks, and
fails closed on unimplemented host services. It does not issue licenses,
open real sessions, process protected content, spoof output protection or
persist identifiers. No test fixture can pass as Widevine.

An authorized vendor-supplied binary may be evaluated locally by its licensed
operator with `cdm-probe --licensed-cdm /absolute/path/to/libwidevinecdm.so`.
An initialization pass is not sufficient for successful licensed playback.
Vendor access and redistribution terms must be satisfied independently:
https://developers.google.com/widevine/access

Next: establish approved CDM distribution; implement documented temporary
session lifecycle and typed browser EME objects, MSE audio demux/buffering,
and protected playback output according to the vendor's integration rules.

## R11 fixture lifecycle

The additional `--session-fixture` mode tests a temporary synthetic session
through the same ABI: create, opaque message callback, update, expected
rejection of remove, close and release of the session identifier. The fixture
accepts only a four-byte test marker and cannot decrypt. Strict callback order,
bounded identifiers and timeout checks prevent false-positive success. The
real vendor binary remains initialization-only; this test does not establish
real EME support or create actual keys, retrieve licenses or process media.

## R20 reusable module lifetime adapter

The public Chromium ABI loader is separated into `cdm_module.hh` using the
module/wrapper responsibility split found in Chromium's open-source
`media/cdm/cdm_module` and `cdm_wrapper`. It owns initialization, one typed
stable-ABI instance and final destruction, confined to its owning thread.
The host outlives the module. The non-decrypting fixture checks init/destroy/
deinit ordering and rejection paths; a real vendor module remains
initialization-only. This is an original small adapter using Chromium's
public ABI, not a copied or linked full Chromium adapter.
