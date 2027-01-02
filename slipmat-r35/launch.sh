#!/usr/bin/env bash
set -euo pipefail
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[[ $# -eq 0 || ( $# -eq 1 && "$1" == --audible ) ]] || { echo 'Usage: launch.sh [--audible]' >&2; exit 2; }
runtime="$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/slipmat-blood-r35.XXXXXX")"
chmod 700 "$runtime"
export SLIPMAT_BLOOD_PROTOTYPE_SOCKET="$runtime/blood-prototype.sock"
export XDG_CONFIG_HOME="$runtime/config" XDG_CACHE_HOME="$runtime/cache" XDG_DATA_HOME="$runtime/data"
daemon=
cleanup() {
  if [[ -n "$daemon" ]]; then kill -TERM "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true; fi
  rm -rf -- "$runtime"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo 'R35 local fixture prototype only. Apple Music playback is NOT available.' >&2
"$base/slipmat-blood-r35" "$base/blood-browser" "$base/media-lab" "$@" &
daemon=$!
for _ in {1..100}; do
  [[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] && break
  kill -0 "$daemon" 2>/dev/null || exit 1
  sleep .1
done
[[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] || exit 1
"$base/slipmat"
