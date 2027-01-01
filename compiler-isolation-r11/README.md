# R11 compiler isolation

The pinned upstream baseline compiled successfully, while the R6 media patch
caused access-check failures in unrelated upstream methods. This experiment
keeps all DOM functions unchanged and compares two independent builds:

* scalar: add one default-initialized u64 to HtmlState
* state: add the exact R6 NativeMediaBridge declaration and field, without its functions

Use the baseline's compiler, source revision and cold query mode. Do not
disable access checking or edit unrelated functions. Success does not establish
R6 native media support; a failed scalar build implicates a more general
compiler issue than the media bridge's implementation.

R11 result: scalar passed, nested state failed with the same 20 unrelated
refusals as the full R6 patch (GitHub Actions 53112551773).
R12 tests a flat version of exactly the same fields, with no logic changes,
as the control for the full R6 flat-layout patch. The original comparison
is preserved in commit 0cae5a284a2be5ed954e4f1192017c0ca883f220.

R12 flat-only and full flat patch failed with 35 second-class closure
refusals in unrelated functions. R14 returns to the single scalar layout
that passed R11, using a private GC-rooted runtime object for media state.
The previous control is frozen and available as a manual-only workflow.
