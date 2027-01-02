# R27 native temporary EME control plane

This is a native source patch against pinned Blood, deliberately isolated from
the R18/R23 failed full builds. It replaces the EME rejection stubs for an
explicitly opted-in, disposable top-level about:blank document only.

- Real WebIDL bindings for MediaKeySystemAccess, MediaKeys, MediaKeySession,
  MediaKeyStatusMap, MediaEncryptedEvent and MediaKeyMessageEvent.
- Temporary session lifecycle, one audio-only configuration (AAC/CENC),
  actual native promise settlement, opaque host messages, one key status,
  media-element attachment, bounded buffers, request serial and epoch checks.
- Private debugger pipe controls enable/take/ack; not a page API. The public
  CI test uses only an invented fixture key system and arbitrary byte markers.
  It cannot acknowledge a usable key for that system. The user-provided CDM
  and its actual development-service test are kept local.
- The native CDM host remains sandboxed and fixture-bound in local testing;
  no authorized production media streaming or production EME advertisement.

Current check: upstream IDL generator accepted all new bindings and generated
dispatch tables; Python test syntax passes. Full compiler/runtime checks
must pass before claiming the native EME patch works. R27 is an EME-only
build (not the R14 PCM / R23 MSE combination); audio streaming integration,
multi-key status iteration, renewal, persistent sessions, certificate handling,
secure origin authorization, actual MusicKit compatibility and performance
measurements remain unfinished. No real production playback claims.
