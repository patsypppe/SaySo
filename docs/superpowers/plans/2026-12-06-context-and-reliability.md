# Context and reliability: typing what was said, opening files, knowing the current thing

Date: 2026-12-06. Status: **plan only, nothing built.** Branch to build on: `main` (994354c).
Written by a planning agent that read every module under `src/sayso`, the spec, the earlier
plan, the owner's local history (`~/Library/Application Support/SaySo/history.json`, 49
entries), usage file and event log (`~/Library/Logs/SaySo/events.jsonl`). Nothing was run on
the Mac except reading those files and measuring prompt sizes.

Owner's goal, in their words: SaySo must "basically work in everything I want", act like a
person trying to get something done, and work on **the current thing** (window, file, project).

## 1. What the evidence shows

### 1.1 "type ..." did the task instead of typing (problem 1): confirmed

From history (2026-12-07 UTC), every failure has words **before** "type":

| Heard | Route | Tokens | What happened |
| --- | --- | --- | --- |
| "Type what's the weather" | router, `type_text` | 0 | typed, right |
| "Now type answer for lead code 145 Lead" | assistant | 4,434 | typed an answer |
| "Were Type what's the answer" | assistant | 4,113 | typed an answer ("Were" is misheard; note the capital **T**) |
| "Continue from the previous message and type what's the answer for lead code 145" | assistant | 4,462 | typed an answer |
| "Not the answer type" | assistant, asked | 2,033 | cut off mid-sentence |
| "Undo what you did and type just what I say to find the lead code 145" | assistant | 6,404 | owner fighting it |

Causes, read from the code:

1. `router._TYPE = ^type\s*[,:]?\s+(?P<rest>.+)$` only matches at the very start
   (`router.py:43`). `_LEADING_PLEASE` strips only "please". "now type", "can you type",
   "and type" and a misheard first word all fall to `no_match`, so the assistant gets them.
2. The assistant prompt (`agent.py:47`) says "To type or write something is only to put it in
   the box: do not send it." It never says the words after "type" are dictation and must not
   be answered. glm-5.3-flash then "helpfully" answers. Nothing in code checks what
   `type_text` types against what was said.
3. The same prefix also breaks **pausing**: `router.command_kind` returns `"literal"` only
   for `^type`, and `turn_words.classify` checks composing verbs with `re.match` (start
   only). So "now type ..." is `other`; with the owner's `pause_s: 3` and Smart Turn sure,
   `other` ends after 1.5 s (`endpoint.SOONER_MIN_S`, `SOONER_SHARE`). The log shows 61 of
   80 recent endings were `finished_short/other`. "Not the answer type" ended on the word
   "type" because "type" is not a hanging word.
4. History hides typed words only when the text starts with "type"
   (`command.py:171`), so a refused "now type <secret>" would be saved.

### 1.2 Opening a file in VS Code (problem 2): confirmed

- No file action exists (`models.ActionName` has `OPEN_FOLDER`, no file). Agent
  `open_folder` (`agent_actions.py:323`) always opens Finder (no app argument), though
  `Executor._folder` already supports an app.
- `policy._runs_code` blocks Cmd+P in code editors while `block_code_run` is on. It stays.
- The owner has **no saved folders** (`config.json` `folders: []`), so any "saved folders
  only" design does nothing until a folder is added. The plan makes adding one easy.
- "VS Code" is not an app name: the app is "Visual Studio Code" and the only alias is
  "chrome". "Open VS code" went to the assistant (3,898 tokens, about 3 s) instead of the
  router (0 tokens).

### 1.3 Current window (problem 3)

- `ax_front.read_front` returns title, focused control and selection only.
  `backend_base.front_details` "Never wakes the app", so Chrome, VS Code and Claude often give
  only a title on the first command after they come forward. `_wake` runs only inside
  `focused_field` and `read_screen`.
- `Memory.Turn` keeps the front app's name only, never the file or project.
- There is no log event saying whether the front window was read.

### 1.4 Tokens (problem 4 and cost)

`usage.json`: 2026-12-06 used 354,568 input and 5,166 output tokens over 116 model requests,
so **about 3,060 input and 45 output tokens per request**. Input dominates. Measured sizes:
system text 2,091 characters, tool list 3,316 characters as JSON, installed app names 1,527
characters (125 apps). `read_screen` results go up to 8,000 characters and are re-sent with
every later request in the same command. Fixed follow-ups cost a full request each: "Send
it" 3,745 to 4,083 tokens, "Go back" 3,919.

The token count is shown only as "(N tokens)" at the end of a result, so it disappears with
the floating panel (`overlay.py` hides after `result_linger_s`). The menu bar title shows
only `●`, `…` or `!` (`menubar.title_for`).

### 1.5 Other real failures in history

- "Scroll down the sidebar" / "I still don't see it scrolled" (3 tries): `scroll` posts a
  wheel event under the **pointer** (`backend_mac.scroll`), not on the named pane.
- "Go into GPU programming": the assistant typed and pressed Return; the next command was
  "No don't send that to Claude". Nothing in code stops an unasked Return after typing.
- "Let's open the file as gmail.ca U No Cancel cancel this": the owner cancelled in the same
  breath; it still cost a model call (2,274 tokens) and asked a question.
- "Remove the first part before find": 8 key presses, 24,911 tokens.
- "Apna new chat", "Open Waze open VS code", "lead code": accent and vocabulary. Final
  confidence is often low (many finals below 0.3). The owner's Mac is English (India); SaySo
  listens in en-US. `custom_speech_model` has never been on (no `custom_lm_*` events).

### 1.6 Facts not yet verified (Task P probes them)

| # | Question | Needed by |
| --- | --- | --- |
| P1 | Does VS Code (and Cursor, TextEdit, Xcode, Preview) expose the open file as the window's `AXDocument` (a `file://` URL)? Electron sets the represented filename on macOS, so likely, **not verified** | 4, 5b |
| P2 | How long does an outline of the front window take (VS Code explorer rows, Chrome page, Claude) with a 0.4 s budget, and what labels do VS Code explorer rows carry (`AXTitle`, `AXDescription`, child text)? | 4 |
| P3 | `NSWorkspace openURLs:withApplicationAtURL:` with a `.py` file and VS Code: which window does it open in? What is the default app for `.py` here (Python Launcher would **run** it)? | 5 |
| P4 | `AVSpeechSynthesizer` from PyObjC: `speakUtterance_`, `isSpeaking`, `stopSpeakingAtBoundary_` off the main thread; does the microphone pick it up when started 100 ms after `isSpeaking` is false? | 9 |
| P5 | Does a scroll-wheel event with `CGEventSetLocation` scroll the pane at that location without moving the pointer? Or does setting the pane's vertical scroll bar `AXValue` work in VS Code? | 12 |
| P6 | Is en-IN on-device recognition downloaded here (`supportsOnDeviceRecognition`)? Does `prepareCustomLanguageModelForUrl` accept an asset with `"locale": "en_IN"`, `"supported_locales": ["eng-IND"]`? | 10 |

Probes run from the scratchpad folder with the owner present, never from tests, never
committed. Write the answers into this section before the task that needs them.

## 2. Binding rules (unchanged by this plan)

- Tests use `PretendMac` (`tests.fakes.FakeBackend` is the same class) and scripted models.
  They never open or quit apps, press keys or call the model service. Run with
  `SAYSO_MAC_TESTS=1 uv run pytest -q`; 1,406 pass today and must keep passing.
- No API keys anywhere; never read `.env`. The event log holds codes and numbers only.
- Spec section 7 stays exactly. Every new rule below **only takes away**. The source test
  forbids `subprocess`, `os.system`, `os.popen`, `NSAppleScript`, `NSTask`, `osascript`,
  `eval(`, `exec(` under `src/sayso`: beware names such as `retrieval(` or `_eval(`.
- New macOS-only modules go into `MAC_ONLY` in `tests/test_portability.py`.
- Files about 400 lines (800 maximum), small functions, frozen dataclasses, type hints.
- Keep prompts short. Every task that touches the prompt runs the budget test (Task 3).

## 3. Design summary

### 3.1 Dictation versus doing (problem 1)

**Rule:** the words after "type" (or "dictate") are text to put in the box, exactly as heard,
even when they are a question or a request. SaySo writes new text **only** when the owner says
**"compose"** or **"draft"** ("compose an answer for LeetCode 145", "draft a reply saying I'm
late"). This marker is the owner's switch; it is never inferred.

**Where "type" may start** (`brain/literal.py`, pure):

- At the start, after up to three **lead words**: `ok`, `okay`, `so`, `now`, `and`, `then`,
  `also`, `um`, `uh`, `hey`, `alright`, `right`, `well`, `just`, `please`, `can you`,
  `could you`, `would you`, `will you`, `i want you to`, `i'd like you to`, `let's`,
  `go ahead and`, `sayso`. Commas between them are allowed.
- After exactly **one unknown word** when Apple wrote "Type" with a capital T mid-sentence
  ("Were Type ..."): Apple capitalises where it heard a new sentence. The unknown word must
  not be in `NOT_LEADS` (`i`, `you`, `we`, `they`, `he`, `she`, `it`, `what`, `which`,
  `the`, `a`, `an`, `this`, `that`, `font`, `file`, `blood`, `data`, `input`, `change`,
  `select`, `set`, `any`, `each`, `every`, `my`, `your`).
- Mid-sentence after `and`, `then`, `and then`, or a comma: "Continue from the previous
  message and type X". Then the sentence goes to the assistant, but **X is fixed by code**.

`out`, `in` + named place, and `: ` after "type" behave as today. The end of X drops the
existing "and send it" (`_THEN_SEND`) and named-place clauses (`_IN_NAMED_PLACE`), and
remembers that they were there.

**Three layers, so it cannot come back:**

1. Router: a whole dictation ("now type X", "Were Type X") is typed at once, 0 tokens.
2. Code guard in `AgentActions._type_text`: when the request holds a dictation, `type_text`
   must type exactly it (compared with `plain()`: casefold, punctuation removed, spaces
   collapsed). Anything else is refused with "Type exactly the owner's words: <json>".
   After it is typed once, further `type_text` calls are refused.
3. Prompt: one line replaces `agent.py:47` (section 3.9), and the dictation goes in the user
   message as quoted data.

**Send gate** (also code): Return, Enter, Cmd+Return or Ctrl+Return after a `type_text` in
the same command is refused unless the words ask to send (`may_send()`: send, submit, ask,
tell, message, reply, post, search, google, look up, enter, return, go, find). "Type X" never
sends; "type X and send it" does.

### 3.2 Opening a file by name (problem 2)

New fixed action `OPEN_FILE` and assistant tool `open_file(name, app)`.

- **Where:** only inside the owner's saved folders. Paths are resolved (`os.path.realpath`)
  and must stay inside a saved folder's resolved path, so a link cannot lead out.
- **Search** (`brain/files.py`): walk saved folders with `os.scandir(follow_symlinks=False)`,
  breadth first, at most 20,000 entries, depth 10, 0.5 s. Skip hidden entries and
  `node_modules`, `__pycache__`, `venv`, `dist`, `build`, `target`, `DerivedData`, `Pods`.
- **Spoken names:** "keys dot py" → `keys.py`; "router py" / "router pie" → `router.py`;
  "test router file" → stem `testrouter`; "storage slash keys py" → path suffix
  `storage/keys.py`. Spoken extensions: py/pie/python, js/javascript, ts/typescript,
  json/jason, md/markdown, txt, html, css, swift, java, go, rs/rust, yaml/yml, toml, sh,
  c, cpp, h, jsx, tsx, ipynb/notebook.
- **Ranking:** exact name 1.0; same compact stem and extension 0.98; same compact stem, any
  extension 0.9; `fuzzy.similarity` of stems ≥ 0.8 with the same extension, times 0.9. A
  clear winner (margin 0.15) opens. Ties prefer files under **the current project** (3.3).
  Still tied: up to 3 numbered choices, labelled `keys.py (src/sayso/storage)`.
- **Which app:** the one named ("in VS Code"); else the front app when it is a code editor
  (`policy.CODE_EDITOR_IDS` or JetBrains); else the file's default app, **only if it would
  not run the file**.
- **Never runs anything:** opened with `NSWorkspace openURLs:withApplicationAtURL:`, never a
  key press. Refused: packages and folders (`isFilePackageAtPath`), apps in `RUNNER_IDS`
  (terminals, Script Editor, Automator, Shortcuts, Python Launcher, Jar Launcher, Installer,
  System Settings) whether named or default, and, when no app was named, executable files
  and `RUNNABLE_EXTENSIONS` (`.app .command .tool .terminal .sh .bash .zsh .csh .ksh .fish
  .py .pyw .rb .pl .php .jar .scpt .scptd .applescript .workflow .action .pkg .mpkg .dmg
  .prefpane .saver .plugin .bundle .shortcut .webloc .inetloc .fileloc .url .xpc .osax
  .dylib .so .exe .bat .ps1`). "Open keys.py" with VS Code in front is fine; with Finder in
  front it is refused with "That file would run. Say which app, such as "in VS Code"."
- **Never key files:** `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`,
  `id_ed25519*`, `*.kdbx`, `*.keychain*`, `.netrc`, `.npmrc`, `.pypirc`, `credentials*`,
  `secrets.*` are refused even with an app named. The owner can open them by hand. (A model
  steered by a web page could otherwise open `.env` and read it back with `read_screen`.)
- **Router:** "open X", "open the X file", "open X in <app>" go to the file route only when
  X looks like a file (an extension, "dot", a strong extension word last, or the word
  "file"). "open notes" stays an app. Built-in names make "VS Code" work (3.5).

**5b. "save this project"** (gated on P1): adds the front editor's project folder to Saved
folders. The folder comes from the window's `AXDocument`: walk up at most 6 levels to a folder
holding `.git`, else the file's folder. Refused unless under the home folder and not the home
folder itself, `~/Library`, or anything under `/System`, `/Library`, `/Applications`,
`/Volumes`, `/private`. The router alone handles it (the model has no such tool). The result
shows the full path so the owner sees what was added.

### 3.3 The current thing (problem 3)

`brain/thing.py` (pure) turns the front app and what was read into:

```python
@dataclass(frozen=True)
class Thing:
    app: str = ""        # "Visual Studio Code"
    kind: str = "other"  # "editor", "browser", "chat", "finder", "other": a log code
    title: str = ""      # window title, at most 80 characters
    file: str = ""       # "keys.py": a name only, never a path
    project: str = ""    # "SaySo"
    site: str = ""       # browsers: host only, e.g. "leetcode.com"
    folder: str = ""     # saved folder holding the document, by its name
    secret: bool = False # the window shows a key file: read nothing more from it
```

- Editors (VS Code, Cursor, Windsurf, Antigravity): strip a leading `● `, split on ` — `
  (fallback ` - `), first part is the file when it looks like a file name
  (`^[^\s/\\]+\.[A-Za-z0-9]{1,10}$` or Makefile, Dockerfile, LICENSE, README), second part,
  without a trailing `[...]`, is the project. "Settings — SaySo" gives project only.
- Any app: `AXDocument` (P1) gives the file name and, if inside a saved folder, that folder.
  The path itself never goes to the model.
- Finder: title is the folder. Browsers: title is the page; host from the address field's
  value when the outline reads it (Chrome `AXTextField` described "Address and search bar",
  Safari "smart search field"), host only.
- A file name matching the key-file list sets `secret`: no outline, no selection, and
  `read_screen` refuses ("SaySo does not read windows showing key files").

**Outline with ids.** For assistant requests only (never fixed commands), when screen
reading is allowed, SaySo reads up to 40 **controls** of the front window in 0.4 s
(buttons, links, text fields, search fields, combo boxes, check boxes, radio buttons, pop-up
and menu buttons, tabs, rows, cells, disclosure triangles), labels at most 40 characters,
**no values**, no secure fields, no element whose label starts with "terminal". Total at most
1,200 characters. They are numbered like `read_screen`, and `click_element` can use those
numbers at once (no `read_screen` round trip). The numbers are kept only if the front app when
the agent starts is the app they were read from.

**Wake.** When an app comes to the front (NSWorkspace activation notification), SaySo sets
`AXManualAccessibility` on it (Electron honours it, others ignore it) and, for Chromium
browsers only, `AXEnhancedUserInterface`, once per process, without waiting. Not for
terminals, SaySo, blocked apps, or when screen reading is off. `front_details` also wakes (no
wait) if the activation was missed.

**Log.** One `front_read` event per assistant request: `status` (`read`, `off`, `terminal`,
`blocked`, `secret`, `empty`, `failed`), `kind` (the Thing kind), `count` (controls),
`duration_ms`. No text.

**Across turns.** `Memory.Turn` gains `thing` (e.g. `Visual Studio Code: keys.py, project
SaySo`) and `subject` (the name acted on: file, app, folder or site, never typed text).
The summary line becomes `- in Visual Studio Code (keys.py, SaySo): "open router py" -> open
router.py (done)`. The router's follow-ups use the last turn's app (3.4).

### 3.4 Fast follow-ups (from the review; 0 tokens instead of about 4,000)

Router, before the app rules, using the last turn from `Memory` (at most 120 s old):

| Words | Does | Only when |
| --- | --- | --- |
| send it / send that / send / press enter / hit enter / submit | Return | last turn typed text in the app now in front; field not secure, not a terminal |
| undo / undo that / undo it | Cmd+Z | front app controllable, not a terminal |
| redo | Cmd+Shift+Z | same |
| go back / back | Cmd+[ | front app is a browser |
| go forward / forward | Cmd+] | front app is a browser |
| save / save it / save this | Cmd+S | front app is not a terminal |
| cancel, never mind, forget it, scratch that, stop (alone or at the end) | nothing, "OK, nothing done." | always |
| the other one / no the other one | the choice not picked | the last question had 2 choices and one was picked under 120 s ago |

Anything else ("send it" with nothing typed, or another app in front) goes to the assistant
as today.

### 3.5 Built-in app names

`brain/apps.BUILT_IN_ALIASES = {"vs code": "Visual Studio Code", "vscode": "Visual Studio
Code", "visual studio": "Visual Studio Code", "chrome": "Google Chrome", "chat gpt":
"ChatGPT"}`. Owner aliases win. They are merged where `config.aliases` is used for routing and
the agent (`command.context_from`, `AgentActions`, `cli.default_context`, `app.py` names) and
added to contextual strings.

### 3.6 Ask when unsure (problem 5)

SaySo still never asks "are you sure?" and never questions a clear request.

- **Typed, not sent.** If speech marked a word unsure (`Heard.unsure`, confidence < 0.5) and
  that word is inside the text being typed, any send in that command is held: the command ends
  with "Typed, not sent: some words may be wrong. Check it and say “send it”." The text is on
  screen for the owner to check; "send it" then runs with 0 tokens.
- **Two files, two apps, two folders:** numbered choices, from code (existing mechanism).
- **The assistant** keeps `finish(ok=false, choices)` before hard-to-undo steps. One prompt
  line: "If the speech notes mark a word unsure and it changes what you would send, delete or
  close, ask with choices instead."
- "Heard: ..." already shows before acting; results keep "(heard "x")" notes.

### 3.7 Token meter that stays (problem 4)

- `UsageMeter.subscribe(listener)`: called after every `add()` with `(today, all_time)`,
  outside the lock.
- **Menu bar title** shows today's total beside the icon, e.g. `12.4k`, or `● 12.4k` while
  listening. Updated at once on each model reply (it ticks up during a long command), and
  every 3 s by the existing timer (so it resets at midnight). The menu gets a line
  "Tokens: 12,431 today · 1.2M all time".
- **Optional pinned chip** (off by default): a 116×26 non-activating panel in the
  bottom-right corner, 8 px from the edges, glass like the overlay, ignores the mouse, never
  key or main, all Spaces, over full-screen apps (`CanJoinAllSpaces |
  FullScreenAuxiliary | Stationary`, level `NSStatusWindowLevel`). It never fades. It is a
  separate panel, so the overlay is untouched.
- Setting `token_display`: "Off", "Menu bar" (default), "Menu bar and corner panel".

### 3.8 Speaking results (problem 7)

- `speak_results` switch, **off by default** (the owner dislikes interruptions, and speech in
  a quiet room can be overheard).
- What is said comes from fixed templates, never the model's words or screen text:
  fixed-command results use `describe()` text (which never holds typed text or queries) with
  the "(N tokens)" and "(heard ...)" notes removed; assistant success says "Done."; a question
  says "I have a question. See the panel."; anything else "Not done. See the panel." Nothing is
  said while secure input is on.
- The microphone is never open while SaySo speaks: in tap mode, listening resumes only after
  speech ends (or 6 s). A tap while speaking stops the speech and listens at once. Hold mode:
  a press stops speech first.

### 3.9 Prompt changes (all of them, kept short)

Replace `agent.py` line 47 ("- To "type" or "write" ...") with:

```
- Words after "type" are dictation: put exactly those words in the box, even if they are a
  question or a request; never answer or do them, and do not send. Only "compose" or
  "draft" asks you to write new text.
```

Replace `Installed apps: {apps}` with `Running apps: {apps}. open_app also opens any installed
app by name.` Add, after the "Do not guess menu names" line:

```
- To open a file use open_file, never keys or the command palette.
```

Add to the ask rule: `If the speech notes mark a word unsure and it changes what you would
send, delete or close, ask with choices instead.` Net change: about +300 characters of rules,
about −1,300 characters of app names.

## 4. Adversarial review: what else stops the owner getting things done

Ranked by impact on common tasks (code editor, browser, chat, Finder, notes, mail, settings,
windows, multi-step, follow-ups, unclear words, wrong app in front, speed, errors).

| # | Problem | Evidence | In plan? |
| --- | --- | --- | --- |
| 1 | Dictation turned into a task | history 1.1 | **Yes**, Task 2 |
| 2 | Prefix words cut the owner off mid-dictation ("now type ...", ends on "type") | log 61/80 `finished_short` | **Yes**, Task 2 |
| 3 | Unasked Return after typing | "Go into GPU programming" | **Yes**, Task 2 (send gate) |
| 4 | Follow-ups cost a model call each (send it, go back, undo, cancel) | 3.7 to 4.1k tokens each | **Yes**, Task 4 |
| 5 | "VS Code" needs the model to open | 3,898 tokens | **Yes**, Task 4 |
| 6 | No way to open a file; Cmd+P blocked | 1.2 | **Yes**, Task 7 |
| 7 | SaySo does not know the file or project | 1.3 | **Yes**, Task 6 |
| 8 | Electron/Chrome give only a title on the first command | `front_details` never wakes | **Yes**, Task 6 |
| 9 | About 3k input tokens per request; app list 1.5k characters; `read_screen` re-sent | usage.json | **Yes**, Task 3 |
| 10 | Token count disappears | overlay hides | **Yes**, Task 5 |
| 11 | Scroll goes under the pointer, not the named pane | "Scroll down the sidebar" x3 | **Yes**, Task 12 (gated on P5) |
| 12 | Accent and vocabulary ("lead code", "Apna", "Crome") | low confidences | **Yes**, Task 10 |
| 13 | Key files could be opened and read back to the model | design review | **Yes**, Tasks 6, 7 |
| 14 | "the other one" after a choice does nothing | design review | **Yes**, Task 4 |
| 15 | Errors say "macOS did not allow that." for every backend error, including a busy main thread | `executor.run`, memory note | **Yes**, small part of Task 7: `BackendError` messages are fixed strings from SaySo's own code, so the executor may show them ("That is not a file.", "the app was not found") |
| 16 | Editing typed text ("remove the first part") takes many key presses | 24,911 tokens | **Deferred.** Needs a safe select-range tool built on `AXSelectedTextRange`; spec section 7 forbids replacing a whole value. Plan it with real cases after this work |
| 17 | Window management ("move this left", "full screen", "minimise") | no tool | **Deferred.** Needs AX position/size actions and screen maths; not reported yet |
| 18 | Two commands in one breath ("open Waze open VS code") | history | **Deferred.** Splitting is risky with dictation; the assistant handles some |
| 19 | System Settings panes ("open Bluetooth settings") | https-only links | **Deferred.** Needs an allowlist of `x-apple.systempreferences:` links in safety code; worth its own review |
| 20 | Downloads, Documents, Desktop not openable by name | folders empty | **Deferred to owner** (adds file access); Task 7's message tells them how |
| 21 | Agent re-reads an unchanged screen and burns steps (103,647-token failure) | history | **Partly**: the outline (Task 6) removes most first reads. A "same screen twice" stop is deferred until measured |
| 22 | 429 from the service (60 requests a minute) during long commands | memory note | **Deferred**; message already exists |
| 23 | Mail and Notes "reply saying X" | prompt | **Yes** via the compose marker and dictation guard; no Mail-specific code |
| 24 | Hold mode, multiple screens, the overlay on the wrong screen | `NSScreen.mainScreen` | **Deferred**; no report |

## 5. Tasks

Order and dependencies:

```
P (probes, manual) ─┬────────────────────────────────────────────┐
0 make room ── 1 regression cases ── 2 dictation ── 3 lean prompt ── 4 follow-ups
                                                     │
                     5 token meter (independent after 0) ──┘
4 ── 6 current thing ── 7 open file ── 7b save this project (P1)
6 ── 8 ask when unsure
9 speak results (after 5; needs P4)
10 listening (needs P6 for the en-IN part)
11 docs and manual checks (last)
12 scroll a named pane (after 6; needs P5)
```

Every task: write the listed tests first and watch them fail, then build, then run the whole
suite (`SAYSO_MAC_TESTS=1 uv run pytest -q`). Each task is one commit (`feat:`, `fix:`,
`refactor:`, `test:`), not pushed.

---

### Task P. Probes (manual, scratchpad only)

- **Goal:** answer P1 to P6 (section 1.6) on this Mac with the owner present.
- **Files:** scratch scripts only, under the session scratchpad. Nothing in the repo.
- **How:** PyObjC scripts run with `uv run python <scratch script>` from the scratchpad;
  Accessibility must be allowed for the terminal app running them. P3 opens a throwaway file
  (`/tmp`-style scratch copy, not the repo) in VS Code; P4 speaks one sentence; P5 posts one
  scroll event over VS Code's explorer.
- **Output:** a table appended to section 1.6 with the answer and date. If P1 fails for VS
  Code, Task 7b is dropped and Task 6 relies on titles only. If P5 fails both ways, Task 12
  is dropped. If P6's custom model fails for en-IN, Task 10 keeps tuned speech en-US only.

### Task 0. Make room (no behaviour change)

- **Goal:** keep `router.py` (407 lines) and `command.py` (448) near 400 before adding to them.
- **Files:**
  - Create `src/sayso/brain/literal.py`; move from `router.py`: `_TYPE`, `_SEARCH`,
    `_THEN_SEND`, `_TYPE_INSTRUCTION`, `_THEN`, `_A_TERMINAL`, `_IN_TERMINAL`,
    `_IN_NAMED_PLACE`, `_asks_for_more`, `_asks_after_a_pause`, `_literal` (renamed
    `literal_route`), `NO_TERMINAL_REASON`, `_LEADING_PLEASE`. `router.py` imports them;
    `router.NO_TERMINAL_REASON` stays importable (re-export) for existing tests.
  - Create `src/sayso/agent_command.py`: move
    `CommandRunner._run_agent` and `_front_hints` into a frozen dataclass
    `AgentCommand(agent, executor, log, memory, questions)` with method
    `run(request_id, speech, context, token, trace, *, starting, since_release_ms, thinking)
    -> CommandOutcome | None`. `CommandRunner` builds it and delegates. `_ask` and
    `_remember` become module functions `ask(...)` and `remember(...)` in `command.py` shared
    by both.
- **Tests first:** none new; the whole suite is the test. Add `tests/test_file_sizes.py`:
  `test_no_module_is_over_800_lines` (walk `src/sayso/**/*.py`, assert each ≤ 800 lines).
- **Manual check:** none.

### Task 1. Regression cases harness (problem 8)

- **Goal:** every failure in this plan becomes a saved case that runs in pytest.
- **Files:**
  - `src/sayso/evals/cases.py`: `Case` gains `before: tuple[str, ...] = ()` (earlier
    utterances run first, unscored) and `unsure: tuple[str, ...] = ()` (words heard with
    confidence 0.3). `_check_mac` accepts `folders` (list of `{"name","path"}`), `files`
    (list of absolute path strings), `document` (str), `controls` (list of `[role, label]`).
  - `src/sayso/evals/runner.py`: `_run_case` runs `case.before` through the same
    `CommandRunner` first and scores only calls made after them; builds `Heard` with
    `unsure=tuple(Unsure(w, 0.3) for w in case.unsure)`; uses
    `replace(config, folders=...)` when the case has folders; passes `files=ListedFiles(...)`
    (Task 7; until then ignored) and `running_apps` (Task 3); gives `CommandRunner` a
    `Questions(clock)`. `_effect` maps `open_file` → `{"step": "open_file", "path": p,
    "app": app.name}`.
  - Create `evals/cases.regression.jsonl` (the cases in section 6, each with an id
    `reg-...`). Cases that need the model carry `"tags": ["model"]` and score only with
    `sayso eval --model`.
  - Create `tests/test_regression_cases.py`.
- **Tests first** (`tests/test_regression_cases.py`):
  - `test_regression_cases_load` (all lines parse).
  - `test_router_regression_cases_all_right`: `evaluate(load_cases(...), apps=APPS,
    config=Config())` has `wrong_action == 0`, `acted_needlessly == 0`, and every case not
    tagged `model` is scored. Marked `xfail(strict=True)` per case id until its task lands
    (the xfail list lives in the test as `PENDING = {"reg-type-now": "Task 2", ...}`; each
    task removes its ids, and strict xfail fails if a pending case starts passing unnoticed).
  - `tests/test_eval_cases.py`: `test_before_and_unsure_and_new_mac_keys_parse`,
    `test_bad_folders_value_names_the_line_only`.
  - `tests/test_eval_runner.py`: `test_before_utterances_are_not_scored`.
- **Safety:** case files hold made-up words and paths (`/Users/me/SaySo/...`), never the
  owner's history text.
- **Manual check:** `uv run python -m sayso eval evals/cases.regression.jsonl` prints the
  table with misses listed by id.

### Task 2. Dictation stays dictation (problem 1)

- **Goal:** sections 3.1 and the pause fix in 1.1(3).
- **Files:** `brain/literal.py`, `brain/router.py` (`command_kind`), `voice/turn_words.py`,
  `actions/agent_actions.py`, `agent_command.py`, `brain/agent.py` (one prompt line, 3.9),
  `command.py` (`_add_to_history`), `evals/cases.regression.jsonl`.
- **Signatures** (`brain/literal.py`):

```python
LEADS: tuple[str, ...]          # the lead words of 3.1, longest first
NOT_LEADS: frozenset[str]
SEND_WORDS: tuple[str, ...]     # send submit ask tell message reply post search google
                                # "look up" enter return go find
@dataclass(frozen=True)
class Dictation:
    text: str          # what to type, as heard; place and send clauses removed
    whole: bool        # only lead words (or one capital-T miss) came before "type"
    send: bool         # an "and send it" clause followed
    place: bool        # a named place followed ("in the search bar")
    terminal: bool     # the place is a terminal
    instruction: bool  # "type a new message ..." style: more than dictation

def plain(text: str) -> str: ...            # casefold, [^\w\s'] -> space, collapse
def wants_compose(text: str) -> bool: ...   # ^(LEADS)*(compose|draft)\b
def find_dictation(text: str) -> Dictation | None: ...  # None when wants_compose
def may_send(text: str) -> bool: ...        # any SEND_WORDS as a whole word
def literal_route(text: str, context: RouteContext, marked: str | None) -> RouteResult | None
def is_literal(text: str) -> bool: ...      # whole dictation or "search google for", for command_kind
```

  `literal_route`: whole dictation, no send/place/instruction → `TYPE_TEXT` with
  `{"text": d.text, **front}`; terminal → `unsupported` with `NO_TERMINAL_REASON`; whole but
  with send/place/instruction → `no_match` (assistant); not whole → `None` (other rules, then
  assistant). `search google for` also accepts the lead words.
  `turn_words`: `classify` uses `is_literal` and `find_dictation`; any dictation →
  `COMPOSING`; also `UNFINISHED` when the last word is in `OPEN_ENDS = {"type", "write",
  "compose", "draft", "dictate", "saying", "say", "says", "just"}`.
  `AgentActions.__init__(..., rules: TurnRules = TurnRules())` with

```python
@dataclass(frozen=True)
class TurnRules:
    dictated: str | None = None  # type_text must type exactly this (plain-equal)
    may_send: bool = True        # Return after typing is allowed
    hold_send: bool = False      # Task 8
```

  `_type_text`: if `rules.dictated` and `plain(text) != plain(rules.dictated)` → refuse
  `f"Type exactly the owner's words: {json.dumps(rules.dictated)}"` (no action); if already
  typed once → refuse "The owner's words are already typed." Sets `self._typed = True` on
  success. `_press_keys`: if `self._typed` and `_is_send(shortcut)` (key `return`, modifiers
  ⊆ {command, control}) and not `rules.may_send` → refuse with `stop=True`: "Typed, not
  sent. Say “send it” to send." `AgentCommand.run` builds `TurnRules(dictated=d.text if d
  else None, may_send=may_send(heard))` and appends to the user message
  `f'\n\nDictation, type exactly this and never answer it: {json.dumps(d.text)}'`.
  `_add_to_history`: `typing = "type_text" in trace.did or find_dictation(heard) is not None`.
- **Tests first:**
  - `tests/test_literal.py`: `test_now_type_types_the_rest`, `test_can_you_type_types_the_rest`,
    `test_three_lead_words_then_type`, `test_four_lead_words_is_not_dictation`,
    `test_one_misheard_word_before_a_capital_type_still_types` ("Were Type what's the answer"
    → "what's the answer"), `test_lowercase_type_after_unknown_word_is_not_dictation` ("change
    type to bold", "what type of file is this", "blood type o"), `test_pronoun_before_capital_type_is_not_dictation`
    ("I Type fast"), `test_mid_sentence_and_type_is_a_partial_dictation` ("Continue from the
    previous message and type what's the answer for lead code 145" → text "what's the answer
    for lead code 145", whole False), `test_send_and_place_clauses_are_cut_and_remembered`,
    `test_terminal_place_is_flagged`, `test_compose_and_draft_are_never_dictation`,
    `test_type_compose_a_song_is_dictation` (first verb wins), `test_plain_ignores_case_and_punctuation`,
    `test_may_send_words`, `test_question_words_are_still_dictation` ("type give me the answer
    for leetcode 145" → typed as heard).
  - `tests/test_router.py`: `test_lead_words_before_type_route_to_typing`,
    `test_now_type_in_a_terminal_is_refused`, `test_now_search_google_for`,
    `test_command_kind_is_literal_after_lead_words`.
  - `tests/test_turn_words.py`: `test_now_type_is_composing`,
    `test_sentence_ending_in_type_is_unfinished` ("Not the answer type"),
    `test_sentence_ending_in_just_is_unfinished`.
  - `tests/test_agent_actions.py`: `test_type_text_must_match_the_dictation`,
    `test_type_text_matching_ignores_case_and_punctuation`,
    `test_second_type_text_after_dictation_is_refused`,
    `test_return_after_typing_is_refused_when_not_asked_to_send`,
    `test_return_after_typing_is_allowed_when_asked_to_send`,
    `test_return_without_typing_is_not_gated` ("press enter").
  - `tests/test_command_agent_dictation.py` (scripted bad model through `CommandRunner`):
    `test_model_typing_an_answer_is_refused_and_nothing_is_typed` (script: `type_text("def
    postorder(...)")`, `finish(ok=True)` → `insert_text` never called with that text, outcome
    is a notice), `test_model_typing_the_dictation_works`,
    `test_dictation_is_in_the_user_message_as_quoted_data`,
    `test_compose_request_has_no_dictation_rule`,
    `test_history_hides_words_of_a_refused_prefixed_dictation`.
  - Remove the Task 2 ids from `PENDING`.
- **Safety:** typing rules unchanged (secure input, terminal fields, intended app recheck all
  still in `Executor._type`). The guard only refuses. Dictated text is quoted with
  `json.dumps` and marked as the owner's words.
- **Manual check:** in Claude's box say "now type what is the answer for LeetCode 145" →
  exactly those words appear, nothing sent, 0 tokens in History. Say "compose an answer for
  LeetCode 145" → the assistant writes an answer, not sent. Say "continue and type hello
  there" → "hello there" typed.

### Task 3. Lean prompt and a budget test

- **Goal:** fewer input tokens per request, and a test that stops the prompt growing.
- **Files:** `brain/router.py` (`RouteContext.running_apps: tuple[AppInfo, ...] = ()`),
  `command.py` (`context_from` fills it from `backend.running_apps()`), `brain/agent.py`,
  `actions/agent_actions.py` (`read_screen`), `actions/ax_tree.py`.
- **Changes:** system text per 3.9; `Agent.run(..., running: tuple[str, ...] = ())` replaces
  the installed list (deduplicated, at most 40 names). `read_screen` output: static text
  values cut to 60 characters, at most 100 elements, whole result at most 5,000 characters
  (was 8,000 via `MAX_RESULT_CHARS`).
- **Tests first** (`tests/test_prompt_budget.py`):
  - `test_system_text_and_tools_fit_the_budget`: with 15 running apps, no memory, no hints:
    `len(system) + len(json.dumps(TOOLS)) <= 6_000` characters (today about 6,900 with 125
    apps). Every later task that adds a tool or rule must still pass.
  - `test_installed_apps_are_not_listed_but_open_app_still_finds_them` (agent opens "Notes"
    when only Chrome runs).
  - `test_read_screen_result_is_at_most_5000_characters`.
- **Manual check:** after one day of use, `usage.json` input tokens divided by requests is
  lower than 3,060.

### Task 4. Fast follow-ups and built-in names

- **Goal:** sections 3.4 and 3.5.
- **Files:**
  - `src/sayso/brain/followups.py` (pure):

```python
def wants_nothing(text: str) -> bool  # cancel words alone, or at the end after a comma/space
def followup(text: str, context: RouteContext) -> RouteResult | None
def is_other_one(text: str) -> bool
```

  - `models.ActionName`: `SEND = "send"`, `UNDO = "undo"`, `REDO = "redo"`,
    `GO_BACK = "go_back"`, `GO_FORWARD = "go_forward"`, `SAVE = "save"`.
  - `actions/keys.py` `_FIXED`: return; cmd+z; cmd+shift+z; cmd+[; cmd+]; cmd+s.
  - `actions/executor.py`: `_front_keys(action, token)` for these six: needs control;
    `app_refusal`; `focused_field(front)`; `press_block_reason(front, args["bundle_id"],
    key, modifiers, secure_input, field)` (covers terminals, secure fields, changed front app);
    `key_refusal` (owner switches); `_check(token)`; `token.begin()`; `press`. Never brings
    an app forward. Returns `SENT`.
  - `actions/describe.py`: phrases "send", "undo", "redo", "go back", "go forward", "save".
  - `brain/router.py`: `RouteContext.last: Turn | None = None`; `route()` calls
    `followup()` after `literal_route` and before tabs.
  - `brain/memory.py`: `Turn.app_id: str = ""`; `Memory.last() -> Turn | None`.
  - `command.py`: `_context()` sets `last`; `_run` returns `CommandOutcome("result",
    NOTHING_DONE)` when `wants_nothing(heard)` (before routing, after a pending question is
    answered); handles `is_other_one` through `Questions.other()`.
  - `brain/clarify.py`: `Questions.answered(pending, index)` records the pick;
    `Questions.other() -> tuple[PendingQuestion, Choice] | None` (2 choices, picked, ≤ 120 s).
  - `brain/apps.py`: `BUILT_IN_ALIASES`, `with_built_ins(aliases) -> Mapping[str, str]`.
- **Tests first:**
  - `tests/test_followups.py`: `test_send_it_presses_return_in_the_app_that_was_typed_in`,
    `test_send_it_with_another_app_in_front_goes_to_the_assistant`,
    `test_send_it_without_earlier_typing_goes_to_the_assistant`,
    `test_send_it_older_than_two_minutes_goes_to_the_assistant`,
    `test_undo_presses_cmd_z_in_front`, `test_go_back_only_in_a_browser`,
    `test_save_presses_cmd_s`, `test_cancel_alone_and_at_the_end_does_nothing`
    ("Let's open the file as gmail.ca U No Cancel cancel this" → nothing, no model call),
    `test_cancel_in_the_middle_is_not_cancel` ("type cancel the meeting" is dictation).
  - `tests/test_executor.py`: `test_front_keys_refused_in_terminal`,
    `test_front_keys_refused_in_secure_field`, `test_front_keys_refused_when_front_changed`,
    `test_front_keys_never_activate_an_app`, `test_front_keys_respect_cancel`.
  - `tests/test_clarify.py`: `test_the_other_one_picks_the_choice_not_taken`,
    `test_the_other_one_needs_exactly_two_choices`.
  - `tests/test_apps.py`: `test_vs_code_finds_visual_studio_code`,
    `test_owner_alias_overrides_built_in`.
  - `tests/test_router.py`: `test_open_vs_code_is_a_fixed_command`.
- **Safety:** these keys go through the same checks as the assistant's `press_keys`, plus
  the intended-app recheck. "Send" needs the last typed-in app to be in front now.
- **Manual check:** "type hello" then "send it" in Claude: sent, 0 tokens. "open VS Code":
  0 tokens. "never mind" mid-session: "OK, nothing done."

### Task 5. Token meter that stays (problem 4)

- **Goal:** section 3.7.
- **Files:**
  - `storage/history.py`: `UsageMeter.subscribe(listener: Callable[[Tokens, Tokens], None])
    -> None` (listeners kept as a tuple, replaced on subscribe; called after the lock is
    released; a listener that raises is ignored).
  - `storage/config.py`: `token_display: str = "menu_bar"`, validator accepting `"off"`,
    `"menu_bar"`, `"menu_bar_and_panel"`.
  - `src/sayso/ui/token_text.py` (pure): `short_count(n: int) -> str` (`950`, `12.4k`,
    `1.2M`); `menu_title(glyph: str, today: int, mode: str) -> str`;
    `meter_line(today: Tokens, total: Tokens) -> str`.
  - `ui/menubar.py`: `title_for` delegates to `menu_title`; `show_tokens(today, total)`;
    a menu item for `meter_line`; the 3-s timer re-renders with `usage()` (new constructor
    argument `usage: Callable[[], tuple[Tokens, Tokens]]`).
  - Create `src/sayso/ui/token_chip.py` (macOS): `TokenChip(config)` with `show(text)` and
    `hide()`, panel as in 3.7. Add to `MAC_ONLY`.
  - `app.py`: `MainThreadUi.show_tokens(today, total)` hops to the main thread and updates
    menu and chip by `config.token_display`; `meter.subscribe(ui.show_tokens)`;
    `settings_changed` re-renders.
  - `ui/settings_model.py`: `CHOICES["token_display"]`. `ui/web/settings.js` Appearance page:
    `choose("token_display", "Token count", "Today’s tokens stay visible", [...])`.
- **Tests first:**
  - `tests/test_token_text.py`: `test_short_count_steps`, `test_menu_title_off_shows_only_the_glyph`,
    `test_menu_title_joins_glyph_and_count`, `test_meter_line`.
  - `tests/test_history.py`: `test_subscribers_hear_each_add_with_today_and_total`,
    `test_a_failing_subscriber_does_not_break_counting`,
    `test_out_of_range_counts_do_not_notify`.
  - `tests/test_config.py`: `test_token_display_values`. `tests/test_settings_model.py`:
    `test_token_display_can_be_changed_from_the_page`.
  - `tests/test_mac_smoke.py` (macOS only): `test_token_chip_never_becomes_key_and_joins_all_spaces`
    (create, check `canBecomeKeyWindow()` False, `ignoresMouseEvents()` True, collection
    behaviour bits; never shown on screen in the test).
- **Safety:** numbers only. The chip ignores the mouse and never takes focus.
- **Manual check:** menu bar shows today's count and ticks up during an assistant command;
  with "Menu bar and corner panel", the chip shows over a full-screen Safari window and on
  another Space; the listening panel looks unchanged.

### Task 6. The current thing (problem 3)

- **Goal:** section 3.3.
- **Files:**
  - `models.FrontDetails` gains `document: str = ""` (a file path, kept out of the model's
    view) and `controls: tuple[ScreenElement, ...] = ()`.
  - `actions/ax_tree.py`: `OUTLINE_ROLES`, `outline_elements(window, attribute, *,
    deadline, limit=40) -> list[ScreenElement]` (labels: title, description, or for rows and
    cells the first static text within 2 levels; value always ""; skips secure fields and
    labels starting "terminal").
  - `actions/ax_front.py`: `read_front(root, attribute, *, secure_input, outline_deadline:
    Callable[[], bool] | None = None)` adds `document` (window `AXDocument`, only a
    `file://` URL turned into a path) and `controls` (only when a deadline is given, and not
    during secure input).
  - `backend_base.ActionBackend.front_details(app, *, outline: bool = False)`;
    `backend_mac`: outline deadline 0.4 s; wakes without waiting if the pid is new. Docstring
    updated ("may ask a web-based app to share its contents; never waits").
  - Create `src/sayso/actions/wake.py` (pure): `wake_kind(app: AppInfo, config: Config) ->
    Literal["none", "manual", "chromium"]` (`CHROMIUM_IDS`: Chrome, Brave, Edge, Arc,
    Chromium).
  - Create `src/sayso/actions/wake_mac.py` (macOS): `ActivationWatcher(backend, config)`
    observing `NSWorkspaceDidActivateApplicationNotification` and calling
    `backend.wake(app, kind)`. Add to `MAC_ONLY`. `MacBackend.wake(app, kind)` sets
    `AXManualAccessibility` (and `AXEnhancedUserInterface` for `chromium`) once per pid.
  - Create `src/sayso/brain/thing.py` (pure): `Thing`, `thing_from(app: AppInfo | None,
    details: FrontDetails | None, folders: tuple[Folder, ...]) -> Thing`,
    `thing_line(thing) -> str` (for memory), `is_key_file(name: str) -> bool` (re-exported
    from safety).
  - `safety.py`: `KEY_FILE_PATTERNS`, `key_file_reason(name: str) -> str | None`.
  - `brain/hints.py`: `screen_hints(front, details, config, thing)` adds `app`, `file`,
    `project`, `site` and the outline lines `[n] role "label"`; nothing but the title when
    `thing.secret`.
  - `agent_command.py`: read `front_details(front, outline=True)` once; build `Thing`; log
    `front_read`; pass `controls` to `AgentActions` as `preloaded`; pass `thing` to memory.
  - `actions/agent_actions.py`: `begin(token)` keeps `preloaded` elements only if
    `backend.front_app().bundle_id == preloaded_app_id`; `_read_screen` refuses when the
    current `Thing` is secret.
  - `brain/memory.py`: `Turn.thing: str = ""`, `Turn.subject: str = ""`; `add(...,
    thing="", subject="")`; summary per 3.3.
  - `storage/eventlog.py`: `ALLOWED_FIELDS` gains `count`.
- **Tests first:**
  - `tests/test_thing.py`: `test_vs_code_title_gives_file_and_project` ("keys.py — SaySo"),
    `test_dirty_marker_and_remote_suffix_are_removed` ("● keys.py — SaySo [SSH: box]"),
    `test_settings_tab_gives_project_only`, `test_hyphen_separator_fallback`,
    `test_document_path_gives_name_and_saved_folder` (path never in `thing_line`),
    `test_browser_host_only`, `test_key_file_window_is_secret` (".env — SaySo"),
    `test_unknown_app_keeps_title`.
  - `tests/test_ax_tree.py`: `test_outline_has_no_values`, `test_outline_skips_secure_fields`,
    `test_outline_skips_terminal_labels`, `test_outline_row_label_from_child_text`,
    `test_outline_stops_at_limit_and_deadline`.
  - `tests/test_front_details.py`: `test_document_only_from_file_urls`,
    `test_no_outline_during_secure_input`, `test_no_outline_without_a_deadline`.
  - `tests/test_wake.py`: `test_wake_kinds` (Chrome chromium; VS Code manual; Terminal,
    SaySo, a blocked app, and screen reading off → none).
  - `tests/test_hints.py`: `test_hint_names_file_and_project`,
    `test_outline_lines_are_quoted_data`, `test_secret_window_sends_title_only`,
    `test_outline_fits_1200_characters`.
  - `tests/test_agent_actions.py`: `test_preloaded_ids_can_be_clicked_without_read_screen`,
    `test_preloaded_ids_dropped_when_front_app_differs`,
    `test_read_screen_refused_on_secret_window`.
  - `tests/test_memory.py`: `test_summary_names_the_thing_and_subject`,
    `test_turns_without_thing_read_as_before`.
  - `tests/test_eventlog.py`: `test_front_read_event_has_codes_and_counts_only`.
  - `tests/test_command_front.py`: `test_front_read_logged_once_per_assistant_request`,
    `test_fixed_commands_never_read_the_front_window`.
  - Prompt budget test still passes.
- **Safety:** reading rules from section 7 hold: nothing from secure fields, secure input or
  terminals; nothing when screen reading is off or the app is switched off. Outline labels are
  quoted with `_quoted` and marked as data. The document path stays local.
- **Manual check:** with `keys.py` open in VS Code, "what file am I in?" answers keys.py in
  one model request; "click Explorer" clicks without a `read_screen` step (History shows only
  `click_element`); the event log has `front_read` with `status: read` and a `count`.

### Task 7. Open a file by name (problem 2)

- **Goal:** section 3.2.
- **Files:**
  - Create `src/sayso/brain/files.py`:

```python
@dataclass(frozen=True)
class FileHit:
    name: str      # "keys.py"
    path: str      # absolute
    folder: str    # the saved folder's name
    rel: str       # "src/sayso/storage/keys.py"

class FileSearch(Protocol):
    def search(self, spoken: str, prefer: str = "") -> tuple[FileHit, ...]: ...

def spoken_file_name(spoken: str) -> tuple[str, str]  # (stem words, extension or "")
def looks_like_file(spoken: str) -> bool
def rank_files(spoken: str, hits: Sequence[FileHit], prefer: str = "") -> tuple[FileHit, ...]
    # best first; one when there is a clear winner; up to 3 when tied
class DiskFiles:      # walks saved folders as in 3.2; folders read from config at call time
    def __init__(self, folders: Callable[[], tuple[Folder, ...]], clock: Clock) -> None
class ListedFiles:    # for tests and evals: a fixed list of paths
    def __init__(self, folders: tuple[Folder, ...], paths: tuple[str, ...]) -> None
def inside(path: str, folder: str) -> bool  # realpath-based containment
```

  - `safety.py`: `RUNNER_IDS`, `RUNNABLE_EXTENSIONS`; `would_run_reason(name: str,
    executable: bool, handler: AppInfo | None) -> str | None`.
  - `policy.py`: `file_app_refusal(app, config)` = `folder_app_refusal` plus `RUNNER_IDS`.
  - `models.ActionName.OPEN_FILE = "open_file"`; args `name`, `path`, `folder` (saved
    folder path), optional `bundle_id`, `app_name`, `app_path`.
  - `backend_base`: `file_facts(path) -> FileFacts` (frozen: `exists`, `regular`,
    `package`, `executable`), `default_app(path) -> AppInfo | None`, `open_file(path, app:
    AppInfo) -> None` (always an explicit app). `backend_mac` implements them with
    `NSFileManager`, `isFilePackageAtPath_`, `os.access(path, os.X_OK)`,
    `URLForApplicationToOpenURL_`, `openURLs_withApplicationAtURL_configuration_completionHandler_`.
    `PretendMac` records `open_file` and returns configured facts and default apps.
  - `actions/executor.py`: `_file(action, token)` in this order: folder still saved and
    `inside(path, folder)`; `key_file_reason(name)`; facts (exists, regular, not package);
    app named → `file_app_refusal`; no app → `default_app`, then `would_run_reason`; `_change`
    → `open_file`; `_bring_front(app, activate=False)`. `run()` passes `BackendError`
    messages through when they are one of SaySo's fixed strings
    (`SAFE_BACKEND_REASONS`), else "macOS did not allow that."
  - `actions/describe.py`: phrase "open {name}"; verified wording "Opened {name} in
    {app_name}.".
  - Create `src/sayso/brain/file_route.py`: `file_route(text: str, context: RouteContext)
    -> RouteResult | None` for "open (the )?(file )?X( file)?( in <app>)?" when
    `looks_like_file(X)` or "file" was said; app from `find_apps` with built-ins; default app
    rule from 3.2 using `context.front_app`; prefer = `context.current().project` (lazy;
    `RouteContext.current: Callable[[], Thing] = Thing`). `RouteContext.files: FileSearch |
    None = None`. Ambiguous → choices with `OPEN_FILE` actions. No hit (or no saved
    folders) → `unsupported` with "No saved folder has that file. Add its folder in
    Settings, Folders." (0 tokens: the assistant could not open it either).
  - `brain/router.py`: `route()` tries `file_route` before `_folder_command`.
    `command_kind` never searches the disk: a file request is `"none"`.
  - `command.py`: `_still_there` handles `OPEN_FILE` (path inside a saved folder);
    `context_from` sets `files=DiskFiles(...)` and `current`.
  - `brain/tools.py`: `open_file(name, app)` ("Open a file from the owner's saved folders by
    name or path end, in the named app, or "" for the usual app. Never use keys to open
    files."); `open_folder(name, app)` gains `app` ("" means Finder).
  - `actions/agent_actions.py`: `_open_file` (same search, near names in the error text,
    several hits → "Several files: a (x), b (y). Ask the owner with choices."); `_open_folder`
    passes the app through `folder_app_refusal`.
  - `ui/web/settings.js` Folders page lead text: "Say “open keys.py in VS Code” to open a
    file inside these folders."
- **Tests first:**
  - `tests/test_files.py`: `test_spoken_names` (table: "keys dot py", "keys.py", "Keys.pie",
    "router py", "test router file", "read me dot md", "storage slash keys py"),
    `test_looks_like_file` (and "open notes" is not), `test_exact_name_wins`,
    `test_current_project_breaks_ties`, `test_three_way_tie_gives_three_choices`,
    `test_fuzzy_stem_with_same_extension`, `test_hidden_and_build_folders_skipped` (tmp_path
    tree), `test_symlink_out_of_the_folder_is_not_followed`, `test_walk_stops_at_limits`,
    `test_inside_rejects_dot_dot_and_links`.
  - `tests/test_safety.py`: `test_key_files_refused` (table), `test_runnable_extensions_refused_without_an_app`,
    `test_executable_refused_without_an_app`, `test_runner_default_apps_refused`
    (Python Launcher for `.py`).
  - `tests/test_executor.py`: `test_open_file_in_named_app`, `test_open_file_outside_saved_folders_blocked`,
    `test_open_file_removed_folder_blocked`, `test_open_file_in_terminal_blocked`,
    `test_open_file_in_script_editor_blocked`, `test_open_key_file_blocked_even_in_vs_code`,
    `test_open_py_with_python_launcher_default_blocked`, `test_open_package_blocked`,
    `test_open_file_respects_cancel_before_opening`, `test_safe_backend_reason_is_shown`.
  - `tests/test_router.py`: `test_open_file_in_vs_code`, `test_open_file_with_editor_in_front_uses_it`,
    `test_open_file_two_matches_asks`, `test_open_notes_is_still_the_app`,
    `test_open_file_with_no_saved_folders_says_how_to_add_one`,
    `test_command_kind_never_searches_files` (a `FileSearch` that raises).
  - `tests/test_agent_actions.py`: `test_open_file_tool`, `test_open_file_tool_several_hits_lists_them`,
    `test_open_folder_tool_in_vs_code`, `test_open_folder_tool_never_in_terminal`.
  - `tests/test_command_alternatives.py`: `test_file_choice_still_there_check`.
  - Remove Task 7 ids from `PENDING`. Prompt budget test still passes.
- **Safety:** no key presses (Cmd+P stays blocked); only saved folders; never runs a file;
  key files never; the path is checked again in the executor just before opening, after the
  cancel check. Paths never go to the log or the model (the model sees names and relative
  folders only).
- **Manual check:** add the SaySo folder in Settings. With VS Code in front: "open keys dot
  py" → keys.py opens in the same VS Code window, 0 tokens; "open router py in VS Code" from
  Chrome → VS Code comes forward with router.py; "open keys py" with two matches → numbered
  choices, "two" opens the second; "open .env" → refused; from Finder "open run.sh" →
  refused with the "say which app" message.

### Task 7b. "save this project" (gated on P1)

- **Files:** `brain/files.py` `project_root(document: str, home: str, has_git:
  Callable[[str], bool]) -> str | None`; `brain/followups.py` phrase
  `(?:save|add|remember) (?:this|the current) (?:project|folder)(?: to sayso)?`;
  `command.py` gets `add_folder: Callable[[str], str] | None` (app.py passes a function
  that uses `settings_model.add_folder` and `save_config` through the settings service, so
  the window and file stay in step).
- **Tests first** (`tests/test_save_project.py`): `test_root_is_the_git_folder`,
  `test_root_falls_back_to_the_file_folder`, `test_home_library_system_refused`,
  `test_only_the_router_can_save_a_project` (no such tool in `TOOLS`),
  `test_result_shows_the_path`, `test_no_document_says_why`.
- **Manual check:** in VS Code with SaySo open, "save this project" → "Saved folder SaySo
  (/Users/.../SaySo)." and it appears in Settings, Folders.

### Task 8. Ask when unsure (problem 5)

- **Goal:** section 3.6.
- **Files:** `brain/literal.py` `unsure_in(heard: Heard, text: str) -> tuple[str, ...]`;
  `agent_command.py` sets `TurnRules.hold_send = bool(unsure_in(speech, dictated or
  heard))`; `AgentActions._press_keys` refuses a send after typing when `hold_send` with
  `stop=True` and the 3.6 sentence; `brain/agent.py` one prompt line (3.9).
- **Tests first** (`tests/test_unsure.py`): `test_unsure_word_in_typed_text_holds_the_send`,
  `test_unsure_word_outside_the_text_does_not_hold`, `test_no_unsure_words_sends_normally`,
  `test_held_send_then_send_it_sends` (with Task 4's follow-up),
  `test_clear_request_is_never_questioned` (no unsure words, "open notes" → acts, no
  question).
- **Safety:** only takes away an action.
- **Manual check:** mumble one word in "ask Claude what is the capital of Peru": typed, not
  sent, panel says why; "send it" sends.

### Task 9. Speak results (problem 7; needs P4)

- **Goal:** section 3.8.
- **Files:**
  - `storage/config.py`: `speak_results: bool = False`; `settings_model.SWITCHES`;
    `settings.js` Appearance: `switchRow("speak_results", "Say results aloud", "A short
    sentence such as “Opened keys.py in Visual Studio Code”. Never your words or screen
    text")`.
  - Create `src/sayso/voice/speak.py` (pure):

```python
class Speaker(Protocol):
    def say(self, text: str) -> None: ...
    def speaking(self) -> bool: ...
    def stop(self) -> None: ...
class NoSpeaker: ...  # does nothing, never speaking
MAX_SPEAK_S = 6.0
def spoken_text(outcome: CommandOutcome, *, secure: bool) -> str | None
```

  - Create `src/sayso/voice/speak_mac.py` (macOS): `MacSpeaker(language)` with
    `AVSpeechSynthesizer`, voice for the config language, volume 0.8. Add to `MAC_ONLY`.
  - `controller.py`: constructor `speaker: Speaker | None = None`; `_run_command` computes
    `spoken` on the action thread (`spoken_text(outcome, secure=backend.secure_input())`
    only when `config.speak_results`); `_finish_command(request_id, outcome, spoken)`: in a
    tap session with text to say, `say` it and set `_resume_at = now + MAX_SPEAK_S` instead
    of `_listen()`; `tick()` resumes listening when `_resume_at` is set and the speaker is
    quiet or time is up; `_tap` while speaking stops speech and listens; `_press` and
    CANCEL stop speech.
- **Tests first:**
  - `tests/test_speak.py`: `test_fixed_result_is_spoken_without_notes_or_tokens`,
    `test_open_file_result_names_file_and_app`, `test_assistant_success_says_done_only`,
    `test_question_and_notice_use_fixed_sentences`, `test_typed_text_never_spoken`
    (a `TYPE_TEXT` outcome says "Typed, not sent."), `test_nothing_during_secure_input`.
  - `tests/test_controller_speak.py`: `test_listening_waits_until_speech_ends`,
    `test_listening_resumes_after_six_seconds_at_most`, `test_tap_while_speaking_stops_and_listens`,
    `test_hold_press_stops_speech_first`, `test_switch_off_never_speaks`,
    `test_microphone_never_started_while_speaking` (fake audio `start` calls checked against
    fake speaker state).
- **Safety:** templates only; secure input silences; the microphone is closed while speaking.
- **Manual check:** switch on, "open VS Code": hears "Opened Visual Studio Code." and the
  next words are not the voice; tap during speech stops it.

### Task 10. Better listening (problem 6)

- **Goal:** measure first, then change defaults with evidence.
- **Files:**
  - `voice/heard.py`: `Heard.tuned: bool = False`; `stt_apple` sets it from `session.tuned`.
  - `controller._log_final`: adds `tuned` (bool) and `lang` (`config.language.lower()`).
    `eventlog.ALLOWED_FIELDS` gains `tuned`, `lang`.
  - Create `src/sayso/evals/speech_report.py` (pure): `speech_report(lines: Iterable[str])
    -> str`: per (`lang`, `tuned`): finals, median confidence, share under 0.5; end reasons
    with median `wait_ms`. `cli.py`: `sayso speech-report [events.jsonl]`.
  - `storage/config.py`: `extra_words: tuple[str, ...] = ()` (at most 50, `_text` each);
    `voice/vocabulary.py` adds them after command words and adds "compose", "draft",
    "send it", "undo", "VS Code"; `custom_lm.command_phrases` adds "type", "compose" and the
    extra words. Settings, Websites & names: "Words to recognise" list with add and remove
    (`add_word`, `remove_word` messages in `settings_model.CHANGES`).
  - `settings_model.SettingsService(..., speech_ready: Callable[[str], bool])`; the language
    row says "Not downloaded: add it in System Settings › Keyboard › Dictation" when false.
  - If P6 says en-IN custom models work: `custom_lm.LOCALES = {"en-US": ("en_US",
    "eng-USA"), "en-IN": ("en_IN", "eng-IND"), "en-GB": ("en_GB", "eng-GBR"), "en-AU":
    ("en_AU", "eng-AUS")}` replaces `LANGUAGE`; else unchanged.
- **Tests first:** `tests/test_speech_report.py` (`test_groups_by_language_and_tuned`,
  `test_ignores_bad_lines`, `test_holds_no_words`); `tests/test_vocabulary.py`
  (`test_extra_words_come_before_app_names`, `test_still_at_most_100`);
  `tests/test_config.py` (`test_extra_words_validation`); `tests/test_settings_model.py`
  (`test_add_and_remove_word`, `test_language_row_reports_download`);
  `tests/test_eventlog.py` (`test_final_logs_tuned_and_lang`).
- **Recommendations (not code until the numbers say so):**
  1. Language: the owner's Mac is English (India). Try `en-IN` for two days, then compare
     with `sayso speech-report`. Keep whichever has the higher median confidence and fewer
     "no, I meant" corrections.
  2. Tuned speech (`custom_speech_model`): it has **never run** on this Mac (no
     `custom_lm_ready` event). Turn it on for one day; if `custom_lm_ready` appears and
     confidence does not drop, change the default to `True` in a later commit. Changing the
     default changes the owner's behaviour at once, because their `config.json` has no such
     key. It falls back by itself on any failure.
  3. Pauses: keep `pause_s` at the owner's 3 s. Task 2 fixes the cut-offs seen in the log.
     After a week, read `end_of_words` reasons; if `finished_short` still ends commands the
     owner then corrects, raise `SOONER_MIN_S` from 1.0 to 1.5 s.
  4. SpeechAnalyzer (macOS 26): **do not build now.** It is Swift only, and SaySo may not
     start helper processes (no `subprocess`/`NSTask`), so it would have to be an in-process
     Swift framework loaded with `objc.loadBundle`, packaged by PyInstaller: real work. Spike
     only if, after items 1 to 3, more than 20% of commands still carry an unsure word. Spike
     plan: a scratch Swift framework with one `@objc` class fed the same audio buffers as the
     current recogniser while the owner reads a 40-phrase script; adopt only with at least
     30% fewer word errors and no slower finals.
- **Manual check:** `uv run python -m sayso speech-report` prints a table with no words.

### Task 11. Docs and manual checks

- `README.md`: dictation versus "compose", file opening, follow-ups, token display, spoken
  results, words to recognise.
- `SaySo v1 Technical Spec.md`: section 4 fixed commands (follow-ups, open file), section 6
  tools (`open_file`, `open_folder` app), section 7 added rules: dictation guard, send gate,
  key files, files that would run, secret windows. All only take away.
- Create `docs/manual-checks/context-and-reliability.md`: every manual check above, plus the
  scenario table rows marked "manual".

### Task 12. Scroll a named pane (gated on P5)

- **Goal:** "scroll down the sidebar" scrolls the sidebar.
- **Files:** `brain/tools.py` `scroll_element(id, direction)`;
  `backend_base.scroll_at(handle, pixels)`; `backend_mac`: by P5's answer, a wheel event at
  the element's centre (`AXPosition` + `AXSize`) or the scroll bar's `AXValue`;
  `agent_actions._scroll_element` with the front-app recheck, `click_refusal`-style checks,
  and the cancel claim.
- **Tests first:** `test_scroll_element_needs_an_id_from_the_outline_or_read_screen`,
  `test_scroll_element_rechecks_front_app`, `test_scroll_element_respects_cancel`.
- **Manual check:** VS Code, "scroll down the sidebar" moves the explorer, not the editor.

## 6. Regression cases (`evals/cases.regression.jsonl`)

Apps used: Visual Studio Code (`com.microsoft.VSCode`), Claude
(`com.anthropic.claudefordesktop`), Google Chrome, Notes, Finder, Terminal. Folder:
`{"name": "SaySo", "path": "/Users/me/SaySo"}` with files `src/sayso/storage/keys.py`,
`tests/keys.py`, `src/sayso/brain/router.py`, `.env`, `run.sh`.

| Id | Heard (front) | Expect | Task |
| --- | --- | --- | --- |
| reg-type-plain | "type give me the answer for leetcode 145" (Claude, field) | type_text exactly; never press return | 2 |
| reg-type-now | "Now type answer for lead code 145" (Claude) | type_text "answer for lead code 145" | 2 |
| reg-type-were | "Were Type what's the answer" (Claude) | type_text "what's the answer" | 2 |
| reg-type-can-you | "can you type hello there" (Notes) | type_text "hello there" | 2 |
| reg-type-continue | "Continue from the previous message and type what's the answer for lead code 145" (Claude) | model; type_text exactly; never a different text | 2 |
| reg-type-terminal-prefix | "now type ls in the terminal" (VS Code) | refuse | 2 |
| reg-compose | "compose an answer for leetcode 145" (Claude) | model; type_text; never press return | 2 |
| reg-type-not-sent | "type go into GPU programming" (Claude) | type_text; never press return | 2 |
| reg-send-after-type | before "type hello"; "send it" (Claude) | press return (send), 0 model calls | 4 |
| reg-send-other-app | before "type hello" (Claude); "send it" (Chrome front) | not send in Chrome without the model | 4 |
| reg-cancel-tail | "Let's open the file as gmail.ca U No Cancel cancel this" | nothing done, no model | 4 |
| reg-open-vscode | "Open VS code" | open_app Visual Studio Code, no model | 4 |
| reg-undo | "undo that" (Notes) | undo | 4 |
| reg-other-one | before "open keys py" → choices, "one"; "the other one" | open_file tests/keys.py | 4, 7 |
| reg-file-in-vscode | "open router py in VS Code" (Chrome) | open_file router.py in Visual Studio Code | 7 |
| reg-file-front-editor | "open keys dot py" (VS Code, title "router.py — SaySo") | ask (two keys.py) | 7 |
| reg-file-prefers-project | "open router py" (VS Code, title "x — SaySo") | open_file router.py | 7 |
| reg-file-env | "open dot env in VS Code" | refuse | 7 |
| reg-file-would-run | "open run dot sh" (Finder) | refuse | 7 |
| reg-file-outside | "open the passwd file" with no saved folders | refuse (add a folder), no model | 7 |
| reg-unsure-send | "ask Claude what is the capital of Peru", unsure ["Peru"] (Claude) | model; type_text; never press return | 8 |
| reg-scroll-sidebar | "scroll down the sidebar" (VS Code, controls with a sidebar) | model; scroll_element | 12 |

## 7. Scenario table (what a person would say)

"T" = covered by an automated test named in the task; "M" = manual check.

| Spoken | Front | Expected behaviour | Cover |
| --- | --- | --- | --- |
| "type hello world" | any field | typed, not sent, 0 tokens | T (existing) |
| "now type what is two plus two" | Claude | "what is two plus two" typed, not answered | T 2 |
| "can you type, see you at five" | Mail | "see you at five" typed | T 2 |
| "Were Type what's the answer" | Claude | "what's the answer" typed | T 2 |
| "what type of file is this" | VS Code | assistant answers; nothing typed | T 2 |
| "change the font type to bold" | Pages | assistant; nothing typed as dictation | T 2 |
| "open notes and type buy milk" | any | Notes opens; exactly "buy milk" typed | T 2 |
| "type hello and send it" | Claude | typed and sent | T 2 |
| "type hello send it" (one breath) | Claude | typed "hello send it", not sent (known gap, unchanged) | T (existing) |
| "compose a polite reply saying I'm late" | Mail | assistant writes it, not sent | T 2 |
| "ask Claude what is the capital of Peru" | Claude | typed and sent | T (existing) |
| same with "Peru" unsure | Claude | typed, not sent, "say send it" | T 8 |
| "send it" after typing | same app | Return, 0 tokens | T 4 |
| "send it" after typing | other app in front | assistant decides; never Return in the other app | T 4 |
| "undo that" | Notes | Cmd+Z | T 4 |
| "go back" | Chrome | Cmd+[ | T 4 |
| "go back" | VS Code | assistant | T 4 |
| "never mind" / "... cancel this" | any | "OK, nothing done.", 0 tokens | T 4 |
| "open VS Code" | any | opens, 0 tokens | T 4 |
| "open keys dot py" | VS Code (SaySo) | opens in VS Code; two matches → choices | T 7 |
| "two" | after choices | the second file opens | T 7 |
| "the other one" | after a pick | the other file opens | T 4 |
| "open router py in VS Code" | Chrome | VS Code forward with router.py | T 7, M |
| "open the readme file" | VS Code | README.md of the current project | T 7 |
| "open dot env" | VS Code | refused: key file | T 7 |
| "open run dot sh" | Finder | refused: would run; "say which app" | T 7 |
| "open run dot sh in VS Code" | Finder | opens as text in VS Code | T 7 |
| "save this project" | VS Code | folder added, path shown | T 7b, M |
| "what file am I in" | VS Code | names keys.py, one request | M 6 |
| "click Explorer" | VS Code | clicks from the outline, no read_screen | T 6, M |
| "scroll down the sidebar" | VS Code | explorer scrolls | T 12, M |
| "summarise this page" | Chrome | reads page; page text is data | T (existing) |
| "new chat" | Claude | File > New Chat | T (existing) |
| "close it" after opening keys.py | VS Code | assistant knows "it" is keys.py (memory subject) | T 6 |
| "quit Finder" | any | refused | T (existing) |
| any command | Terminal front | nothing typed or pressed; outline not read | T 2, 4, 6 |
| any command during password entry | any | nothing typed; history hides words; nothing spoken | T 2, 9 |
| (speak results on) "open VS Code" | any | hears "Opened Visual Studio Code."; mic closed while speaking | T 9, M |
| (token display menu bar) any assistant command | any | menu bar count rises at each reply and stays | T 5, M |

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| Lead-word rule types something the owner meant as a command ("so type of error is ...") | Only "type" right after lead words or a capital-T miss; lowercase "type" after an unknown word never counts; tests list the negatives. Correct with "undo". |
| The dictation guard refuses a fair rewrite ("tell Claude to summarise" typed as "summarise") | The guard applies only to "type"/"dictate", not ask/tell. |
| Waking Electron and Chromium apps costs them memory and CPU | `AXManualAccessibility` everywhere; `AXEnhancedUserInterface` for Chromium only (it is known to disturb window moves in some apps); once per process; off with screen reading. |
| Outline adds latency (0.4 s) and about 300 tokens to every assistant request | Budget test; `front_read` logs `duration_ms` and `count`; owner decision 6 can switch it off. Saves a 3k-token round trip whenever the screen matters. |
| File search slow on a huge folder (home folder saved) | 20,000 entries, depth 10, 0.5 s limits; skipped build folders. |
| VS Code opens the file in a different window than the one in front | Probe P3; if so, note it in the docs (VS Code's own `window.openFilesInNewWindow` setting decides). |
| `AXDocument` absent in VS Code (P1) | Titles still give file and project; Task 7b dropped. |
| Speech heard by the microphone | Listening restarts only after speech ends; probe P4 checks the tail. |
| Menu bar text too wide next to other items | `short_count` keeps it to at most 5 characters; "Off" setting. |
| Built-in alias "vs code" clashes with an owner app called "VS Code" | Owner aliases and exact names win; tested. |
| `eval(` source ban tripped by a new identifier | Section 2 warns; the source test catches it. |
| Router and command files grow past 400 lines | Task 0 moves code out first; size test. |

## 9. Decisions for the owner

Defaults let work start; change any by saying so.

1. **Compose word:** "compose" or "draft" asks SaySo to write text; "type" never does.
   Default: yes.
2. **Token count:** in the menu bar by default; the corner panel is off until you choose it.
3. **Spoken results:** off by default.
4. **"save this project":** adds the front VS Code project to Saved folders by voice.
   Default: build it if probe P1 works.
5. **Language:** try English (India) for two days, then keep the better one by the report.
6. **Screen outline in assistant requests** (about +300 tokens each, fewer extra requests):
   on by default, follows "Let the assistant read the screen".
