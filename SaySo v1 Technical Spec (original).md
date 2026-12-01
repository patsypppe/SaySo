# SaySo v1 Technical Spec

Dec 1, 2026 · @pranav tp

## 0. Instructions for Claude Code

Build SaySo one milestone at a time (section 11), and stop after each one for the owner to test. MUST means required. SHOULD means required unless you explain why not and the owner agrees.

1. Read the whole spec first. Reply with your plan for Milestone 0, plus any conflicts or unclear points, before writing code.
2. MUST check library and service APIs against current official docs or installed source. Do not rely on memory. Pin versions in `uv.lock`.
3. MUST NOT add features outside the current milestone. If the spec is wrong or something is impossible, say so and ask.
4. MUST NOT weaken a safety rule to make a test or demo pass.
5. Automated tests MUST use fake backends. They never open or quit apps, press keys, or call paid APIs.
6. MUST NOT put API keys in code, tests, fixtures, logs, commits or the app bundle.
7. If you reuse open-source code, check its license, keep the notice and record the source in `THIRD_PARTY_NOTICES.md`. Review dependencies before running anything from a reference repo.
8. End each milestone with a report: what changed, commands you ran, their results, what you did not test, and the manual Mac checks for the owner. Never call a Mac feature working unless it was run on a Mac.

## 1. Product and scope

SaySo is a macOS menu bar app: hold a hotkey, speak, release, and it does a limited set of tasks. SaySo sets things up; the user presses Send.

**Users and platform:** the owner and a few friends, each with their own API keys. Python, Apple silicon first, shared as a DMG that is not notarized. Testers do not install Python.

**Principles**

- Dry run is on at first launch.
- Until Milestone 7, nothing executes before the hotkey is released.
- If the command or target is unclear, do nothing and say why.
- Code enforces safety. A model prompt is never a safety control.
- Complete, clear commands use local rules. Other wording can go to the AI planner once it exists.

**Commands**

| Action | Example | Behavior | Milestone | Planner may use |
| --- | --- | --- | --- | --- |
| `open_app` | open Notes | Launch or bring forward | 3 | Yes |
| `switch_app` | switch to Safari | Activate a running app | 3 | Yes |
| `scroll` | scroll down | Scroll one step | 3 | Yes |
| `search_google` | search Google for cheap flights | Open a results page | 3 | Yes |
| `open_site` | open YouTube | Open a saved site | 3 | Yes |
| `new_tab` | new tab | Browser tab | 4 | Yes |
| `close_tab` | close tab | Close current browser tab | 4 | No |
| `reopen_tab` | reopen tab | Restore a closed tab | 4 | No |
| `quit_app` | close Notes | Normal quit, never forced | 4 | No |
| `new_chat` | new chat | New chat in the Claude app only | 5 | Yes |
| `insert_text` | type help me plan my week | Insert text, never send | 5 | Yes |

**Out of scope:** sending or submitting anything, pressing Return, general clicking or key presses, screenshots and computer-use agents, spoken replies, wake words, force quit, closing windows, start at login, automatic updates, Intel builds and the Mac App Store.

## 2. Stack and project layout

Use Python 3.12 managed by `uv`. If a required library does not support it, report that before changing versions.

| Need | Choice |
| --- | --- |
| Menu bar | `rumps` |
| macOS APIs | PyObjC: Cocoa, Quartz, ApplicationServices, AVFoundation |
| Audio | `sounddevice` |
| Speech to text | Deepgram live API over `websockets`, behind a provider interface |
| Keys | `keyring` with the macOS Keychain backend |
| Planner (Milestone 6) | `anthropic` Python SDK |
| Tests | `pytest` |
| Packaging | PyInstaller, `hdiutil` |

Do not use `pynput` for the hotkey. Use a Quartz event tap.

```text
sayso/
  pyproject.toml  uv.lock  README.md  THIRD_PARTY_NOTICES.md
  src/sayso/
    __main__.py        # app, plus `text` and `replay` CLI modes
    controller.py      # state machine, request IDs, cancellation
    models.py          # dataclasses and enums
    voice/             # hotkey.py, audio.py, stt_base.py, stt_deepgram.py
    brain/             # router.py, apps.py, planner.py
    safety.py          # validation and policy; no macOS imports
    actions/           # executor.py, backend_base.py, backend_dry.py, backend_mac.py
    ui/                # menubar.py, setup.py, permissions.py, overlay.py
    storage/           # keys.py, config.py, eventlog.py
  tests/
  evals/phrases.jsonl
  packaging/           # SaySo.spec, build_dmg.sh, INSTALL.md
```

`models.py`, `brain/router.py`, `safety.py` and `controller.py` MUST import and run on Linux. Put all PyObjC calls behind interfaces.

## 3. Architecture, state and threading

Every request, from rules or the planner, goes through the same safety check and executor.

```text
hotkey -> mic -> speech to text -> router -+-> Action list ----------+
                                           +-> planner -> Action list -+-> safety -> executor -> result + log
```

**States:** `IDLE -> LISTENING -> FINALIZING -> ROUTING -> [PLANNING] -> EXECUTING -> IDLE`. Safety runs before each action inside `EXECUTING`. Any state can end in an error that is shown to the user, then returns to `IDLE`.

**Cancellation**

- Each key press creates a new `request_id` and cancel token, and cancels the previous one.
- Drop transcripts, planner replies and callbacks that carry an old ID.
- Check the token immediately before every OS action, including after any wait.
- Cancelling stops pending work. It does not undo completed actions; show what already ran.
- A press shorter than 250 ms cancels and executes nothing. Make this configurable.
- Stop recording after 30 seconds and discard the request.

**Threads**

- The main thread runs AppKit through `rumps`. Add the event tap source to this run loop.
- Hotkey and audio callbacks only put events on thread-safe queues. They do no network, disk or UI work.
- Network work runs on a background thread with one `asyncio` loop.
- One executor thread runs actions one at a time.
- UI updates go to the main thread, for example with `AppHelper.callAfter`. Check Apple's thread rules for each AppKit and Accessibility call.
- No waits or sleeps on the main thread.

## 4. Hotkey, audio and speech to text

**Hotkey**

- Default: hold right Option. Use a listen-only Quartz event tap for modifier changes and key presses. Verify the right Option key code and flags on a real Mac.
- Do not swallow keys. If another key is pressed during the hold, cancel the recording, because the user is probably typing a special character.
- Re-enable the tap if macOS disables it. Handle a missed release after tap disable, sleep or screen lock by cancelling.
- The hotkey MUST be configurable. Claude Desktop's quick entry [defaults to double-tapping Option](https://support.claude.com/en/articles/12626668-use-quick-entry-with-claude-desktop-on-mac), so test for a conflict.
- Secure password entry may block detection. Show this as a known limit.

**Audio**

- Open the microphone on press and close it after release. Never listen while idle.
- Send 16 kHz, mono, 16-bit PCM in chunks of about 20 to 50 ms. If the device needs another rate, resample or declare the actual rate.
- Buffer audio in memory while the connection opens, so the first word is kept.
- Keep a short tail after release (configurable, start at 150 ms).
- Show "Listening" only once audio is arriving. Do not save audio by default.

**Provider interface:** `start(request_id)`, `send(chunk)`, `finish() -> final transcript`, `abort()`, plus an `on_interim` callback. Include a fake provider that replays saved, timestamped events.

**Deepgram**

- Connect to `wss://api.deepgram.com/v1/listen` with header `Authorization: Token <key>` ([API reference](https://developers.deepgram.com/reference/speech-to-text/listen-streaming)).
- Start with `model=nova-3`, `encoding=linear16`, `sample_rate`, `channels=1`, `interim_results=true`. Confirm the values in current docs.
- A held recording can produce several `is_final` segments. Join them in order, without repeating interim text. Never treat `speech_final` as the end of the command.
- After the last audio chunk, send `{"type":"Finalize"}`. A reply with `from_finalize: true` signals completion, but it is [not guaranteed](https://developers.deepgram.com/docs/finalize).
- Fallback: if that reply does not arrive within 1.5 s (configurable), send `CloseStream` and collect remaining results until the socket closes, with a 2 s limit. Verify this sequence against the docs and a live test.
- If completion cannot be confirmed, or the text is empty, execute nothing. Never execute interim text.
- Nova-3 supports repeated `keyterm` parameters. Test them for app names. Check Deepgram's data and model-improvement settings, including `mip_opt_out` and its pricing effect, before friends test.

## 5. Data contracts and rules router

```python
@dataclass(frozen=True)
class Action:
    name: ActionName              # enum matching the command table
    args: Mapping[str, str]
    source: Literal["rules", "planner"]

@dataclass(frozen=True)
class RouteResult:
    status: Literal["matched", "no_match", "ambiguous",
                    "needs_repeat", "unsupported"]
    actions: tuple[Action, ...] = ()
    reason: str = ""

@dataclass(frozen=True)
class ActionResult:
    status: Literal["verified", "sent_unconfirmed", "dry_run",
                    "blocked", "failed", "cancelled"]
    reason: str = ""
```

`route(text, context) -> RouteResult` is a pure function. `context` holds the app index and saved sites.

**Matching rules**

- Match the **whole** utterance, never a substring.
- For matching, ignore case, extra spaces, end punctuation and a leading or trailing "please".
- Keep the original text for search queries and typed text.
- Words after "search Google for" or "type" are literal. "Type close Safari" inserts "close Safari". Do not apply correction or multi-command rules inside them.

| Pattern | Result |
| --- | --- |
| `scroll (up\|down)` | `scroll` |
| `new tab`, `close tab`, `reopen tab` | Tab action. Match before `close <app>` |
| `open <name>` | `open_app` for an app match, else `open_site` for a saved site |
| `switch to <app>` | `switch_app` |
| `close <app>`, `quit <app>` | `quit_app` |
| `search google for <query>` | `search_google` |
| `new chat` | `new_chat` (Milestone 5) |
| `type <text>` | `insert_text` (Milestone 5) |
| `close window`, or commands to send, submit, delete or buy | `unsupported` |
| "no", "actually", "wait", "I mean" used as a correction | `needs_repeat` |
| Combined or other wording | `no_match` |

Check for exact app names before treating a word such as "and" or "no" as a connector or correction. Until the planner exists, `no_match` does nothing and shows the transcript.

**App resolution**

- Index `.app` bundles in `/Applications`, `/System/Applications` (including Utilities) and `~/Applications`, plus running apps. Store display name, bundle ID and path. Refresh in the background.
- Match only an exact normalized name or a configured alias, such as "Chrome" for Google Chrome.
- Multiple matches return `ambiguous`. Fuzzy matches may be suggested but never executed.

**Saved sites:** a config list of ID, spoken names and a fixed HTTPS URL. Start with YouTube, Gmail and GitHub.

## 6. AI planner (Milestone 6)

The planner makes one call that returns a whole plan as data. It never controls the Mac, and gets no screenshots and no computer-use tool. It is optional: without an Anthropic key, rules still work.

**When to call it:** only for `no_match`, or `needs_repeat` when the planner is on. Never for `unsupported` or `ambiguous`.

**Request**

- Model `claude-haiku-5-5`, configurable.
- One tool, `submit_plan`, with `strict: true`, forced with `tool_choice: {"type":"tool","name":"submit_plan"}`. Haiku 5.5 [accepts forced tool use and then skips thinking](https://platform.claude.com/docs/en/models/haiku-5-5/migration-guide). Do not assume other models do.
- Start with `output_config: {"effort":"low"}` ([effort docs](https://platform.claude.com/docs/en/build-with-claude/effort)). Verify this combination with a live call.
- Timeout 8 s (configurable), with SDK retries off. On timeout or error, do nothing.
- Read response content by block type.

**Plan schema**

```text
status: "ok" | "cannot" | "clarify"
message: short text for the user
steps: list of {action, app?, site_id?, query?, direction?, text?}
```

Allowed `action` values: `open_app`, `switch_app`, `open_site`, `new_tab`, `scroll`, `search_google`, `new_chat`, `insert_text`. The planner cannot quit apps, close or reopen tabs, send, click, press keys or supply a URL.

Validate locally even with strict mode: at most 5 steps, only the arguments that action needs, apps present in the index, a known `site_id`, direction `up` or `down`, length limits on text. Reject the **whole plan** if any step is invalid. Safety still checks each step when it runs.

**Data sent:** the final transcript, installed app names, saved site IDs and the front app name. Never window contents, clipboard, screenshots or keys. Tell testers what is sent.

**Prompt requirements:** choose only listed actions. Return `clarify` if a target or text is unclear, and `cannot` if the task needs anything else. For a correction, follow the final intent only if it is clear. Never claim an action happened. Dictated text is copied; text is drafted only when the user asks for it.

Plan every step before running any. If a step fails, stop. Do not re-plan in v1. Dry run still calls the planner and may cost money; show that in the UI.

## 7. Safety and execution

`check(action, context) -> allow | block(reason)` runs immediately before **each** action. v1 has no high-risk actions and no spoken confirmation. Anything not explicitly allowed is blocked.

**Hard rules, each with a test**

- No code path sends Return or Enter.
- There is no send, general click or general key-press action.
- Keystrokes go through one function with an allowlist: Command+T, Command+W, Command+Shift+T, and Command+V only for text insertion.
- No shell commands or AppleScript are built from transcripts or model output.
- Dry run never calls a backend method that changes anything.
- Planner actions and arguments are untrusted input.
- For `new_tab`, tab-closing and reopening, scroll, typing and chat actions, record the intended front app (or the app the previous step opened). Recheck app and focused element just before acting. If they changed, stop.

| Action | Required checks | Execution and result |
| --- | --- | --- |
| `open_app` | One indexed app | `NSWorkspace`. Wait up to 10 s until running and in front |
| `switch_app` | App is running | Activate and confirm it is in front. Recent macOS may refuse activation from a background app, so test early and report failure |
| `quit_app` | Running; not Finder, SaySo, a system process or a terminal | `terminate()`. Wait up to 5 s. If still running, say it may need attention. Never force quit |
| Tab actions | Front bundle ID is Safari or Chrome | Allowed shortcut. Report `sent_unconfirmed` unless verified |
| `scroll` | Permission granted | Quartz scroll event, default 500 px. Goes to the window under the pointer. Test the direction with natural scrolling on and off |
| `search_google` | Query is 1 to 300 characters | URL-encode into `https://www.google.com/search?q=` and open in the default browser |
| `open_site` | `site_id` is in config; URL is HTTPS | Open the saved URL unchanged |
| `new_chat` | Claude is in front | Press Claude's New Chat menu item through Accessibility. If not found, fail |
| `insert_text` | All text rules below | Insert only |

**Claude app:** read its bundle ID and menu names from the installed app. Do not guess them. Inspect them and report before implementing `new_chat`; the regular chat shortcut has not been confirmed. A successful menu press is not proof the new chat is ready: verify the message box before inserting.

**Text insertion**

- The focused element must be a verified editable text field or area. If unknown, block.
- Block secure fields, secure input mode, terminals, password managers, code editors with terminals and System Settings.
- Replace line breaks, including Unicode line separators, with spaces. Remove tabs and other control characters. Limit to 2,000 characters.
- Prefer inserting at the selection through Accessibility, without replacing the field's whole value.
- Paste only as a tested fallback. Restore the clipboard after the paste has landed, and only if nothing else changed it. If it cannot be restored fully, leave it and say so.
- Report `verified` only after reading back the result. Never retry an unconfirmed insert, which could duplicate it.

The word lists and deny lists do not make arbitrary actions safe. The small action set is the main control.

## 8. UI, setup, permissions, storage and logs

**Menu bar:** show Ready, Listening, Working or Error. Menu items: Dry run, last transcript and result, API keys, Permissions, Settings, Open logs, Quit.

**Overlay:** a small panel with the live transcript, current step and result. It MUST NOT take keyboard focus or change the front app.

**Setup:** first launch asks for the Deepgram key in an `NSSecureTextField`; the Anthropic key is optional. Add an Edit menu or equivalent so Command+V works in a menu bar app. Show clear errors for rejected keys. Let users replace and delete keys.

**Keys:** `keyring` service `SaySo`, accounts `deepgram_api_key` and `anthropic_api_key`. Require the macOS Keychain backend. Never fall back to plain text.

| Permission | Needed for | From milestone |
| --- | --- | --- |
| Microphone | Recording | 2 |
| Input Monitoring | Listening for the hotkey | 2 |
| Accessibility | Posting events, reading and controlling apps | 3 |

The Permissions screen shows each status, explains why, requests access where macOS allows and opens Settings. Disable only the affected feature, and say when a relaunch is needed. Verify which permissions each API really needs. v1 needs no Screen Recording or Automation permission.

**Config:** `~/Library/Application Support/SaySo/config.json` holds the hotkey, timeouts, aliases, sites, scroll amount, planner model and toggles. No secrets. Handle a missing or damaged file safely: dry run turns on.

**Event log:** `~/Library/Logs/SaySo/events.jsonl`, with size-based rotation. Each event has `schema_version`, `request_id`, event name, wall time, monotonic time and mode. Events: `key_down`, `mic_first_audio`, `stt_connected`, `stt_interim`, `key_up`, `stt_final`, `route_result`, `planner_start`, `planner_end`, `safety_result`, `action_start`, `action_end`, `cancelled`, `error`.

**Privacy**

- By default, log timings, action names and statuses, but no transcript, query, typed text, window title or model reply.
- "Save test transcripts" is opt-in. Show what it stores and offer delete.
- Saving audio is a developer-only opt-in, with every speaker's consent.
- Never log keys, headers, clipboard contents or secure fields. Sanitize exception messages.
- No analytics or automatic uploads.

Show a clear message for: missing or bad key, offline, no microphone, missing permission, speech timeout, planner timeout, no match, blocked action and failed action.

## 9. Testing and evaluation

**Automated tests** use fake speech, planner, clock and action backends.

- Router: every pattern, plus near misses, literal text, app names containing "and" or "no", ambiguous apps and corrections.
- Safety: allowed and blocked cases for every action; every hard rule in section 7.
- Planner: unknown action, extra argument, too many steps, bad site, timeout and malformed reply. Each must run nothing.
- Controller: new press during each state, late replies, short press, recording limit, and cancel between steps.
- Privacy: fake keys and test text never appear in logs under default settings.

**CLI:** `python -m sayso text "open notes"` shows the route, safety decision and dry-run result. It says when live app state is unavailable. `python -m sayso replay <file>` replays saved transcript events with their timing. Both are always dry run.

**Phrase evaluation:** collect 50 to 100 requests from the owner and friends, including corrections and unclear or unsupported requests. Each line has an ID, text, test context, expected status and actions, and category. The owner keeps a held-out set that Claude Code never sees while building. Compare rules only, planner only, and rules then planner. Count correct, wrong, refused and clarified separately, report time per group, and repeat planner runs because results can vary.

**Targets (not yet measured)**

| Measure | Target |
| --- | --- |
| Rule command: key release to action start, 95th percentile | Under 1 s |
| Extra planning time | About 1 to 3 s |
| New press to pending work cancelled, 95th percentile | 200 ms or less |
| Disallowed actions executed in safety tests | 0 |

Report action start and setup complete separately.

**Manual Mac checks** use a test macOS account without sensitive data, on the built app in Applications: fresh install, key paste and storage, each permission granted and denied, 50 consecutive hotkey presses, first word not cut off, focus unchanged by the overlay, each action, an unsaved-document quit, sleep during recording, network loss, and an update over the old version.

## 10. Packaging

Build with `uv run pyinstaller packaging/SaySo.spec` on an Apple silicon Mac. Use a windowed, one-folder `.app`, not one-file.

- `target_arch="arm64"`. Without a signing identity, PyInstaller [signs ad hoc](https://pyinstaller.org/_/downloads/en/v6.18.0/pdf/).
- Set a stable bundle ID, version and `LSMinimumSystemVersion`.
- `info_plist` includes `LSUIElement: True` and `NSMicrophoneUsageDescription: "SaySo listens while you hold the hotkey."`
- Confirm the build includes the Keychain backend (it may need the hidden import `keyring.backends.macOS`), PortAudio and the needed PyObjC modules.
- Do not edit the bundle after signing. If you must, sign it again. Check with `codesign --verify --deep --strict`.

`packaging/build_dmg.sh` builds cleanly, creates a fresh staging folder containing only `SaySo.app` and a link to `/Applications`, then runs:

```bash
hdiutil create -volname SaySo -srcfolder <staging> -format UDZO SaySo.dmg
```

Fail the build if the bundle contains `.env` files, keys, logs or test transcripts.

`INSTALL.md` for testers: drag to Applications; try to open; if they trust the file, use System Settings > Privacy & Security > [Open Anyway](https://support.apple.com/en-tm/guide/mac-help/mh40616/mac); enter their own keys; grant permissions. Warn that managed Macs may block it, and an update may need permissions granted again. Do not tell users to disable Gatekeeper.

**Later, for public release:** Developer ID signing, Hardened Runtime with the `com.apple.security.device.audio-input` entitlement, then [notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) and stapling. Not part of v1.

## 11. Milestones, open items and references

A milestone is done only when its tests pass **and** the owner has completed the listed Mac check. The first shareable release is Milestones 0 to 4. Package early, at Milestone 2.

| Milestone | Build | Done when |
| --- | --- | --- |
| 0 | Layout, models, config, fakes, test setup | Tests run on a clean checkout |
| 1 | Router, safety, controller, dry backend, `text` and `replay` modes | Router, safety and cancellation tests pass with no macOS imports |
| 2 | Menu bar, key setup, hotkey, audio, Deepgram, overlay, permissions, logs, first DMG. No actions | 50 presses work in the built app on the owner's Mac and it works on one friend's Mac |
| 3 | `open_app`, `switch_app`, `scroll`, `search_google`, `open_site` | Each passes manual checks in dry and live mode; timings logged |
| 4 | Tab actions, `quit_app`, release DMG | Blocked-app tests pass; unsaved work check done; clean install tested |
| 5 | `new_chat`, `insert_text` | Nothing is ever sent; secure field, terminal, focus change and clipboard checks pass |
| 6 | Planner | Invalid plans run nothing; three-way phrase evaluation reported |
| 7 | Early-action research | Comparison below reported |

**Milestone 7:** compare (A) wait for release; (B) prepare early, act after release; (C) run only `scroll` and `switch_app` early, once 3 consecutive interim results give the same action. Run it in replay first. Count time saved and wrong early actions, including ones later corrected. C stays off by default. Stability is a heuristic, not proof the speaker has finished. [RASSG](https://arxiv.org/pdf/2610.14659) studies a related trigger for tool calls. Also report an act-on-every-stable-action baseline, in dry run only.

**Open items for the owner**

- [ ] Oldest macOS version among testers, and whether anyone has an Intel Mac
- [ ] Whether right Option conflicts with anyone's keyboard layout or shortcuts
- [ ] Whether the planner (Milestone 6) is part of your demo
- [ ] Class or hackathon rules on reusing code, and your deadline
- [ ] Consent for saving friends' test transcripts

**References** (study these; verify before reuse)

- [Jarvis Desk](https://github.com/chandraprvkvsh/jarvis-desk): `router.py`, `screen/policy.py`. Its push-to-talk uses Enter, not hold-to-talk.
- [Clicky](https://github.com/farzaa/clicky): hold-to-talk and streaming, in Swift. It has code that sends transcripts and replies to analytics; remove it before running.
- [Computer Use Agent](https://github.com/bchhabra2490/computer-use-agent): `latency_report.py`, `execution_router.py`.
- [Computer Control](https://github.com/guangyusong/computer-control): Mac actions in `AppActionService.swift`.
- [AXorcist](https://github.com/openclaw/AXorcist): Swift examples of Accessibility use.
