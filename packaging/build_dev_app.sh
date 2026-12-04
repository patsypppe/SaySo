#!/bin/bash
# Builds and checks the development app: dist/SaySo.app
set -euo pipefail
cd "$(dirname "$0")/.."

uv run pyinstaller --noconfirm --clean --distpath dist --workpath build packaging/SaySo.spec
uv run python -I packaging/check_bundle.py dist/SaySo.app

# Your own certificate keeps macOS permissions across rebuilds. Signed here, not by
# PyInstaller, which would also turn on the hardened runtime and block the microphone.
identity="${SAYSO_SIGN_IDENTITY-SaySo Local}"
if [ -n "$identity" ] && security find-identity -p codesigning | grep -F "\"$identity\"" >/dev/null; then
  codesign --force --sign "$identity" dist/SaySo.app
  echo "Signed with $identity"
else
  echo "No signing certificate: macOS will ask for permissions again."
fi

codesign --verify --deep --strict dist/SaySo.app
dist/SaySo.app/Contents/MacOS/SaySo --check
echo "Built dist/SaySo.app"
