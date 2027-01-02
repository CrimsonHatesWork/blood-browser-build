# R32 bounded clear streaming buffer
A fixed-size 3-second PCM ring, retaining 1 second of consumed audio. The
absolute frame cursor survives wraparound; append offsets, capacity, EOF,
pause and retained-window seek are enforced. Test feeds three minutes of
generated non-musical sample values through the ring and checks exact samples
without allocating a full track. No real audio, CDM, network, HLS parsing,
or production streaming verification. This is a component for a future
continuous clear stream worker, not a change to the R29 DRM fixture limits.

```sh
g++ -std=c++20 -O2 -Wall -Wextra -Werror test_window.cc -o test-window
./test-window
```
