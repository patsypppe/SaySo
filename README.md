# SaySo

A macOS menu bar app: hold a hotkey, say what you want, release, and it does it.

Status: Milestone 3 in progress. Exact commands run on your Mac at once. Anything else goes to
an agent on your own model, which can open apps, press keys, use menus, click, type and check
the screen (see [the checks](docs/manual-checks/milestone-3-agent.md)). It acts without asking
you to confirm. Terminals and password fields are off limits.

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
