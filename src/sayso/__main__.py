"""Run with `python -m sayso`, or as the app inside the .app bundle."""

import sys
from dataclasses import replace

from sayso.brain.router import RouteContext
from sayso.cli import default_context, run_cli

MAC_MODULES = (
    "sayso.voice.audio",
    "sayso.voice.stt_apple",
    "sayso.voice.hotkey_tap",
    "sayso.ui.overlay",
    "sayso.ui.permissions_mac",
    "sayso.ui.menubar",
    "sayso.ui.settings_window",
    "sayso.actions.backend_mac",
    "keyring.backends.macOS",
    "onnxruntime",
    "sayso.app",
)


def start_app() -> int:
    from sayso.app import (
        run,  # imported here so other commands work without macOS libraries
    )

    return run()


def mac_context() -> RouteContext:
    """For `text` and `replay`: also use the real default browser (read only)."""
    from sayso.actions.backend_mac import MacBackend

    return replace(default_context(), default_browser=MacBackend().default_browser())


def main() -> None:
    is_mac = sys.platform == "darwin"
    raise SystemExit(
        run_cli(
            sys.argv[1:],
            start_app=start_app,
            check_modules=MAC_MODULES if is_mac else (),
            context=mac_context if is_mac else None,
        )
    )


if __name__ == "__main__":
    main()
