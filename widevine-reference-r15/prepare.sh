#!/usr/bin/env bash
# Development-only packaging of our own generated silence; official public
# Shaka test credentials are fetched from the pinned documentation, never logged.
set -euo pipefail
umask 077
cd "$1"
curl --proto '=https' --proto-redir '=https' --retry 2 -fsSL \
  https://github.com/shaka-project/shaka-packager/releases/download/v3.9.3/packager-linux-x64 -o packager
echo '7a3cf35ad146fd7810b4ededab363c8a3e6121d1b2c8391f53863126186f9ee6  packager' | sha256sum -c
chmod 700 packager
curl --proto '=https' --proto-redir '=https' --retry 2 -fsSL \
  https://raw.githubusercontent.com/shaka-project/shaka-packager/v3.9.3/docs/source/tutorials/widevine.rst -o tutorial.rst
key="$(grep -m1 -oE -- '--aes_signing_key [0-9a-f]{64}' tutorial.rst | cut -d' ' -f2)"
iv="$(grep -m1 -oE -- '--aes_signing_iv [0-9a-f]{32}' tutorial.rst | cut -d' ' -f2)"
[[ "$key" =~ ^[0-9a-f]{64}$ && "$iv" =~ ^[0-9a-f]{32}$ ]]
ffmpeg -nostdin -loglevel error -f lavfi -i anullsrc=r=48000:cl=mono -t 4 -c:a aac clear.mp4
# Create a unique development-only content ID. This is not an Apple content ID.
content_id="$(printf 'slipmat-synthetic-%s-%s' "${GITHUB_RUN_ID:-local}" "${GITHUB_RUN_ATTEMPT:-1}" | xxd -p -c 256)"
./packager 'in=clear.mp4,stream=audio,output=encrypted.mp4' \
  --enable_widevine_encryption --clear_lead 0 \
  --key_server_url https://license.uat.widevine.com/cenc/getcontentkey/widevine_test \
  --content_id "$content_id" --signer widevine_test \
  --aes_signing_key "$key" --aes_signing_iv "$iv" \
  --mpd_output fixture.mpd >/dev/null 2>packager.log
unset key iv
rm -f tutorial.rst clear.mp4 packager.log
python3 - <<'PY'
from pathlib import Path
b=Path('encrypted.mp4').read_bytes()
assert len(b)<524288 and b'pssh' in b and b'tenc' in b and b'senc' in b
print('PASS local encrypted AAC fixture generated (no clear lead)')
PY
