"""Command-line entry: start the app, or run one of the developer commands.

`text` and `replay` show what SaySo would do. They never execute anything.
"""

import importlib
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from sayso.brain.apps import scan_apps
from sayso.brain.router import RouteContext, route
from sayso.scoring import run as run_score
from sayso.storage.config import default_config_path, load_config
from sayso.voice.stt_fake import load_events

USAGE = (
    "usage: sayso [--check | text <words> | replay <events.jsonl> | "
    "score <phrases.jsonl> <transcripts.jsonl>]"
)
EXIT_FAILURE = 1
EXIT_USAGE = 2

ContextFactory = Callable[[], RouteContext]


def default_context() -> RouteContext:
    """The installed apps and the owner's settings. No front app: this is a terminal."""
    config = load_config(default_config_path()).config
    return RouteContext(scan_apps(), config.aliases, config.sites)


def _check(modules: Sequence[str]) -> int:
    for name in modules:
        try:
            importlib.import_module(name)
        except ImportError:
            print(f"import failed: {name}", file=sys.stderr)
            return EXIT_FAILURE
    print("imports ok")
    return 0


def _show_route(words: str, context: ContextFactory) -> int:
    result = route(words, context())
    print(f"route: {result.status}")
    if result.reason:
        print(f"reason: {result.reason}")
    for action in result.actions:
        args = " ".join(f"{key}={value}" for key, value in action.args.items() if key != "path")
        print(f"action: {action.name} {args}".rstrip())
    return 0


def _replay(path: str, context: ContextFactory) -> int:
    try:
        events = load_events(Path(path))
    except OSError:
        print("could not read the file", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE
    final = next((event.text for event in events if event.type == "final"), None)
    if final is None:
        print("no final transcript; nothing would run")
        return 0
    return _show_route(final, context)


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
    context: ContextFactory | None = None,
) -> int:
    make_context = context or default_context
    if not argv:
        return start_app()
    if argv[0] == "--check" and len(argv) == 1:
        return _check(check_modules)
    if argv[0] == "text" and len(argv) >= 2:
        return _show_route(" ".join(argv[1:]), make_context)
    if argv[0] == "replay" and len(argv) == 2:
        return _replay(argv[1], make_context)
    if argv[0] == "score" and len(argv) == 3:
        return _score(argv[1], argv[2])
    print(USAGE, file=sys.stderr)
    return EXIT_USAGE
