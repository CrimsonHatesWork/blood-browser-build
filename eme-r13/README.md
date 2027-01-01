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
