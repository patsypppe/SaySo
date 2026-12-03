#!/bin/bash
# Builds and checks the development app: dist/SaySo.app
set -euo pipefail
cd "$(dirname "$0")/.."

uv run pyinstaller --noconfirm --clean --distpath dist --workpath build packaging/SaySo.spec
uv run python -I packaging/check_bundle.py dist/SaySo.app
codesign --verify --deep --strict dist/SaySo.app
dist/SaySo.app/Contents/MacOS/SaySo --check
echo "Built dist/SaySo.app"
