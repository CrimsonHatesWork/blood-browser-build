# R13 temporary EME coordinator

A native Rust control plane for a future Blood EME binding. It owns
document epochs, request IDs, temporary session lifetime, opaque message
routing, resolve/reject handling, close-order races, limits, and navigation
cancellation. No dependencies, network code, cryptography, keys, license
transport, CDM loading, persistent sessions or web-facing API. The only
constructible capability is the private non-decrypting test system, in a
secure context. Real Widevine is deliberately refused; CDM initialization
alone is not grounds for advertising it as a supported provider.

Current tests exercise the coordinator independently, not through Blood's
JavaScript runtime or the C++ CDM host. Future integration requires an
approved provider adapter and actual browser bindings. The existing Electron
baseline separately checks genuine standard EME temporary request generation
using an invented CENC initialization-data key ID and no license-server
traffic. No request body or session identifier is logged, no media is played.

The R13 extension links this coordinator as a Rust static library into the C++
ABI fixture host. It passes actual fixture callback identifiers and message
bytes across a narrow C ABI; Rust verifies the lifecycle in parallel with
the host's own checks. Real vendor modules are refused by this linked host.

R15 separates callbacks from Rust delivery: C++ copies bounded opaque
events into a queue under the callback lock, and the owning host thread
drains them after returning from the CDM. The queue rejects oversized or
null data ranges, excess total bytes and excessive event counts. The
linked adapter remains fixture-only; the real vendor module is still
used solely by the initialization probe and supported reference host.

R16 verifies an actual rejected duplicate update propagates from the ABI
fixture into Rust before a later close succeeds. No usable keys are synthesized.

R17 adds a bounded CENC initialization-data reader for future MSE encrypted
notifications. It retains entire standard PSSH boxes in source order and
validates versions, lengths, counts, and aggregate size, without interpreting
opaque payloads or assuming a supported key system. Tests use fictional IDs
and markers only. It is not yet connected to Blood's DOM or a real CDM.

The R15 reference workflow also runs the native parser against the actual
locally packaged development fixture before the supported Electron playback.
No PSSH data leaves the runner and no native CDM playback is implied.

R19 handles bounded key-status snapshots and expiration metadata in the Rust
coordinator. IDs remain opaque and the fictional fixture reports only pending
and expired, never usable. The actual ABI callbacks pass through the existing
queue into Rust. Tests cover stale documents, duplicate IDs, nonfinite expiry,
unchanged snapshots, and clear status on close. No real provider claims.
