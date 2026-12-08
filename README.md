# SaySo

A macOS menu bar app: tap right Option, say what you want, pause, and it does it. Tap again
to stop listening. It stops by itself after 30 seconds with no words. To press and hold
instead, set `"listen_mode": "hold"` in `config.json`.

Status: Milestone 3 in progress. Exact commands run on your Mac at once. Anything else goes to
an agent on your own model, which can open apps, press keys, use menus, click, type and check
the screen (see [the checks](docs/manual-checks/milestone-3-agent.md)). It acts without asking
you to confirm. Password fields are off limits, and terminals are too unless you allow typing into them in Settings.

## Build and run

```bash
uv sync
./packaging/build_dev_app.sh
ditto dist/SaySo.app /Applications/SaySo.app   # first time only; later builds update it
```

Quit SaySo before building: the script stops if any SaySo is open, because replacing an app
while it runs breaks the parts it loads later. Once the copy in Applications is updated, the
build copy is removed so Spotlight opens only the one in Applications.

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

Apple's on-device recognition hears you by default, and your audio stays on this Mac.
"Whisper for the final words" under Settings, Listening is off until you switch it on. When
it is on, Apple still shows your words live and decides when you have finished; then that
command's audio goes to your assistant service's `whisper` model, which is better with file
names such as "utils.py". It adds about half a second, and the audio leaves this Mac. If
whisper fails or is slow, Apple's words are used.

## Typing, files and "it"

- **Typing is dictation.** Everything after "type" goes into the box as you said it, even when
  it sounds like a question ("type give me the answer for leetcode 145"). SaySo does not send
  it unless you say "and send it". To have it write something for you, say "compose" or
  "draft". If a word you typed was heard unclearly, SaySo types it but does not send; say
  "send it" once you have checked.
- **Several lines are pasted, not typed.** Code or text with line breaks goes in exactly, with
  its indentation, through the clipboard; your clipboard is put back afterwards and clipboard
  managers are told to skip it. Typing never presses Return. Terminals still get one typed line.
- **Type in Word and Pages.** Their page is not a text field to macOS, so typing there is allowed for apps on a
  short list (Settings → Apps → "Type on the page"). Controls, password fields and terminals stay refused.
- **Scroll, undo and one-key commands by phrase.** "Scroll all the way down", "a little up", "page down", "undo that three times", "reload" (browsers only), "go to youtube" and "look up cheap flights" run without asking the assistant. Nothing is sent unless you say so: a send button, menu item or Mail's send key after typing is held until you say "send it".
- **Shortcuts (routines).** Say "save this setup as work setup" to keep the apps now open, or add one under
  Settings → Shortcuts ("slack, notes and projects folder"). Say the name, or "run" and the name, to open
  everything in it. They only open things; "forget the work setup routine" removes one. Settings → Shortcuts
  also lists phrases you say often that cost a model call.
- **Code mode.** Off until you switch it on: say "code mode on", pick Code Mode in the menu bar, or
  switch on Code Mode in Settings → Safety. While it is on, everything you say goes to the assistant,
  briefed for programming in VS Code (and Cursor, Windsurf): its shortcuts, spoken code ("snake case
  user name" is `user_name`, "open paren" is `(`), writing code when asked, and making files and
  folders in the open project. Say "code mode off" to go back to SaySo's own phrases. "Block running
  code" still refuses F5, the command palette and quick open.
- **Lines in a code editor (Code Mode on or off).** "Scroll to line 43" goes there; "comment on
  line 32 saying what it does" adds the comment at the end of that line and leaves its code alone.
  If the Go to Line box does not open, nothing is typed into the file.
- **Typing into terminals (off by default).** Settings → Safety → "Allow typing into terminals" lets words
  you say be typed into a terminal ("type git status in the terminal"). Return is pressed only when you say
  "press enter". The assistant never types in a terminal.
- **Windows, music and desktops.** "Move this window to the left", "maximise", "center this window",
  "full screen", "minimise"; "next desktop"; "pause the music", "next song", "volume up", "mute".
  Do Not Disturb is not offered: macOS has no public way to switch it.
- **Copy history (on by default, this Mac only).** SaySo keeps your last 10 copies in memory, never
  passwords or copies apps mark as private. "Paste what I copied before that", "what's on my
  clipboard", "clear my clipboard history". The switch is in Settings → Safety and applies after
  reopening SaySo.
- **Calendar events.** "Make an event called dentist tomorrow at 3", "add lunch with Sam to my
  calendar friday 1 to 2pm", "schedule a meeting with the design team next tuesday at 10am for 2
  hours". SaySo writes the event straight into Calendar with its name and time, then opens
  Calendar; "undo that" straight after removes it. A day with no time is an all-day event, events
  are an hour long unless you say otherwise, and with no time at all SaySo asks for one instead of
  guessing. macOS asks once for "add events only" access: SaySo can add events but never read
  your calendar. Repeating events are left to Calendar.
- **Timers and reminders.** "Set a timer for 5 minutes", "remind me to call mom tomorrow at 5",
  "remind me in 20 minutes to stretch", "add buy milk to my reminders". Reminders go to the
  Reminders app (Settings → Shortcuts → **Add reminders to Reminders**, on by default; macOS asks
  once for access), and "undo that" straight after removes one. With **Send timers to Clock** on,
  a plain timer runs your "SaySo Timer" shortcut: Clock shows the countdown and rings, and the
  timer is stopped in Clock. Timers while that is off, and reminders with a time when the
  Reminders app is off or refused, stay in SaySo: the panel shows them with a chime and a
  notification, and quitting SaySo forgets them.

  **Making the "SaySo Timer" shortcut (once).** Other apps can start a Clock timer only through
  Shortcuts, and SaySo never runs programs, so it opens the shortcut's `shortcuts://` link with
  the number of seconds and nothing else. In the Shortcuts app click **+** and name the shortcut
  `SaySo Timer`. Add **Start Timer**, set its length to **Shortcut Input** in **seconds**, then
  add **Open App** with **Clock**. Then switch on Send timers to Clock.
- **A site in a named browser.** "Open github in safari" uses that browser, if it is switched on.
- **Rewrite the selection.** Select one paragraph and say "make this shorter", "fix the grammar",
  "make it more formal" or "translate this to french". The new text is shown first; say "keep it"
  to replace the selection (only if the same words are still selected) or "drop it".
- **Reply drafts.** "Draft a reply" in a mail or chat app reads the message, opens Reply and types a
  draft. It is never sent.
- **Snippets.** Settings → Shortcuts → Snippets: save text such as your address, then say "type my
  address" or "paste the signature snippet".
- **Files and folders by voice.** Inside folders saved in Settings → Folders (and the folders
  within them): "make a new folder called test in personal projects", "make a new file called
  notes dot md in test", "rename test to demo", "move notes dot md to archive", "duplicate
  report dot pdf", "move old draft to the trash", "what's in projects", "where is keys dot py",
  "copy the path of keys dot py". "It" means the item just used ("move it to the trash"). Right
  after a change, "undo that" takes it back, including bringing an item back from the Trash.
  Nothing is deleted for good, nothing that already exists is replaced, and saved folders
  themselves, hidden files, key files and apps are left alone. No model is used.
- **Take back typing.** "Delete what you typed" removes exactly the words SaySo typed last, after checking
  the selection is those words. "Undo everything" undoes each text change SaySo made in the last command.
- **Scroll a part of the window.** "Scroll the sidebar down", "scroll the main area up a little".
- **Read or summarise.** "Summarise this page" or "read this" sends the window's text to your model
  (not from password fields or terminals; off when screen reading is off).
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
(today, last 7 days, all time). Assistant results on the floating panel show their count in the
top corner. Choices appear as a numbered list; say the number.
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
