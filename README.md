# SaySo

A macOS menu bar app: hold a hotkey, say what you want, release, and it does it.

Status: Milestone 2. Holding right Option and speaking runs the fixed commands: open,
switch to and quit apps, browser tabs, saved sites, Google search, scrolling and typing.
Speech is recognised on your Mac. Anything else is not supported yet (that is the AI agent
in Milestone 3). It acts without asking you to confirm.

## Build and run

```bash
uv sync
./packaging/build_dev_app.sh
open dist/SaySo.app
```

See [the Milestone 2 checks](docs/manual-checks/milestone-2.md) for permissions.

## Develop

```bash
uv run pytest                              # fake Mac, runs anywhere
SAYSO_MAC_TESTS=1 uv run pytest            # also reads from the real Mac
uv run python -m sayso text "open notes"   # shows what would run; runs nothing
```

See [the technical spec](SaySo%20v1%20Technical%20Spec.md).
