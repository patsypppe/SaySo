"""Fails if an app bundle contains files that must never be shipped.

Usage: python packaging/check_bundle.py <bundle folder>
Checks file names (.env files, logs, transcripts) and looks for API keys inside
files. It never prints a key, only the file that holds it.
"""

import fnmatch
import re
import sys
from pathlib import Path

FORBIDDEN_NAMES = (".env", ".env.*", "*.log", "events.jsonl*", "test_transcripts*")
KEY_PATTERN = re.compile(rb"sk-ant-[A-Za-z0-9_-]{10,}")
MAX_SCAN_BYTES = 64 * 1024 * 1024


def problems(bundle: Path) -> list[str]:
    found: list[str] = []
    for path in sorted(bundle.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(bundle)
        if any(fnmatch.fnmatch(path.name, pattern) for pattern in FORBIDDEN_NAMES):
            found.append(f"{relative}: file that must not be shipped")
        elif path.stat().st_size <= MAX_SCAN_BYTES and KEY_PATTERN.search(path.read_bytes()):
            found.append(f"{relative}: looks like it contains an API key")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print("usage: check_bundle.py <bundle folder>", file=sys.stderr)
        return 2
    found = problems(Path(argv[0]))
    for line in found:
        print(line, file=sys.stderr)
    if found:
        return 1
    print("bundle clean")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
