"""Command-line entry: start the app, check imports, or score a phrase run."""

import importlib
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from sayso.scoring import run as run_score

USAGE = "usage: sayso [--check | score <phrases.jsonl> <transcripts.jsonl>]"
EXIT_FAILURE = 1
EXIT_USAGE = 2


def _check(modules: Sequence[str]) -> int:
    for name in modules:
        try:
            importlib.import_module(name)
        except ImportError:
            print(f"import failed: {name}", file=sys.stderr)
            return EXIT_FAILURE
    print("imports ok")
    return 0


def _score(phrases: str, heard: str) -> int:
    try:
        print(run_score(Path(phrases), Path(heard)))
    except OSError:
        print("could not read one of the files", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE
    return 0


def run_cli(
    argv: Sequence[str],
    *,
    start_app: Callable[[], int],
    check_modules: Sequence[str] = (),
) -> int:
    if not argv:
        return start_app()
    if argv[0] == "--check" and len(argv) == 1:
        return _check(check_modules)
    if argv[0] == "score" and len(argv) == 3:
        return _score(argv[1], argv[2])
    print(USAGE, file=sys.stderr)
    return EXIT_USAGE
