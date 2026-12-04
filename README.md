# SaySo

A macOS menu bar app: tap right Option, say what you want, pause, and it does it. Tap again
to stop listening. It stops by itself after 30 seconds with no words. To press and hold
instead, set `"listen_mode": "hold"` in `config.json`.

Status: Milestone 3 in progress. Exact commands run on your Mac at once. Anything else goes to
an agent on your own model, which can open apps, press keys, use menus, click, type and check
the screen (see [the checks](docs/manual-checks/milestone-3-agent.md)). It acts without asking
you to confirm. Terminals and password fields are off limits.

## Build and run

```bash
uv sync
./packaging/build_dev_app.sh
ditto dist/SaySo.app /Applications/SaySo.app   # first time only; later builds update it
```

Then open SaySo like any app, from Spotlight or the Applications folder. See
[the Milestone 2 checks](docs/manual-checks/milestone-2.md) for permissions.

The icon is drawn by `packaging/make_icon.py`.

## Listening

Short commands such as "new tab" run soon after you stop. A sentence that sounds unfinished
waits longer, so a pause to think does not cut you off. "Smart pause" under Settings,
Listening switches this off.

If SaySo mishears a name, say "no, I meant Claude". It remembers what you meant; the list is
under Settings, Websites & names. When two readings are close it shows numbered choices; say
"two", the name, or "never mind".

## Settings

Opening SaySo shows Settings; so does opening it again while it runs, or clicking its icon in
the menu bar and choosing Settings. Set the listening timers, switch apps off,
add folders to open by name, save websites and nicknames, and choose what SaySo must never
do. Changes apply at once. Permanent delete and running code are blocked until you allow them.

## History and tokens

Settings, History lists your last 200 commands and the tokens your model service counted
(today, last 7 days, all time). Assistant results on the floating panel show their count.
History is kept in `~/Library/Application Support/SaySo/history.json` on your Mac, and can be
switched off or cleared there.

## Develop

```bash
uv run pytest                              # fake Mac, runs anywhere
SAYSO_MAC_TESTS=1 uv run pytest            # also reads from the real Mac
uv run python -m sayso text "open notes"   # shows what would run; runs nothing
```

To measure speech and decisions, see
[the smart pause checks](docs/manual-checks/smart-pause-and-unclear.md).

See [the technical spec](SaySo%20v1%20Technical%20Spec.md).
