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
