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

## Typing, files and "it"

- **Typing is dictation.** Everything after "type" goes into the box as you said it, even when
  it sounds like a question ("type give me the answer for leetcode 145"). SaySo does not send
  it unless you say "and send it". To have it write something for you, say "compose" or
  "draft". If a word you typed was heard unclearly, SaySo types it but does not send; say
  "send it" once you have checked.
- **Type in Word and Pages.** Their page is not a text field to macOS, so typing there is allowed for apps on a
  short list (Settings → Apps → "Type on the page"). Controls, password fields and terminals stay refused.
- **Scroll, undo and one-key commands by phrase.** "Scroll all the way down", "a little up", "page down", "undo that three times", "reload" (browsers only), "go to youtube" and "look up cheap flights" run without asking the assistant. Nothing is sent unless you say so: a send button, menu item or Mail's send key after typing is held until you say "send it".
- **Open a file by name.** After you add a folder under Settings, Folders: "open keys dot py",
  "open router py in VS Code". SaySo looks only inside your saved folders, asks when two files
  match, and will not open key files (`.env`, keys, certificates) or files that would run.
- **Follow-ups.** "send it", "undo that", "go back", "save" act on the app in front. "The other
  one" picks the other reading after a choice. "Never mind" does nothing.
- **Mail (Gmail).** "Email to sam at example dot com subject lunch body see you at one" opens a
  filled-in Gmail draft in one step. It is never sent. In an open draft, "subject is …", "body
  …", "cc …" and "bcc …" fill that field with no assistant, and "send it" uses the mail app's own
  send key (Command+Return in Gmail and Outlook, Command+Shift+D in Mail).
- **Spoken results (off by default).** Settings, Appearance, "Say results aloud": SaySo says a
  short sentence when it is done ("Opened Notes."). It never reads out your words or anything
  from the screen. In tap mode it listens again after the voice ends; a tap cuts it short.
- **Tokens.** The count for today sits next to the menu bar icon and updates after every
  answer. Settings, Appearance can show it in a small corner panel too, or hide it.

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
