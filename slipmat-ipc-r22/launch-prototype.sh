#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
# Do not alter XDG_RUNTIME_DIR: Wayland/PipeWire still need its real socket.
runtime="$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/slipmat-blood.XXXXXX")"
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
./slipmatd --blood-prototype-ipc ./blood-browser ./media-lab "$@" &
daemon=$!
for _ in {1..100}; do
  [[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] && break
  kill -0 "$daemon" 2>/dev/null || { echo "Blood daemon failed" >&2; exit 1; }
  sleep .1
done
[[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] || { echo "Blood daemon timed out" >&2; exit 1; }
./slipmat
