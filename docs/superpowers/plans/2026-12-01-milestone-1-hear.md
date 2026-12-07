# Milestone 1 (Hear) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hold right Option, speak, release, and SaySo shows what Apple's on-device speech heard (menu bar, overlay, permissions screen, event log). It acts on nothing yet.

**Architecture:** All behavior lives in pure-Python modules that run on Linux and are tested with fakes: event log, vocabulary, hotkey translator, and the listening half of the controller. The Mac parts (microphone, Apple speech, key tap, menu bar, overlay, permissions) are thin adapters behind those interfaces and are checked on the owner's Mac, not in the automated suite.

**Tech Stack:** Python 3.12, `uv`, pytest; macOS-only: `rumps` 0.4.0, PyObjC 13.1 (Cocoa, Quartz, AVFoundation, Speech), PyInstaller 6.22.3 (versions from the spike, pinned in `uv.lock`).

**Spec:** `SaySo v1 Technical Spec.md` (revision 2), sections 3, 8, 9, 10, 11, 13.

## Spike result (done before this plan)

A throwaway app bundle on the owner's Mac (M1 Pro, macOS 26.4.1) showed: microphone and speech permissions can be granted to a bundled Python app; on-device recognition is available for en-US; first audio arrives 0.24-0.30 s after start; the final result arrives 0.04-0.42 s after audio stops. Accuracy was mixed: of 4 tries, one "no speech detected" (spoken too quietly or late), one "Open a new prime" (wrong), one empty final after an interim "Tab", one correct "Open a new tab in Chrome". The owner says it works if they speak loudly. So Apple speech is **technically viable but accuracy is unproven**. The provider interface stays swappable; Task 9 ends in the accuracy decision the spec requires.

## Global Constraints

- Automated tests use fake backends. They never open apps, press keys, use the microphone or call paid APIs.
- No API keys anywhere. This milestone needs none.
- Log timings, action names and statuses only: no transcript, query, typed text, window title or screen content. No analytics.
- Never listen while idle. Open the microphone on press, close it after release. Do not save audio.
- Never execute interim text. No final result within `speech_timeout_s` (2) of release, or empty text: execute nothing.
- Hotkey: listen-only Quartz event tap, no `pynput`. Do not swallow keys. Another key during the hold cancels. Press shorter than `min_press_ms` (250) only cancels.
- Callbacks from hotkey, audio and speech only enqueue. No waits or sleeps on the main thread.
- `models.py`, `controller.py`, `safety.py` and every module not on the Mac-only list import on Linux.
- Code limits: files under 800 lines, functions under 50, no mutation of shared objects, no hardcoded magic numbers (use `Config` or named constants).
- Commit format `<type>: <description>`. Do not push.
- Never call a Mac feature working unless it was run on a Mac.

## Review Focus

1. Option pressed together with another modifier or key (Option+Shift, Option+Tab): must not start or must cancel a recording.
2. Stuck states: sleep or screen lock during the hold, tap disabled by macOS, microphone unplugged, permission revoked mid-hold: always return to IDLE with the microphone closed.
3. "No speech" outcomes: error 1110, an empty final after interim text, and final text that is only spaces: say "heard nothing" and execute nothing.
4. Privacy: a sentinel transcript run through the whole controller and logger never appears in `events.jsonl` or exception text.
5. Press spam (50 quick presses, press during FINALIZING, release with no press): no leaked threads, every started recording stopped exactly once.

## File Structure

| File | Responsibility |
| --- | --- |
| `src/sayso/storage/eventlog.py` | Rotating JSONL log with a field allowlist |
| `src/sayso/voice/vocabulary.py` | `contextualStrings` from config |
| `src/sayso/voice/hotkey.py` | Pure key-event translator and key table |
| `src/sayso/voice/audio_base.py` | `AudioSource` protocol |
| `src/sayso/controller.py` | Listening half of the state machine |
| `src/sayso/storage/transcripts.py`, `src/sayso/scoring.py` | Opt-in test transcripts and phrase scoring |
| `src/sayso/voice/audio.py`, `stt_apple.py`, `hotkey_tap.py` | Mac adapters (Mac-only) |
| `src/sayso/ui/overlay.py`, `menubar.py`, `permissions.py`, `src/sayso/__main__.py` | Mac UI and wiring (Mac-only) |
| `packaging/SaySo.spec`, `packaging/build_dev_app.sh`, `docs/manual-checks/milestone-1.md`, `evals/phrases.jsonl` | Dev bundle, owner checks, phrase set |

Mac-only modules (skipped by the Linux import test, listed in `tests/test_portability.py` as `MAC_ONLY`): `voice/audio.py`, `voice/stt_apple.py`, `voice/hotkey_tap.py`, `ui/*`, `__main__.py`, `actions/backend_mac.py`.

---

### Task 1: Event log

**Files:** Create `src/sayso/storage/eventlog.py`; Test `tests/test_eventlog.py`.

**Interfaces:**
- Consumes: `Clock` (`sayso.clock`).
- Produces: `EventLog(path: Path, clock: Clock, *, wall: Callable[[], float] = time.time, max_bytes: int = 1_000_000, backups: int = 3)` with `log(request_id: str | None, event: str, **fields: int | float | bool | str) -> None` and `rejected: int`. Constants `SCHEMA_VERSION = 1`, `ALLOWED_FIELDS = frozenset({"duration_ms", "status", "reason", "state", "action", "peak_level", "chunks", "code"})`.

- [ ] **Step 1: Write failing tests** `test_writes_one_json_line_with_schema_fields` (keys `schema_version, request_id, event, wall, mono`), `test_rotates_at_max_bytes_and_keeps_backups` (`events.jsonl.1..3`, oldest dropped), `test_unknown_field_name_is_dropped_and_counted`, `test_free_text_value_is_dropped` (anything not matching `^[a-z0-9_.-]{1,40}$`, including spaces and uppercase), `test_sentinel_text_never_reaches_disk`, `test_unwritable_path_never_raises_and_counts` (monkeypatched open raising `PermissionError`), `test_creates_missing_parent_folder`, `test_parallel_writers_produce_whole_lines` (8 threads x 100 events, every line parses).
- [ ] **Step 2:** Run `uv run pytest tests/test_eventlog.py -q`. Expected: all fail (module missing).
- [ ] **Step 3: Implement** with a lock around write and rotate. `log` never raises for I/O or bad fields; bad fields increment `rejected` and the event is still written without them.
- [ ] **Step 4:** Same command. Expected: PASS. Then `uv run pytest -q` all green.
- [ ] **Step 5: Commit** `feat: add rotating event log with privacy allowlist`

### Task 2: Vocabulary

**Files:** Create `src/sayso/voice/vocabulary.py`; Test `tests/test_vocabulary.py`.

**Interfaces:**
- Consumes: `Config` (`aliases`, `sites`).
- Produces: `build_contextual_strings(config: Config, extra_app_names: Sequence[str] = ()) -> list[str]` and `MAX_STRINGS: int`.

- [ ] **Step 1: Failing tests:** `test_includes_command_words` ("new tab", "next tab", "previous tab", "last tab", "close tab", "reopen tab", "scroll down", "open", "quit", "search"), `test_includes_site_names_and_aliases`, `test_includes_extra_app_names`, `test_dedupes_case_insensitively_keeping_first`, `test_caps_at_max_strings_keeping_commands_first`, `test_skips_empty_and_padded`, `test_does_not_mutate_inputs`.
- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. Before choosing `MAX_STRINGS`, read Apple's `contextualStrings` documentation for a limit and record the source in a code comment. **Step 4:** Expected PASS, suite green. **Step 5: Commit** `feat: add speech vocabulary builder`

### Task 3: Hotkey translator

**Files:** Create `src/sayso/voice/hotkey.py`; Test `tests/test_hotkey.py`.

**Interfaces:**
- Produces: `HotkeySignal(StrEnum)` = `PRESS`, `RELEASE`, `CANCEL`; frozen `KeyEvent(kind: Literal["flags", "key_down", "tap_disabled", "sleep"], keycode: int, flags: int, own: bool = False)`; `HOTKEYS: dict[str, HotkeySpec]` with frozen `HotkeySpec(keycode: int, device_mask: int, family_mask: int)`; `lookup_hotkey(name: str) -> HotkeySpec` (ValueError on unknown, message names the allowed values only); `HotkeyTranslator(spec)` with `feed(event: KeyEvent) -> HotkeySignal | None`.
- Initial values to verify on the Mac in Task 7: `right_option` = keycode 61, device mask 0x40, family mask 0x80000 (Option).

- [ ] **Step 1: Failing tests:** `test_press_then_release` (flags event with key down then up), `test_left_option_is_ignored`, `test_other_key_during_hold_cancels_once`, `test_option_plus_shift_does_not_press` (a different modifier already held), `test_own_events_ignored`, `test_tap_disabled_while_held_cancels`, `test_sleep_while_held_cancels`, `test_release_without_press_is_none`, `test_double_press_without_release_is_one_press`, `test_cancel_then_release_gives_nothing_more`, `test_unknown_hotkey_name_raises_value_error`.
- [ ] **Step 2:** Run. Expected FAIL. **Step 3:** Implement as a tiny state machine (`idle`, `held`, `cancelled-until-release`). **Step 4:** PASS, suite green. **Step 5: Commit** `feat: add hotkey translator`

### Task 4: Controller, press and release

**Files:** Create `src/sayso/voice/audio_base.py`, `src/sayso/controller.py`; extend `tests/fakes.py` (`FakeAudioSource`, `FakeUi`, `InlineBackground`); Test `tests/test_controller_press.py`.

**Interfaces:**
- Consumes: `SpeechProvider`, `Clock`, `Config`, `EventLog`, `HotkeySignal`.
- Produces: `AudioSource` protocol (`start(on_chunk: Callable[[AudioChunk], None]) -> None`, `stop() -> None`, `peak_level() -> float`); `State(StrEnum)` = `IDLE`, `LISTENING`, `FINALIZING`; frozen `UiUpdate(request_id: str, state: State, kind: Literal["state", "interim", "heard", "notice"], text: str = "")`; `UiSink` protocol (`show(update: UiUpdate) -> None`); `Background` protocol (`submit(fn: Callable[[], None]) -> None`); `Controller(*, clock, provider, audio, ui, log, config, background, new_id: Callable[[], str] = default)` with `state`, `on_signal(signal)`, `on_interim(request_id, text)`, `tick()`.
- Rulings to ledger: the spec lists the controller under Milestone 2, but Milestone 1 cannot work without the listening half, so only that half is built here. `stt_base.send` widens to `AudioChunk = Any` so the Mac provider can take native buffers; the fake provider keeps rejecting non-bytes.

- [ ] **Step 1: Failing tests:** `test_press_starts_audio_and_provider_with_new_id`, `test_each_press_gets_a_different_request_id`, `test_release_after_min_press_moves_to_finalizing`, `test_press_shorter_than_min_press_only_cancels` (provider aborted, audio stopped, nothing shown as heard), `test_new_press_cancels_previous_request_and_stops_its_audio`, `test_press_during_finalizing_cancels_and_starts_new`, `test_interim_for_old_id_is_dropped`, `test_cancel_signal_returns_to_idle_with_audio_stopped`, `test_release_in_idle_is_ignored`, `test_audio_chunks_are_forwarded_to_provider_only_while_listening`, `test_provider_start_failure_shows_notice_and_returns_to_idle`, `test_audio_start_failure_shows_no_microphone_notice_and_aborts_provider`.
- [ ] **Step 2:** Run. Expected FAIL. **Step 3:** Implement with a single lock around state; `on_signal` and `on_interim` only mutate state and call injected collaborators (no sleeping). **Step 4:** PASS, suite green. **Step 5: Commit** `feat: add controller press and release handling`

### Task 5: Controller, timing, results and logging

**Files:** Modify `src/sayso/controller.py`; Test `tests/test_controller_finish.py`.

**Interfaces:** Adds behavior to `Controller.tick()` using `config.audio_tail_ms`, `max_recording_s`, `speech_timeout_s`. `finish()` runs through `Background.submit`; its result carries the request id and is dropped if stale.

- [ ] **Step 1: Failing tests:** `test_audio_stops_only_after_tail` (FakeClock advance 149 ms then 150 ms), `test_final_text_is_shown_as_heard`, `test_recording_over_max_seconds_is_discarded_with_notice`, `test_no_final_within_speech_timeout_shows_notice_and_nothing_heard`, `test_empty_final_shows_heard_nothing`, `test_whitespace_only_final_shows_heard_nothing`, `test_speech_timeout_error_from_provider_shows_heard_nothing`, `test_speech_error_shows_unavailable_notice`, `test_late_final_for_old_id_is_dropped`, `test_new_press_during_finish_drops_its_result`, `test_log_has_timings_and_statuses_but_no_text` (sentinel transcript "SENTINEL-TEXT" through the whole flow, then assert it is absent from the log file and from every `UiUpdate` except the one `heard`), `test_peak_level_logged_per_request` (helps diagnose "no speech detected" from quiet speech), `test_fifty_presses_stop_audio_exactly_once_each`, `test_exception_message_with_sentinel_is_not_logged`.
- [ ] **Step 2:** Run. Expected FAIL. **Step 3:** Implement. Log events: `press`, `release`, `audio_started` (`duration_ms`), `audio_stopped` (`peak_level`, `chunks`), `final` (`duration_ms`, `status`), `cancelled` (`reason`). **Step 4:** PASS, suite green. **Step 5: Commit** `feat: add controller finish, timeouts and logging`

### Task 6: Test transcripts and phrase scoring

**Files:** Create `src/sayso/storage/transcripts.py`, `src/sayso/scoring.py`, `evals/phrases.jsonl`; Modify `src/sayso/controller.py` (optional `transcripts: TranscriptStore | None`); Test `tests/test_transcripts.py`, `tests/test_scoring.py`.

**Interfaces:**
- Produces: `TranscriptStore(path: Path, enabled: Callable[[], bool])` with `add(heard: str) -> None`, `delete() -> None`, `describe() -> str` (what is stored and where); `normalize(text: str) -> str` (lowercase, collapse spaces, strip punctuation); `score(expected: Sequence[str], heard: Sequence[str]) -> ScoreReport` with `exact`, `total`, `word_error_rate`, `misses: list[tuple[str, str]]`.
- Rule: nothing is written unless the owner turned the setting on (off by default, per spec section 10). `evals/phrases.jsonl` holds about 30 owner-style commands (`{"expected": "open a new tab in chrome"}` per line), covering the section 4 table, app names and ordinals.

- [ ] **Step 1: Failing tests:** `test_disabled_store_writes_nothing`, `test_enabled_store_appends_and_delete_removes_file`, `test_describe_names_the_path_and_that_audio_is_not_saved`, `test_normalize_*` (case, punctuation, double spaces, empty), `test_score_counts_exact_matches_and_lists_misses`, `test_score_word_error_rate_known_values`, `test_score_unequal_lengths_reports_missing_as_misses`, `test_phrases_file_is_valid_jsonl_with_unique_phrases`.
- [ ] **Step 2-5:** Run (FAIL), implement, run (PASS, suite green), commit `feat: add opt-in test transcripts and phrase scoring`

### Task 7: Mac voice adapters

**Files:** Create `src/sayso/voice/audio.py`, `stt_apple.py`, `hotkey_tap.py`; Modify `pyproject.toml` (macOS-only dependencies with `sys_platform == 'darwin'`, then `uv lock`), `tests/test_portability.py` (`MAC_ONLY` skip list); Test `tests/test_mac_smoke.py` (marked `mac`, runs only with `SAYSO_MAC_TESTS=1`).

**Interfaces:**
- Produces: `MacAudioSource` (implements `AudioSource` with `AVAudioEngine`, tap on input node, `peak_level()` from buffers); `AppleSpeechProvider(config, vocabulary: Sequence[str], on_interim)` (implements `SpeechProvider`; `requiresOnDeviceRecognition` true; punctuation off; `contextualStrings` set; recognizer queue set to a background queue; `finish()` waits on an event with `speech_timeout_s`; raises `SpeechTimeout`); `EventTap(spec: HotkeySpec, on_event: Callable[[KeyEvent], None])` with `install()`, `remove()` (Quartz listen-only tap on the main run loop; callback only calls `on_event`; re-enables a disabled tap and reports `tap_disabled`; reports `sleep` from workspace sleep notifications).
- Spec check first: read the installed PyObjC signatures for each call (the spike verified the selector names exist). Verify right Option keycode and flags on the real Mac with a read-only print script before trusting the Task 3 table values; correct the table and its tests if they differ.

- [ ] **Step 1: Failing tests** (Linux, in the normal suite): `test_portability_skips_only_listed_mac_modules` and `test_every_non_mac_module_still_imports_with_macos_libs_blocked`. Mac smoke tests: `test_audio_source_constructs_without_starting`, `test_provider_reports_on_device_support`, `test_tap_translates_synthetic_flags_event_to_keyevent` (pure conversion function, no tap installed).
- [ ] **Step 2:** Run `uv run pytest -q`. Expected: new portability tests FAIL. **Step 3:** Implement adapters. `send` passes the native buffer straight to `appendAudioPCMBuffer_`. **Step 4:** Suite green on Linux (Docker) and on the Mac; `SAYSO_MAC_TESTS=1 uv run pytest -m mac -q` green. **Step 5: Commit** `feat: add Mac audio, Apple speech and hotkey tap adapters`

### Task 8: Mac UI and wiring

**Files:** Create `src/sayso/ui/overlay.py`, `menubar.py`, `permissions.py`, `src/sayso/__main__.py`; Test `tests/test_permissions_model.py`, `tests/test_main_args.py`.

**Interfaces:**
- Produces: pure `PermissionStatus` data and `describe_permissions(statuses) -> list[PermissionRow]` (name, why, state, action label) in `permissions.py` (testable); `Overlay` (non-activating `NSPanel`, `canBecomeKeyWindow` false, ignores mouse, shows live text and result; implements `UiSink`); `MenuBarApp` (`rumps`: Ready, Listening, Working, Error; last heard text; Permissions; Settings with "Save test transcripts" toggle, "Delete saved transcripts" and a line showing what is stored; Open logs; Quit); `main(argv)` wires config, event log, controller, runner thread (queue + `tick()` every 50 ms), tap, audio, provider. `LSUIElement` app, no dock icon.
- Needs: Microphone, Speech Recognition, Input Monitoring; request each on first run, explain, open System Settings, say when a relaunch is needed, disable only the affected feature. Accessibility is Milestone 2.

- [ ] **Step 1: Failing tests:** `test_each_permission_row_explains_why`, `test_denied_permission_disables_only_its_feature`, `test_relaunch_note_shown_for_input_monitoring`, `test_main_rejects_unknown_arguments_with_exit_code_2`, `test_main_check_flag_imports_and_exits_zero_without_requesting_anything`.
- [ ] **Step 2-4:** Run (FAIL), implement, run (PASS, suite green). The overlay and menu bar are checked by hand in Task 9. **Step 5: Commit** `feat: add overlay, menu bar, permissions screen and app wiring`

### Task 9: Dev app bundle, owner checks and accuracy decision

**Files:** Create `packaging/SaySo.spec`, `packaging/build_dev_app.sh`, `docs/manual-checks/milestone-1.md`; Test `tests/test_packaging_files.py`.

- [ ] **Step 1: Failing test** `test_spec_sets_bundle_id_plist_keys_and_arch` (parses `SaySo.spec` text: stable bundle id `local.sayso.app`, `LSUIElement` true, both usage descriptions, `target_arch="arm64"`, `LSMinimumSystemVersion`) and `test_build_script_fails_if_bundle_contains_env_or_logs`.
- [ ] **Step 2-3:** Run (FAIL), write the spec and script (PyInstaller one-folder windowed `.app`; hidden imports for the PyObjC modules used). **Step 4:** PASS, suite green.
- [ ] **Step 5: Build and verify** `uv run pyinstaller packaging/SaySo.spec`, then `codesign --verify --deep --strict dist/SaySo.app` and `dist/SaySo.app/Contents/MacOS/SaySo --check`. Expected: signature ok, "imports ok". If macOS asks for permissions again after each rebuild, propose a local self-signed signing certificate to the owner (their decision).
- [ ] **Step 6: Manual checklist for the owner** in `docs/manual-checks/milestone-1.md`: grant each permission; 50 consecutive presses (count successes); first word not cut off; overlay never steals focus (front app unchanged); another key during the hold cancels; short tap only cancels; permissions denied shows the message; sleep during recording returns to Ready; no network still works (on-device); Claude Desktop quick-entry conflict check; run the ~30 phrases with "Save test transcripts" on, then `python -m sayso score evals/phrases.jsonl <transcripts file>`.
- [ ] **Step 7: Commit** `feat: add dev app bundle and Milestone 1 checks`

**Milestone 1 is done only when** the owner completes the checklist and accepts the accuracy. If not accepted, the owner chooses the next provider (local Whisper or Deepgram) behind the same interface, as a new plan. Quiet-speech failures are first checked against the logged peak level; a simple input gain is a possible fix, decided with the owner after the numbers exist.
