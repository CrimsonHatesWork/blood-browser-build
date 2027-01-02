# R33 unified native launch bridge
Restore the R14 local clear PCM bridge on top of R29 EME/MSE/playback.
Both are opt-in private blank-document providers, and each refuses enabling
the other in the same document. No change to the normal web/DRM origin policy.
The existing R22 native GTK frontend/daemon can use the clear provider without
a second browser process or changing its JSON protocol.

Apply to the pinned unmodified browser tree with `python3 slipmat-launch-r33/apply.py browser`.
The full R34 build and lifecycle tests must pass before using the resulting
browser with the R22 frontend. From the build repository:
```sh
bash slipmat-launch-r33/launch.sh /path/to/r22-prototype /path/to/r34/blood-browser
```
This is the original Slipmat interface with isolated local generated test audio,
not a reimplementation of the interface, an authenticated Apple Music backend
or a new default launcher. The installed Electron backend is untouched.
