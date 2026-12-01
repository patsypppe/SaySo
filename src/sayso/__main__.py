"""Run with `python -m sayso`, or as the app inside the .app bundle."""

import sys

from sayso.cli import run_cli

MAC_MODULES = (
    "sayso.voice.audio",
    "sayso.voice.stt_apple",
    "sayso.voice.hotkey_tap",
    "sayso.ui.overlay",
    "sayso.ui.permissions_mac",
    "sayso.ui.menubar",
    "sayso.app",
)


def start_app() -> int:
    from sayso.app import (
        run,  # imported here so other commands work without macOS libraries
    )

    return run()


def main() -> None:
    modules = MAC_MODULES if sys.platform == "darwin" else ()
    raise SystemExit(run_cli(sys.argv[1:], start_app=start_app, check_modules=modules))


if __name__ == "__main__":
    main()
