# R31 registered developer-token configuration gate
A distinct step from R30's existing Electron session handoff. Use an app's
legitimately registered MusicKit developer token that explicitly authorizes
the same loopback origin. Read it locally over stdin or a hidden prompt.
No token argument, disk storage, cookies, origin spoofing, account authorization,
or playback. The actual MusicKit SDK is the authority on token acceptance.

```sh
python3 auth-registration-r31/check.py --browser /path/to/blood-browser
```

Real configuration cannot be tested without a valid registered developer
token, and user authorization separately requires an official sign-in flow.
This probe does not claim success from an invalid CI credential. Run
`python3 -m unittest -v test_check.py` in this directory.
