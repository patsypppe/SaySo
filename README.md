# SaySo

A macOS menu bar app: hold a hotkey, say what you want, release, and it does it.

Status: Milestone 2. Holding right Option and speaking runs the fixed commands: open,
switch to and quit apps, browser tabs, saved sites, Google search, scrolling and typing.
Speech is recognised on your Mac. Other wording can be understood by a model you set up
(see [the checks](docs/manual-checks/milestone-3-wording.md)); it can only pick one of these
commands. There is no multi-step AI agent yet. It acts without asking you to confirm.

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
