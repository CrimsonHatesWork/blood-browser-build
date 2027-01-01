# Exact Slipmat Electron CDM baseline

Slipmat r27 uses CastLabs Electron v44.1.0+wvcus (package-lock git commit
bbb3862120430db6fa3ffa1ce22c3b66fe99e0b8). The custom Arch package links
to the system-installed node_modules and includes neither Electron nor CDM.
This CI job installs the original vendor release and lets Electron's official
component updater install Widevine to an ephemeral profile. A loopback-only
page requests standard EME access and creates MediaKeys; no media, login,
license requests, persistent sessions or music are involved.

The job reports component presence and public ELF ABI symbol names only.
The vendor binary and profile are never uploaded or redistributed. This
does not establish permission to use the module outside Electron or prove
that Blood can host it. Blood needs separately authorized integration.

A separate initialization-only R9 probe uses the installed module's public
ABI and an empty environment. It does not open a session, generate a license
request, decode any data, alter identity or grant a media entitlement.
A successful initialization is a technical compatibility result only, not
vendor approval for redistribution or protected playback in Blood.

R13 extends the supported Electron EME test with a temporary session and
synthetic W3C Common SystemID initialization data. It attempts generation of
an opaque request and closes the session without contacting a license server
or supplying a response. The result is tracked separately from initialization;
this does not establish playback or a supported Blood CDM integration.
