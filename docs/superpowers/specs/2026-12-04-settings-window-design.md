# Settings window and access switches

Date: 2026-12-04. Built at the owner's request ("a cool modern looking screen and all the
settings we can put in that"). The choices below were made by the builder, not reviewed first.

## Approaches

| | Web page in a glass window (chosen) | Native AppKit controls |
| --- | --- | --- |
| Look | Free layout, live timeline | Standard Mac form |
| Testing | Logic is plain Python; page can be rendered and pictured | Mostly untestable |
| Cost | One more Apple binding (`pyobjc-framework-webkit`) | More code |

The page is built into the app, has a content policy that allows no loading, refuses all
navigation and sends only small messages that Python checks.

## What it controls

Listening timers and mode, language, apps, folders, saved websites, app nicknames, safety
switches, assistant limits, panel position and linger, permissions and privacy. It cannot
change the model's address or key, or the hotkey. Changes apply at once and are saved to
`config.json`; a damaged `config.json` is never overwritten.

## Access switches (`policy.py`)

They only take away. The section 7 rules cannot be switched off.

| Switch | Default | Blocks |
| --- | --- | --- |
| App off | all on | Opening, quitting, keys, typing, menus, clicks, reading, scrolling, links to it |
| SaySo's own window | always | Everything above, so the assistant cannot change settings |
| Permanent delete | blocked | Empty Trash and delete-immediately keys, menus, buttons |
| Running code | blocked | Run, Terminal and palette routes in editors; Shortcuts; Automator |
| Saved websites only | off | Other links the assistant chooses |
| Screen reading | allowed | `read_screen` when off |

"Folders" are an allow list for opening by name. They do not restrict what can be browsed in
Finder; switching Finder off does that. None of the delete or code blocks is airtight.

## Not done

Asking for a spoken "yes" before destructive actions (proposed, awaiting the owner).
Choosing a different hotkey. Entering the model key in the window.
