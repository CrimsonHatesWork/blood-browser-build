# R22 MusicKit SDK bootstrap

Tests the public MusicKit JS v3 bundle in the existing R14 browser. The
loopback fixture page has a restrictive content security policy: no fetch,
media, frame or worker requests, and only the specific public SDK script.
No MusicKit configuration, account sign-in, token, production track, license
or audio is requested. The capability report records only types and booleans.
Even a successful SDK load does not establish subscription playback.
A failure under the restricted page is a compatibility clue, not dispositive
evidence that the complete MusicKit app cannot ever load.
