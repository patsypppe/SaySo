# Milestone 2 (Act) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hold right Option, say a fixed command, release, and SaySo does it. No AI and no cost.

**Architecture:** A pure router turns the transcript into `Action`s. A pure executor runs them against a small `ActionBackend` of Mac primitives, with every section 7 rule applied in `safety.py` and the executor, so all of it is tested with fakes. The controller gains `ROUTING` and `EXECUTING` states, a cancel token per press, and one action thread.

**Tech Stack:** Python 3.12, `uv`, pytest; macOS-only: PyObjC 13.1 (adds `pyobjc-framework-applicationservices==13.1`), `rumps` 0.4.0, PyInstaller 6.22.3.

**Spec:** `SaySo v1 Technical Spec.md` (revision 2), sections 3, 4, 5, 7, 8, 10, 11, 13.

## Spike results (done before this plan, on the owner's Mac, macOS 26.4.1)

The probe ran as an app binary started from VS Code, borrowing VS Code's Accessibility grant. A Finder-launched SaySo may behave differently, so Task 7 re-checks.

- `NSWorkspace.openApplicationAtURL` brought Claude forward in 0.1-0.3 s. It did **not** raise Chrome's window within 6 s; `NSRunningApplication.activateWithOptions_` then did at once. So activation needs the fallback.
- `NSWorkspace.frontmostApplication` read **off the main thread went stale**. The system-wide `AXFocusedApplication` often returned `kAXErrorNoValue` (-25212). The window list names the wrong app when the front app has no window (desktop clicked).
- Command+T posted with `CGEventPost` worked (Chrome's window title changed).
- Chrome text box: `AXFocusedUIElement` gave an `AXTextField`; setting `AXSelectedText` inserted the text.
- Claude: `AXFocusedUIElement` returned -25212, but walking the window tree (about 600 elements) found one `AXTextArea` with `AXFocused` true and settable `AXSelectedText`. Inserting into Claude is **not yet tested**.

## Global Constraints

- Automated tests use fake speech, clock and action backends. They never open or quit apps, press keys or call paid APIs.
- No confirmation step and no practice mode. Nothing executes before the hotkey is released. Never execute interim text.
- Match the **whole** utterance, never a substring.
- `ambiguous` and `unsupported` never go to the agent. `no_match` shows `Not supported yet. Only the fixed commands work so far.` and runs nothing.
- No shell, AppleScript or code execution, and none built from transcripts.
- No typing or key presses into terminals or Script Editor. Never read, send, log or type into password or other secure fields. Block typing during secure input mode.
- Never force quit. Never quit Finder, SaySo or a system process.
- Check the cancel token immediately before every action, including after any wait. For tab, key and typing actions, recheck the intended front app just before acting; if it changed, stop.
- Type only into a verified editable field. Never retry an unconfirmed insert. Inserted text: line breaks become spaces, other control characters are removed, at most 2,000 characters, never Return.
- Report `verified` only after checking the outcome, otherwise `sent_unconfirmed`. Wait up to `app_front_timeout_s` (10) for an app to come forward and `app_quit_timeout_s` (5) for it to quit.
- Logs hold timings, action names and statuses only.
- `models.py`, `brain/*`, `safety.py`, `controller.py` and every module not on the Mac-only list import on Linux.
- Files under 800 lines, functions under 50, immutable data, no magic numbers.
- Commit format `<type>: <description>`. Do not push or merge. Never call a Mac feature working unless it was run on a Mac.

## Review Focus

1. App names with invisible characters or odd spacing (WhatsApp's name can start with U+200E): saying the name still matches. Test in Task 1.
2. A broken or unreadable `.app` in `/Applications`: it is skipped and the other apps still index. Test in Task 1.
3. A new press while the action thread is waiting for an app to come forward: the old command stops within one poll and sends nothing later. Test in Task 4.
4. The speech timeout in `tick()` firing during `ROUTING` or `EXECUTING` (today's code treats every non-listening state as finalizing): a slow app launch must not be cancelled by it. Test in Task 5.
5. The backend raising something unexpected mid-action: SaySo returns to Ready, shows a failure, and the log has no command text. Test in Task 5.

## File Structure

| File | Responsibility |
| --- | --- |
| `src/sayso/brain/apps.py` | Scan app folders, normalize names, resolve spoken names |
| `src/sayso/safety.py` | Section 7 checks and text sanitizing |
| `src/sayso/brain/router.py` | `route(text, context)` |
| `src/sayso/actions/backend_base.py` | `ActionBackend` primitives (replaces `perform`) |
| `src/sayso/actions/executor.py` | Runs one `Action`: waits, rechecks, cancellation |
| `src/sayso/actions/keys.py`, `describe.py`, `ax_search.py` | Key codes and shortcuts, result wording, focused-field search |
| `src/sayso/actions/backend_mac.py` | The Mac primitives (Mac-only) |
| `src/sayso/controller.py`, `src/sayso/action_thread.py` | Route and execute states; the single action thread |
| `src/sayso/cli.py` | `text` and `replay` |
| `src/sayso/app.py`, `ui/*` | Wiring, new states, Accessibility permission |

---

### Task 1: App index

**Files:** Create `src/sayso/brain/__init__.py`, `src/sayso/brain/apps.py`; Test `tests/test_apps.py`.

**Interfaces:**
- Consumes: `AppInfo(name: str, bundle_id: str, path: str | None)`.
- Produces:
  - `APP_FOLDERS: tuple[Path, ...]` = `/Applications`, `/Applications/Utilities`, `/System/Applications`, `/System/Applications/Utilities`, `~/Applications`
  - `normalize_name(name: str) -> str` (drops Unicode category `Cf`, collapses spaces, casefolds, drops a trailing `.app`)
  - `scan_apps(folders: Sequence[Path] = APP_FOLDERS) -> tuple[AppInfo, ...]` (name is the bundle's file name without `.app`; bundle id from `Contents/Info.plist` via `plistlib`; first bundle id wins)
  - `merge_apps(installed: Sequence[AppInfo], running: Sequence[AppInfo]) -> tuple[AppInfo, ...]` (one entry per bundle id, installed first; a running app with a different name is kept as a second name)
  - `find_apps(spoken: str, apps: Sequence[AppInfo], aliases: Mapping[str, str]) -> tuple[AppInfo, ...]` (exact normalized name or alias; distinct bundle ids only; never fuzzy)

- [ ] **Step 1: Write failing tests** using `.app` folders built under `tmp_path`: `test_scan_reads_name_and_bundle_id`, `test_scan_skips_bundle_with_broken_plist_and_keeps_others` (also: missing plist, plist without `CFBundleIdentifier`, missing folder), `test_normalize_ignores_case_spaces_and_invisible_marks` (`normalize_name("‎WhatsApp ") == "whatsapp"`), `test_find_by_exact_name_and_alias` ("chrome" with alias finds Google Chrome), `test_find_never_matches_part_of_a_name` ("goog" finds nothing), `test_two_apps_with_one_name_return_both`, `test_merge_dedupes_by_bundle_id_and_does_not_mutate_inputs`.
- [ ] **Step 2:** `uv run pytest tests/test_apps.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement. Any `OSError`, `plistlib.InvalidFileException` or wrong type skips that bundle only.
- [ ] **Step 4:** Same command, then `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add app index and name matching`

### Task 2: Safety rules

**Files:** Create `src/sayso/safety.py`; Modify `src/sayso/models.py`; Test `tests/test_safety.py`.

**Interfaces:**
- Produces in `models.py`: `@dataclass(frozen=True) class FocusedField: role: str; subrole: str; settable: bool; handle: object = field(default=None, compare=False, repr=False)`.
- Produces in `safety.py` (each `*_block_reason` returns `None` when allowed, else a short sentence for the owner):
  - `BROWSER_IDS = ("com.apple.Safari", "com.google.Chrome")`, `MAX_TYPED_CHARS = 2000`, `TEXT_ROLES = ("AXTextField", "AXTextArea", "AXComboBox")`
  - `TERMINAL_IDS`: `com.apple.Terminal`, `com.apple.ScriptEditor2`, `com.googlecode.iterm2`, `dev.warp.Warp-Stable`, `com.github.wez.wezterm`, `net.kovidgoyal.kitty`, `org.alacritty`, `com.mitchellh.ghostty`, `co.zeit.hyper`, `org.tabby`
  - `PROTECTED_IDS`: `com.apple.finder`, `com.apple.dock`, `com.apple.systemuiserver`, `com.apple.loginwindow`, `com.apple.WindowManager`, `com.apple.controlcenter`, `com.apple.notificationcenterui`, `com.apple.Spotlight`, `local.sayso.app`
  - `quit_block_reason(app: AppInfo) -> str | None` (also blocks any path under `/System/Library/`)
  - `keys_block_reason(front: AppInfo | None, intended_id: str | None) -> str | None` (no front app, no intended app, front differs, or front is a terminal)
  - `typing_block_reason(front: AppInfo | None, intended_id: str | None, secure_input: bool) -> str | None`
  - `field_block_reason(field: FocusedField | None) -> str | None` (none, secure subrole `AXSecureTextField`, role not in `TEXT_ROLES`, not settable)
  - `url_block_reason(url: str) -> str | None` (HTTPS with a host, no user name, no spaces or control characters)
  - `sanitize_text(text: str) -> str`

- [ ] **Step 1: Failing tests**, a blocked and an allowed case for every rule: `test_never_quit_finder_sayso_or_system_process`, `test_ordinary_and_system_applications_apps_may_quit` (`/System/Applications/Notes.app` is allowed), `test_keys_blocked_into_each_terminal`, `test_keys_blocked_when_front_app_changed_or_unknown`, `test_typing_blocked_during_secure_input`, `test_secure_field_blocked`, `test_unknown_or_read_only_field_blocked`, `test_text_field_allowed`, `test_only_https_urls`, `test_sanitize` with `"a\r\nb c d\x00e‮f" -> "a b c def"`, 2,001 characters cut to 2,000, `test_sanitize_keeps_emoji_joiners`, and `test_no_shell_or_applescript_anywhere_in_the_package` (no source file under `src/sayso` contains `subprocess`, `os.system`, `os.popen`, `NSAppleScript`, `NSTask`, `osascript`, `eval(` or `exec(`).
- [ ] **Step 2:** `uv run pytest tests/test_safety.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. `\r\n` becomes one space. Remove categories `Cc` and `Cf` except `‌` and `‍`.
- [ ] **Step 4:** Expected: PASS, suite green.
- [ ] **Step 5: Commit** `feat: add safety rules enforced in code`

### Task 3: Router

**Files:** Create `src/sayso/brain/router.py`; Test `tests/test_router.py`.

**Interfaces:**
- Consumes: Tasks 1 and 2; `Config.aliases`, `Config.sites`, `Action`, `ActionName`, `RouteResult`.
- Produces:
  - `@dataclass(frozen=True) class RouteContext: apps: tuple[AppInfo, ...]; aliases: Mapping[str, str]; sites: tuple[Site, ...]; front_app: AppInfo | None = None; default_browser: AppInfo | None = None`
  - `route(text: str, context: RouteContext) -> RouteResult`
- Action args (exact keys):

| Action | args |
| --- | --- |
| `OPEN_APP`, `SWITCH_APP`, `QUIT_APP` | `bundle_id`, `name`, `path` (omitted if unknown) |
| `OPEN_SITE` | `url`, `name` |
| `SEARCH_GOOGLE` | `query` |
| every tab action | `bundle_id`, `name`, `path` of the browser |
| `SELECT_TAB` | the browser keys plus `number` (`"1"`-`"8"`) |
| `SCROLL` | `direction` (`"up"` or `"down"`) |
| `TYPE_TEXT` | `text`, and `bundle_id`, `name` of the front app when known |

Phrases, tried in this order (after normalizing):

| Phrase | Result |
| --- | --- |
| `type <text>` | `TYPE_TEXT`, literal |
| `search google for <query>` | `SEARCH_GOOGLE`, literal |
| `close window` | `no_match` |
| `new tab`, `open new tab`, `open a new tab`, each optionally `in <browser>` | `NEW_TAB` |
| `next tab`, `switch to the next tab` | `NEXT_TAB` |
| `previous tab`, `switch to the previous tab` | `PREVIOUS_TAB` |
| `switch to the <n> tab`, `tab <n>`, `go to tab <n>` | `SELECT_TAB`; 9 or more is `no_match` |
| `last tab` | `LAST_TAB` |
| `close tab` | `CLOSE_TAB` |
| `reopen tab` | `REOPEN_TAB` |
| `scroll up`, `scroll down` | `SCROLL` |
| `open <name>` | app, else saved site, else `no_match` |
| `switch to <app>` | `SWITCH_APP` |
| `close <app>`, `quit <app>` | `QUIT_APP`; a blocked app is `unsupported` |

Rules: normalizing ignores case, extra spaces, end punctuation `.!?,` and a leading or trailing "please" (with any comma beside it). For `type` and `search google for`, only the leading "please" and the command words are removed; the rest is the original text unchanged. `<n>` accepts digits, words (`one`...`twelve`), ordinal words (`first`...`twelfth`) and digit ordinals (`3rd`). Browser: the one named (must resolve to `BROWSER_IDS`, else `no_match`); else the front app if a browser; else the default browser if a browser; else `ambiguous` with `No browser to use. Say which one, such as "new tab in Chrome".` Two apps for one name is `ambiguous`, naming both. Empty text after a command word is `no_match`.

- [ ] **Step 1: Failing tests:** `test_every_command_row` (parametrized over every phrase above, asserting name and args), `test_every_phrase_in_the_phrase_set_matches` (each line of `evals/phrases.jsonl` against a context holding those apps, with Chrome in front), `test_owner_examples` ("Open Claude.", "open a new tab in Chrome", "Next tab", "switch to the third tab"), `test_case_punctuation_and_please_ignored`, `test_literal_text_kept_exactly` (`"Type close Safari please"` -> text `close Safari please`), `test_every_number_form` for 1-8, `test_ninth_tab_and_higher_is_no_match`, `test_near_misses_are_no_match` ("tab", "open", "please", "", "close window", "new tab now", "open chrome and new tab", "no actually open notes", "don't open notes"), `test_app_name_containing_and_or_no_matches_whole`, `test_open_prefers_app_over_site`, `test_ambiguous_app`, `test_browser_choice_order`, `test_new_tab_in_a_non_browser_is_no_match`, `test_quit_finder_is_unsupported`, `test_route_is_pure` (same inputs, equal results, context unchanged).
- [ ] **Step 2:** `uv run pytest tests/test_router.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement with compiled whole-string patterns, in table order.
- [ ] **Step 4:** Expected: PASS, suite green.
- [ ] **Step 5: Commit** `feat: add rules router for fixed commands`

### Task 4: Executor

**Files:** Rewrite `src/sayso/actions/backend_base.py`; Create `src/sayso/actions/executor.py`, `keys.py`, `describe.py`; Modify `tests/fakes.py` (`FakeBackend`), `tests/test_backend_fake.py`; Test `tests/test_executor.py`.

**Interfaces:**
- Consumes: `safety`, `Config`, `Clock`, `OWN_EVENT_MARKER`.
- Produces:

```python
class BackendError(Exception): ...

class ActionBackend(Protocol):
    def front_app(self) -> AppInfo | None: ...
    def running_apps(self) -> tuple[AppInfo, ...]: ...
    def is_running(self, bundle_id: str) -> bool: ...
    def default_browser(self) -> AppInfo | None: ...
    def can_control(self) -> bool: ...            # Accessibility allowed
    def activate(self, app: AppInfo) -> None: ...     # launch or ask to come forward
    def force_front(self, app: AppInfo) -> None: ...  # second way, for a running app
    def quit(self, app: AppInfo) -> None: ...         # normal quit only
    def open_url(self, url: str) -> None: ...
    def press(self, shortcut: Shortcut) -> None: ...
    def scroll(self, pixels: int) -> None: ...        # positive scrolls down
    def secure_input(self) -> bool: ...
    def focused_field(self, app: AppInfo) -> FocusedField | None: ...
    def insert_text(self, field: FocusedField, text: str) -> bool: ...  # True: seen in the field
```

  - `keys.py`: `@dataclass(frozen=True) class Shortcut: key: str; modifiers: tuple[str, ...] = ()`; `KEY_CODES = {"t": 17, "w": 13, "tab": 48, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25}`; `MODIFIER_FLAGS = {"command": 0x100000, "control": 0x40000, "shift": 0x20000}`; `shortcut_for(action: Action) -> Shortcut` (new `cmd+t`, next `ctrl+tab`, previous `ctrl+shift+tab`, select `cmd+<n>`, last `cmd+9`, close `cmd+w`, reopen `cmd+shift+t`).
  - `executor.py`: `class CancelToken` (`cancel() -> None`, `cancelled: bool`, backed by `threading.Event`); `Executor(backend: ActionBackend, clock: Clock, config: Config)`; `run(action: Action, token: CancelToken) -> ActionResult`; `POLL_S = 0.05`; `FALLBACK_AFTER_S = 1.0`.
  - `describe.py`: `describe(action: Action, result: ActionResult) -> str`. Verified: `Opened Claude.`; unconfirmed: `Sent: new tab in Google Chrome.`; otherwise the result's reason. Never includes typed text or a search query: `Sent: typing.`, `Sent: Google search.`

Behavior per action:

| Action | Steps and result |
| --- | --- |
| open, switch | `activate`; poll `front_app`; every `FALLBACK_AFTER_S` while running and not front, `force_front`. Front: `verified`. Timeout: `failed` |
| quit | `quit_block_reason`; not running: `failed` "`<name>` is not running."; `quit`; gone within the timeout: `verified`; else `sent_unconfirmed` "It may be asking about unsaved work." |
| site, search | `url_block_reason`; `open_url`; `sent_unconfirmed`. Search URL `https://www.google.com/search?q=` + `urllib.parse.quote_plus(query)` |
| tab actions | `NEW_TAB` on a browser that is not running: bring forward only, `verified`. Other tab action, not running: `failed`. Else require `can_control`, bring forward as for open, `keys_block_reason`, `press`: `sent_unconfirmed` |
| scroll | require `can_control`; `scroll(±config.scroll_pixels)`: `sent_unconfirmed` |
| type | require `can_control`; `sanitize_text` (empty: `blocked`); `typing_block_reason`; `focused_field`; `field_block_reason`; recheck `typing_block_reason`; `insert_text` once: `True` is `verified`, `False` is `sent_unconfirmed` |

The token is checked before every backend call that changes something and after every sleep; if set, return `ActionResult("cancelled")`. `BackendError` becomes `ActionResult("failed", ...)`. Without Accessibility: `blocked` "Allow Accessibility in Permissions."

- [ ] **Step 1: Failing tests** (`FakeBackend` records every call in order, and can be told how many polls or `force_front` calls it takes to come forward): one test per row and result, plus `test_force_front_used_when_activate_is_not_enough`, `test_cancel_while_waiting_stops_within_one_poll_and_sends_nothing` (token cancelled from a clock hook mid-wait; no `press` or `force_front` afterwards), `test_cancelled_token_does_nothing_at_all`, `test_front_app_change_before_press_blocks`, `test_front_change_between_field_lookup_and_insert_blocks`, `test_terminal_secure_field_and_secure_input_never_insert`, `test_unconfirmed_insert_is_not_retried`, `test_no_accessibility_blocks_keys_scroll_and_typing_but_not_open`, `test_backend_error_is_failed`, `test_describe_never_includes_typed_text_or_query`, `test_shortcut_for_every_tab_action`.
- [ ] **Step 2:** `uv run pytest tests/test_executor.py tests/test_backend_fake.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement, one small method per row.
- [ ] **Step 4:** Expected: PASS, suite green.
- [ ] **Step 5: Commit** `feat: add action executor with cancellation and front-app rechecks`

### Task 5: Controller routes and acts

**Files:** Modify `src/sayso/controller.py`, `tests/rig.py`, existing `tests/test_controller_*.py` where they assume idle after "heard"; Create `src/sayso/action_thread.py`; Test `tests/test_controller_act.py`, `tests/test_action_thread.py`. If `controller.py` passes about 350 lines, move the routing and running job into `src/sayso/command.py`.

**Interfaces:**
- Consumes: `route`, `RouteContext`, `Executor`, `CancelToken`, `describe`.
- Produces: `State.ROUTING`, `State.EXECUTING`; `UiUpdate.kind` gains `"result"`; `Controller(..., executor: Executor, context: Callable[[], RouteContext], actions: Background)`; `ActionThread` (`submit(job)`, `start()`, `stop()`), one thread, jobs run in order, a job that raises does not end it.

Behavior: on a heard transcript, show `heard`, go to `ROUTING`, submit one job to `actions`. The job builds the context, routes, and for `matched` goes to `EXECUTING` and runs each action. `verified` and `sent_unconfirmed` show a `result`; `blocked` and `failed` show a `notice`; `no_match`, `ambiguous` and `unsupported` show a `notice` of the form `"<transcript>": <reason>`. A press cancels the token. Cancelling during `ROUTING` or `EXECUTING` shows `Stopped. Nothing had run yet.` or `Stopped. Already done: <descriptions>.`; if the cancelling press then turns out shorter than `min_press_ms`, show that message again so it is not lost. Anything delivered with an old request id is logged `late_result` and dropped. Log events: `route` (`status`), `action_start` (`action`, `duration_ms` since release), `action_result` (`action`, `status`).

- [ ] **Step 1: Failing tests:** `test_matched_command_runs_after_release_and_shows_result`, `test_nothing_runs_before_release`, `test_no_match_shows_not_supported_yet_and_runs_nothing`, `test_ambiguous_and_unsupported_show_reason`, `test_press_during_routing_runs_nothing`, `test_press_during_execution_cancels_the_token`, `test_short_press_keeps_the_stopped_message`, `test_late_action_result_is_dropped`, `test_speech_timeout_does_not_fire_while_routing_or_executing` (advance the clock 30 s, `tick()`), `test_unexpected_backend_error_returns_to_idle_with_notice`, `test_command_text_never_reaches_the_log` (sentinel as typed text, search query and app name through every path), `test_action_thread_runs_in_order_and_survives_a_failing_job`.
- [ ] **Step 2:** `uv run pytest -q`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement. `tick()` must test `State.FINALIZING` explicitly. The job never holds the controller lock while calling the executor.
- [ ] **Step 4:** Expected: all PASS.
- [ ] **Step 5: Commit** `feat: route and run commands with cancel on new press`

### Task 6: `text` and `replay`

**Files:** Modify `src/sayso/cli.py`, `src/sayso/__main__.py`; Test `tests/test_cli.py`.

**Interfaces:**
- Consumes: `route`, `scan_apps`, `load_config`, `sayso.voice.stt_fake.load_events`.
- Produces: `run_cli(argv, *, start_app, check_modules=(), context: Callable[[], RouteContext] | None = None) -> int`; usage `sayso [--check | text <words> | replay <events.jsonl> | score <phrases.jsonl> <transcripts.jsonl>]`.

Output: `route: <status>`, then `reason: <reason>` if any, then one `action: <name> key=value ...` line per action. `replay` routes the final event only; with none, prints `no final transcript; nothing would run`. The default context has the scanned apps, no front app, and on macOS the real default browser. Nothing is executed and no executor is constructed.

- [ ] **Step 1: Failing tests:** `test_text_prints_route_and_actions`, `test_text_no_match`, `test_replay_routes_the_final_event_not_interim`, `test_replay_without_final`, `test_replay_bad_or_missing_file_exits_2_without_traceback_or_content`.
- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. **Step 4:** Expected: PASS. Then run `uv run python -m sayso text "open claude"`; expected first line `route: matched`.
- [ ] **Step 5: Commit** `feat: add text and replay developer modes`

### Task 7: Mac backend

**Files:** Create `src/sayso/actions/ax_search.py`, `backend_mac.py`; Modify `pyproject.toml`, `uv.lock`, `src/sayso/__main__.py` (`MAC_MODULES`), `tests/test_mac_smoke.py`; Test `tests/test_ax_search.py`.

**Interfaces:**
- Consumes: `ActionBackend`, `KEY_CODES`, `MODIFIER_FLAGS`, `OWN_EVENT_MARKER`, `TEXT_ROLES`.
- Produces: `find_focused_text(root: T, attribute: Callable[[T, str], object], *, max_elements: int = 6000, deadline: Callable[[], bool]) -> T | None` (returns the single text-role element with `AXFocused` true; two or more, none, or a limit reached first returns `None`); `class MacBackend` implementing `ActionBackend`.

Mac details: read `frontmostApplication`, `runningApplications` (regular activation policy only) and running state **on the main thread** (`AppHelper.callAfter` plus an event, 1 s timeout, direct call if already on main). `activate`: `openApplicationAtURL` with `activates`. `force_front`: `activateWithOptions_`. `quit`: `terminate()`, never `forceTerminate`. `press`/`scroll`: `CGEventPost(kCGHIDEventTap)` with `kCGEventSourceUserData = OWN_EVENT_MARKER`. `secure_input`: `IsSecureEventInputEnabled` from Carbon via `ctypes`. `focused_field`: `AXFocusedUIElement`, else `find_focused_text` on the focused window with a 1.5 s limit; messaging timeout 1 s. `insert_text`: read `AXValue`, set `AXSelectedText` (error raises `BackendError`), read again; `True` only if the value changed and contains the text.

- [ ] **Step 1:** `uv add "pyobjc-framework-applicationservices==13.1 ; sys_platform == 'darwin'"`. Check each function used against the installed package.
- [ ] **Step 2: Failing tests** for `ax_search`: `test_finds_the_focused_text_area`, `test_ignores_focused_non_text_and_unfocused_text`, `test_two_focused_fields_is_none`, `test_stops_at_element_limit_and_deadline`.
- [ ] **Step 3:** Implement both files. Run `uv run pytest -q`; expected PASS, including the Linux import test.
- [ ] **Step 4:** Add read-only Mac smoke tests (`mac` marker): `front_app`, `running_apps`, `default_browser`, `secure_input`, `can_control` return the right types. Run `SAYSO_MAC_TESTS=1 uv run pytest tests/test_mac_smoke.py -q`.
- [ ] **Step 5: Verify front-app reading while apps switch** with a scratch script (not committed): a run loop on the main thread, a worker that calls `activate` on two apps and compares `front_app()` with the visible app. Tell the owner first. If the main-thread read is also stale, switch to `AXFocusedApplication`, falling back to the window list, and record the finding in the code.
- [ ] **Step 6: Commit** `feat: add Mac action backend`

### Task 8: Wiring, UI and Accessibility permission

**Files:** Modify `src/sayso/app.py`, `ui/overlay.py`, `ui/menubar.py`, `ui/permissions.py`, `ui/permissions_mac.py`; Test `tests/test_permissions_model.py`.

**Interfaces:**
- Produces: `Permission.ACCESSIBILITY`, `Feature.CONTROL`; title `Accessibility`; why `So SaySo can press keys, scroll and type for you.`

Wiring: `app.py` builds `MacBackend`, `Executor`, `ActionThread` (stopped on quit) and a context provider that merges a cached `scan_apps()` result (refreshed on a background thread every 60 s) with `running_apps()`; speech vocabulary uses the same names. Menu: add states Routing and Executing as `Working`, and separate `Last heard` and `Last result` items. Overlay: `result` lingers like `notice`. Missing Accessibility does not mark voice or hotkey unavailable; the status reads `Ready (Accessibility not allowed)`. Request with `AXIsProcessTrustedWithOptions` and the prompt option; settings pane `Privacy_Accessibility`.

- [ ] **Step 1: Failing tests:** `test_accessibility_disables_only_control`, update `test_nothing_granted_disables_both_features` to three features, and `test_every_state_has_menu_text` (a Mac smoke test that `STATUS_TEXT` covers every `State`).
- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. **Step 4:** `uv run pytest -q` and `SAYSO_MAC_TESTS=1 uv run pytest -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: connect commands to the app and add Accessibility permission`

### Task 9: Bundle, checks and docs

**Files:** Modify `packaging/SaySo.spec`, `README.md`, `tests/test_packaging_files.py`; Create `docs/manual-checks/milestone-2.md`.

- [ ] **Step 1: Failing test** `test_spec_takes_an_optional_signing_identity` (`SAYSO_SIGN_IDENTITY` read from the environment and passed as `codesign_identity`; unset means ad hoc, as now).
- [ ] **Step 2:** Implement in the spec file. Run `./packaging/build_dev_app.sh`; expected `Built dist/SaySo.app`.
- [ ] **Step 3:** Write `docs/manual-checks/milestone-2.md`: the four owner examples; every section 4 command; Chrome and Safari each (Safari's Command+number shortcuts enabled); type into Chrome, Claude and Notes; type refused in Terminal and a password box; quit TextEdit with unsaved work; scroll direction; press the hotkey to stop while an app is launching; commands with Accessibility off; focus unchanged by the overlay; release-to-action time from the log; which phrases were heard wrong. Include how to create a code-signing certificate in Keychain Access (Certificate Assistant > Create a Certificate > Code Signing, named `SaySo Local`) and build with `SAYSO_SIGN_IDENTITY="SaySo Local"`, marked optional.
- [ ] **Step 4:** Update `README.md` status to what Milestone 2 does and does not do.
- [ ] **Step 5:** `uv run pytest -q`; commit `chore: add Milestone 2 checks and optional stable signing`
- [ ] **Step 6:** Report per spec section 0 item 8: what changed, commands run, results, what was not tested, and the manual checks. Milestone 2 is done only when the owner's four examples work by voice.
