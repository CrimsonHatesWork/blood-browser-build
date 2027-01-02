#!/usr/bin/env bash
# Launch the existing native Slipmat UI with one combined Blood browser and
# the existing clear-media test worker, never with the installed Electron daemon.
set -euo pipefail
if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "usage: $0 /path/to/r22-prototype-directory /path/to/r33-blood-browser [--audible]" >&2
  exit 2
fi
bundle="$(realpath -e -- "$1")"
browser="$(realpath -e -- "$2")"
shift 2
[[ $# -eq 0 || "$1" == --audible ]] || exit 2
for exe in "$bundle/slipmat" "$bundle/slipmatd" "$bundle/media-lab" "$browser"; do
  [[ -f "$exe" && -x "$exe" ]] || { echo "Missing executable: $exe" >&2; exit 1; }
done
runtime="$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/slipmat-blood-r33.XXXXXX")"
chmod 700 "$runtime"
export SLIPMAT_BLOOD_PROTOTYPE_SOCKET="$runtime/blood-prototype.sock"
export XDG_CONFIG_HOME="$runtime/config" XDG_CACHE_HOME="$runtime/cache" XDG_DATA_HOME="$runtime/data"
daemon=
cleanup() {
  if [[ -n "$daemon" ]]; then
    kill -TERM "$daemon" 2>/dev/null || true
    wait "$daemon" 2>/dev/null || true
  fi
  rm -rf -- "$runtime"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo "Blood prototype: generated local audio only. No Apple Music account or playback." >&2
"$bundle/slipmatd" --blood-prototype-ipc "$browser" "$bundle/media-lab" "$@" &
daemon=$!
for _ in {1..100}; do
  [[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] && break
  kill -0 "$daemon" 2>/dev/null || { echo "Blood daemon failed" >&2; exit 1; }
  sleep .1
done
[[ -S "$SLIPMAT_BLOOD_PROTOTYPE_SOCKET" ]] || { echo "Blood daemon timed out" >&2; exit 1; }
"$bundle/slipmat"
