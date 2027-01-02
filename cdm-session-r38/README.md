# R38 CDM session and CBCS input layer

A native CDM-host component, not yet wired into the Blood JavaScript EME
session objects. The previous R37 browser workflow is separately being rebuilt.

* One vendor instance, up to eight simultaneous temporary sessions.
* Independent pending promise IDs and per-session bounded opaque message FIFO.
* License requests and renewal notifications retain their CDM message type.
* An explicitly authorized caller can submit opaque responses to the correct
  session. No license client, credentials, persistent storage, or network.
* CBCS input descriptor includes IV, KID, pattern, and checked subsample lengths.
* Output protection returns query failure rather than inventing HDCP support.

Compile and run offline (public pinned CDM ABI headers, as in R9):
```sh
clang++ -std=c++20 -O2 -Wall -Wextra -Werror -Icdm-host-r9/include \
  -Icdm-host-r9 cdm-session-r38/test_sessions.cc -pthread -ldl -o r38-test
./r38-test
```

Local private test with user-supplied CDM, isolated via bwrap and network-denying
seccomp: two simultaneous genuine temporary sessions, independent license
requests, CBCS synthetic encrypted input returned kNoKey, independent closure
passed. No license requested from any service, no music retrieved, no key
extraction. The binary is never uploaded to the public repository.
Renewal event routing and update promise lifecycle passed with simulated
callbacks only. Successful authorized CBCS decryption, actual renewal,
production streaming, output protection and browser integration remain open.
