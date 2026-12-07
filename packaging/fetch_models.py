"""Downloads the Smart Turn model the app ships with, if it is not already there.

Usage: python packaging/fetch_models.py <folder>
The version is fixed by its address, size and SHA-256 (sayso/voice/smart_turn.py).
"""

import shutil
import sys
import urllib.request
from pathlib import Path

from sayso.voice import smart_turn

REVISION = "f766f81d3cfdf7737ac64aad813d91bbfd56bf93"
URL = (
    "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/"
    f"{REVISION}/{smart_turn.MODEL_FILE}"
)
TIMEOUT_S = 120


def fetch(folder: Path, url: str = URL) -> bool:
    """True if it downloaded, False if a good file was there. Raises on a wrong file."""
    target = folder / smart_turn.MODEL_FILE
    if smart_turn.check_model_file(target) is None:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response, partial.open("wb") as file:
            shutil.copyfileobj(response, file)
        if smart_turn.check_model_file(partial):
            raise ValueError("the downloaded model does not match its checksum")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return True


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: fetch_models.py <folder>", file=sys.stderr)
        return 2
    try:
        downloaded = fetch(Path(argv[0]))
    except (OSError, ValueError) as error:
        print(f"could not get the Smart Turn model: {error}", file=sys.stderr)
        return 1
    print("Smart Turn model downloaded" if downloaded else "Smart Turn model is there")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
