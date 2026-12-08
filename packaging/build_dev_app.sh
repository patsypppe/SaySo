#!/bin/bash
# Builds and checks the development app: dist/SaySo.app
set -euo pipefail
cd "$(dirname "$0")/.."

# Never rebuild under a running SaySo: it loads parts of itself from the bundle while it runs,
# and a replaced bundle makes those loads fail ("Something went wrong" on the first typing).
if pgrep -f "SaySo.app/Contents/MacOS/SaySo" >/dev/null; then
  echo "SaySo is open. Quit it from the menu bar, then build again." >&2
  pgrep -fl "SaySo.app/Contents/MacOS/SaySo" >&2
  exit 1
fi

uv run python -I packaging/fetch_models.py src/sayso/voice/models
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

# Keep the copy in Applications (the one you open) the same as this build.
# The build copy is then removed, so Spotlight finds only the one in Applications.
if [ -d /Applications/SaySo.app ]; then
  rm -rf /Applications/SaySo.app
  ditto dist/SaySo.app /Applications/SaySo.app
  rm -rf dist/SaySo.app
  echo "Updated /Applications/SaySo.app"
fi
