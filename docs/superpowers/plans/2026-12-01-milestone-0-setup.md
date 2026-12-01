# SaySo Milestone 0 (Setup) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested project skeleton with data models, config loading, and speech, clock and action interfaces with fakes.

**Architecture:** A `src/sayso` package with no macOS dependencies yet. Real Mac behavior sits behind interfaces, so tests use fakes and the core also runs on Linux.

**Tech Stack:** Python 3.12, `uv` (build backend `uv_build`), `pytest`, `pytest-cov`.

**Spec:** `SaySo v1 Technical Spec.md` (sections 0, 5, 8, 9, 10, 11, 13)

## Global Constraints

- The `SaySo` folder is the project root with its own Git repository. Its parent home directory is also a Git repo: run every `git` command from the project root, and only after Task 1's `git init`.
- `requires-python = ">=3.12,<3.13"`. Versions pinned in `uv.lock`.
- No runtime dependencies in this milestone. Dev group only: `pytest`, `pytest-cov`.
- Tests never open or quit apps, press keys or call paid APIs.
- No API keys in code, tests, fixtures, logs or commits.
- `models.py` and every module in this milestone MUST import and run on Linux.
- Immutable data: frozen dataclasses; update by creating new objects.
- Commit messages `<type>: <description>`, no attribution lines. Never push.
- Create only the folders this milestone fills. No `brain/` or `ui/` yet.

## Review Focus

1. Config key misspelled (`scroll_pixel`): warn naming it, keep the other values (Task 3).
2. Valid JSON with a bad value (string, negative, `true`, `NaN`, `http://` site): all defaults, warning, file untouched (Task 3).
3. Config unreadable (not UTF-8, or the path is a folder): defaults and warning, no crash (Task 3).
4. Replay file with a bad line: `ValueError` naming the line number (Task 4).
5. Caller changes its dict after building an `Action`: the `Action` does not change (Task 2).

---

### Task 1: Project setup

**Files:**
- Create: `.gitignore`, `.python-version`, `pyproject.toml`, `uv.lock`, `README.md`, `THIRD_PARTY_NOTICES.md`, `src/sayso/__init__.py`, `tests/__init__.py`
- Test: `tests/test_package.py`

**Interfaces:**
- Produces: package `sayso` with `__version__: str = "0.1.0"`; `uv run pytest` as the test command.

- [ ] **Step 1:** In the project root run `git init -b main`. Verify `git rev-parse --show-toplevel` prints the `SaySo` folder.
- [ ] **Step 2:** Write `.gitignore` covering: `.env`, `.env.*`, `*.log`, `logs/`, `events.jsonl`, `build/`, `dist/`, `*.dmg`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.coverage`, `.DS_Store`. `packaging/SaySo.spec` must not be ignored later.
- [ ] **Step 3:** Write `pyproject.toml` (name `sayso`, version `0.1.0`, `uv_build` backend, pytest `testpaths = ["tests"]` and `pythonpath = ["."]`) and `.python-version` containing `3.12`. Check the `uv_build` settings against current uv docs or `uv init --package` output in a scratch folder.
- [ ] **Step 4:** Write the failing test:

```python
import sayso

def test_package_has_version():
    assert sayso.__version__ == "0.1.0"
```

- [ ] **Step 5:** Run `uv add --dev pytest pytest-cov`, then `uv run pytest -v`. Expected: FAIL (no `__version__` or no package).
- [ ] **Step 6:** Add `__version__` to `src/sayso/__init__.py`. Run `uv run pytest -v`. Expected: 1 passed.
- [ ] **Step 7:** `README.md`: what SaySo is, `uv sync`, `uv run pytest`, link to the spec. `THIRD_PARTY_NOTICES.md`: state that no third-party code is reused yet.
- [ ] **Step 8:** Commit everything, including both spec files and this plan: `chore: set up project`.

### Task 2: Data models

**Files:**
- Create: `src/sayso/models.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Produces:
  - `ActionName(StrEnum)`: `OPEN_APP, SWITCH_APP, QUIT_APP, OPEN_SITE, SEARCH_GOOGLE, NEW_TAB, NEXT_TAB, PREVIOUS_TAB, SELECT_TAB, LAST_TAB, CLOSE_TAB, REOPEN_TAB, SCROLL, TYPE_TEXT`; each value is the lowercase name.
  - `Action(name: ActionName, args: Mapping[str, str] = {})`, args copied and read-only; non-`str` key or value raises `TypeError`.
  - `RouteResult(status: RouteStatus, actions: tuple[Action, ...] = (), reason: str = "")`, `RouteStatus = Literal["matched", "no_match", "ambiguous", "unsupported"]`.
  - `ActionResult(status: ActionStatus, reason: str = "")`, `ActionStatus = Literal["verified", "sent_unconfirmed", "blocked", "failed", "cancelled"]`.
  - `AppInfo(name: str, bundle_id: str, path: str | None = None)`.
  - All dataclasses frozen.

- [ ] **Step 1:** Write the failing tests:

```python
import dataclasses
import pytest
from sayso.models import Action, ActionName, ActionResult, RouteResult

def test_action_names_match_spec():
    assert {n.value for n in ActionName} == {
        "open_app", "switch_app", "quit_app", "open_site", "search_google",
        "new_tab", "next_tab", "previous_tab", "select_tab", "last_tab",
        "close_tab", "reopen_tab", "scroll", "type_text"}

def test_action_ignores_later_changes_to_callers_dict():
    args = {"direction": "up"}
    action = Action(ActionName.SCROLL, args)
    args["direction"] = "down"
    assert action.args["direction"] == "up"

def test_action_args_are_read_only():
    action = Action(ActionName.SCROLL, {"direction": "up"})
    with pytest.raises(TypeError):
        action.args["direction"] = "down"
    with pytest.raises(dataclasses.FrozenInstanceError):
        action.name = ActionName.NEW_TAB

def test_action_rejects_non_string_args():
    with pytest.raises(TypeError):
        Action(ActionName.SELECT_TAB, {"index": 3})

def test_matched_needs_actions_and_others_have_none():
    action = Action(ActionName.NEW_TAB)
    assert RouteResult("matched", [action]).actions == (action,)
    with pytest.raises(ValueError):
        RouteResult("matched")
    with pytest.raises(ValueError):
        RouteResult("no_match", (action,))

@pytest.mark.parametrize("cls", [RouteResult, ActionResult])
def test_unknown_status_rejected(cls):
    with pytest.raises(ValueError):
        cls("done")
```

- [ ] **Step 2:** Run `uv run pytest tests/test_models.py -v`. Expected: FAIL (import error).
- [ ] **Step 3:** Implement the interfaces in `models.py`; validate in `__post_init__` (`MappingProxyType` over a copy).
- [ ] **Step 4:** Run the same command. Expected: all pass.
- [ ] **Step 5:** Commit: `feat: add data models`.

### Task 3: Config

**Files:**
- Create: `src/sayso/storage/__init__.py`, `src/sayso/storage/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `Site(id: str, names: tuple[str, ...], url: str)`, frozen.
  - `Config`, frozen, every field defaulted:

| Field | Default |
| --- | --- |
| `hotkey` | `"right_option"` |
| `min_press_ms` | `250` |
| `audio_tail_ms` | `150` |
| `max_recording_s` | `30.0` |
| `speech_timeout_s` | `2.0` |
| `agent_model` | `"claude-haiku-5-5"` |
| `agent_effort` | `"low"` |
| `agent_max_tool_calls` | `15` |
| `agent_command_timeout_s` | `60.0` |
| `agent_request_timeout_s` | `15.0` |
| `language` | `"en-US"` |
| `aliases` (read-only mapping) | `{"chrome": "Google Chrome"}` |
| `sites` (tuple of `Site`) | `youtube` → `https://www.youtube.com`, `gmail` → `https://mail.google.com`, `github` → `https://github.com`; each `names` is `(id,)` |
| `scroll_pixels` | `500` |
| `app_front_timeout_s` | `10.0` |
| `app_quit_timeout_s` | `5.0` |

  - `LoadResult(config: Config, warning: str | None = None)`, frozen.
  - `default_config_path() -> Path`: `~/Library/Application Support/SaySo/config.json`.
  - `load_config(path: Path) -> LoadResult`: never raises for file problems.
  - `save_config(config: Config, path: Path) -> None`: creates parent folders; atomic (temp file, then `os.replace`).

Rules for `load_config`: missing file → write defaults, no warning (if writing fails, defaults with a warning). Missing keys → their defaults. Unknown keys → ignored, warning names them. Any unreadable file, bad JSON, non-object, or bad value → **all** defaults, warning, file untouched. Bad value means: wrong type; `bool` where a number is expected; non-finite or non-positive number (`min_press_ms` and `audio_tail_ms` may be 0); empty string; a site without names or with a non-`https://` URL; duplicate site id.

- [ ] **Step 1:** Write the failing tests:

```python
import json
import pytest
from sayso.storage.config import Config, load_config, save_config

def test_missing_file_creates_defaults(tmp_path):
    path = tmp_path / "SaySo" / "config.json"
    result = load_config(path)
    assert result.config == Config() and result.warning is None
    assert load_config(path).config == Config()

def test_spec_defaults():
    c = Config()
    assert (c.hotkey, c.min_press_ms, c.audio_tail_ms, c.scroll_pixels) == ("right_option", 250, 150, 500)
    assert (c.agent_model, c.agent_effort, c.agent_max_tool_calls) == ("claude-haiku-5-5", "low", 15)
    assert [s.id for s in c.sites] == ["youtube", "gmail", "github"]

def test_save_then_load_round_trips(tmp_path):
    path = tmp_path / "config.json"
    changed = Config(scroll_pixels=250, aliases={"code": "Visual Studio Code"})
    save_config(changed, path)
    assert load_config(path).config == changed

def test_partial_file_fills_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"scroll_pixels": 100}')
    assert load_config(path).config == Config(scroll_pixels=100)

def test_unknown_key_warns_and_keeps_other_values(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"scroll_pixel": 100, "min_press_ms": 300}')
    result = load_config(path)
    assert result.config == Config(min_press_ms=300)
    assert "scroll_pixel" in result.warning

@pytest.mark.parametrize("text", [
    "{not json", "[]",
    '{"scroll_pixels": "500"}', '{"scroll_pixels": -1}', '{"scroll_pixels": true}',
    '{"speech_timeout_s": NaN}', '{"speech_timeout_s": Infinity}', '{"hotkey": ""}',
    '{"sites": [{"id": "x", "names": ["x"], "url": "http://x.com"}]}',
    '{"sites": [{"id": "x", "names": [], "url": "https://x.com"}]}',
    json.dumps({"sites": [{"id": "x", "names": ["x"], "url": "https://x.com"}] * 2}),
    '{"min_press_ms": 300, "aliases": {"a": 1}}',
])
def test_damaged_file_gives_defaults_and_is_not_overwritten(tmp_path, text):
    path = tmp_path / "config.json"
    path.write_text(text)
    result = load_config(path)
    assert result.config == Config() and result.warning
    assert path.read_text() == text

def test_non_utf8_file(tmp_path):
    path = tmp_path / "config.json"
    path.write_bytes(b"\xff\xfe\x00")
    result = load_config(path)
    assert result.config == Config() and result.warning
    assert path.read_bytes() == b"\xff\xfe\x00"

def test_path_is_a_folder(tmp_path):
    result = load_config(tmp_path)
    assert result.config == Config() and result.warning

def test_unwritable_location_still_returns_defaults(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    result = load_config(blocker / "config.json")
    assert result.config == Config() and result.warning
```

- [ ] **Step 2:** Run `uv run pytest tests/test_config.py -v`. Expected: FAIL (import error).
- [ ] **Step 3:** Implement the interfaces in `config.py` using only the standard library. Drive validation from one table of field name → validator.
- [ ] **Step 4:** Run the same command. Expected: all pass.
- [ ] **Step 5:** Commit: `feat: add config loading and saving`.

### Task 4: Clock, speech interface and fake provider

**Files:**
- Create: `src/sayso/clock.py`, `src/sayso/voice/__init__.py`, `src/sayso/voice/stt_base.py`, `src/sayso/voice/stt_fake.py`, `tests/fakes.py`
- Test: `tests/test_stt_fake.py`

**Interfaces:**
- Produces:
  - `clock.py`: `Clock(Protocol)` with `monotonic() -> float` and `sleep(seconds: float) -> None`; `SystemClock` implements it.
  - `stt_base.py`: `InterimCallback = Callable[[str, str], None]` (request_id, text); `SpeechError(Exception)`; `SpeechTimeout(SpeechError)`; `SpeechProvider(Protocol)` with attribute `on_interim: InterimCallback | None` and `start(request_id: str) -> None`, `send(chunk: bytes) -> None`, `finish() -> str`, `abort() -> None`.
  - `stt_fake.py`: `SpeechEvent(t: float, type: Literal["interim", "final"], text: str)`, frozen; `load_events(path: Path) -> tuple[SpeechEvent, ...]`; `FakeSpeechProvider(events: Sequence[SpeechEvent], clock: Clock, on_interim: InterimCallback | None = None)` with `chunks: tuple[bytes, ...]`.
  - `tests/fakes.py`: `FakeClock(start: float = 0.0)`; `sleep` advances time at once, negative raises `ValueError`.

Replay file: one JSON object per line, `{"t": 0.2, "type": "interim", "text": "open"}`; `t` is seconds from `finish()`, non-negative and non-decreasing; blank lines ignored. `finish()` waits on the clock to each event's time, reports interims, and returns the first final text. No final → `SpeechTimeout`. `send`/`finish` before `start` or after `abort` → `SpeechError`. A new `start` resets.

- [ ] **Step 1:** Write the failing tests:

```python
import pytest
from sayso.voice.stt_base import SpeechError, SpeechTimeout
from sayso.voice.stt_fake import FakeSpeechProvider, SpeechEvent, load_events
from tests.fakes import FakeClock

EVENTS = (SpeechEvent(0.2, "interim", "open"), SpeechEvent(0.9, "final", "open notes"))

def test_replays_with_timing_and_request_id():
    clock, seen = FakeClock(), []
    stt = FakeSpeechProvider(EVENTS, clock, lambda rid, text: seen.append((rid, text, clock.monotonic())))
    stt.start("r1")
    stt.send(b"ab")
    assert stt.finish() == "open notes"
    assert seen == [("r1", "open", pytest.approx(0.2))]
    assert clock.monotonic() == pytest.approx(0.9)
    assert stt.chunks == (b"ab",)

def test_no_final_times_out():
    stt = FakeSpeechProvider(EVENTS[:1], FakeClock())
    stt.start("r1")
    with pytest.raises(SpeechTimeout):
        stt.finish()

@pytest.mark.parametrize("abort_first", [False, True])
def test_use_without_active_request_fails(abort_first):
    stt = FakeSpeechProvider(EVENTS, FakeClock())
    if abort_first:
        stt.start("r1")
        stt.abort()
    with pytest.raises(SpeechError):
        stt.finish()
    with pytest.raises(SpeechError):
        stt.send(b"a")

def test_load_events(tmp_path):
    path = tmp_path / "e.jsonl"
    path.write_text('{"t":0.2,"type":"interim","text":"open"}\n\n{"t":0.9,"type":"final","text":"open notes"}\n')
    assert load_events(path) == EVENTS

@pytest.mark.parametrize("bad", [
    "nope", '{"t":1,"type":"final"}', '{"t":-1,"type":"final","text":""}',
    '{"t":"1","type":"final","text":""}', '{"t":1,"type":"other","text":""}',
    '{"t":0.1,"type":"final","text":""}',
])
def test_load_events_names_bad_line(tmp_path, bad):
    path = tmp_path / "e.jsonl"
    path.write_text('{"t":0.5,"type":"interim","text":"a"}\n' + bad + "\n")
    with pytest.raises(ValueError, match="line 2"):
        load_events(path)

def test_fake_clock_rejects_negative_sleep():
    with pytest.raises(ValueError):
        FakeClock().sleep(-1)
```

- [ ] **Step 2:** Run `uv run pytest tests/test_stt_fake.py -v`. Expected: FAIL (import error).
- [ ] **Step 3:** Implement the interfaces in the five files.
- [ ] **Step 4:** Run the same command. Expected: all pass.
- [ ] **Step 5:** Commit: `feat: add speech and clock interfaces with fakes`.

### Task 5: Action interface, Linux check and report

**Files:**
- Create: `src/sayso/actions/__init__.py`, `src/sayso/actions/backend_base.py`
- Modify: `tests/fakes.py`, `README.md`
- Test: `tests/test_backend_fake.py`, `tests/test_portability.py`

**Interfaces:**
- Consumes: `Action`, `ActionResult`, `AppInfo` from `sayso.models`.
- Produces:
  - `ActionBackend(Protocol)`: `front_app() -> AppInfo | None`, `perform(action: Action) -> ActionResult`.
  - `tests/fakes.py`: `FakeBackend(front: AppInfo | None = None, results: Sequence[ActionResult] = ())` with `performed: tuple[Action, ...]`; returns queued results in order, then `ActionResult("verified")`.

- [ ] **Step 1:** Write the failing tests:

```python
# tests/test_backend_fake.py
from sayso.models import Action, ActionName, ActionResult, AppInfo
from tests.fakes import FakeBackend

def test_records_actions_and_returns_queued_results():
    notes = AppInfo("Notes", "com.apple.Notes")
    backend = FakeBackend(front=notes, results=[ActionResult("failed", "x")])
    action = Action(ActionName.NEW_TAB)
    assert backend.front_app() == notes
    assert backend.perform(action) == ActionResult("failed", "x")
    assert backend.perform(action) == ActionResult("verified")
    assert backend.performed == (action, action)
```

```python
# tests/test_portability.py
import subprocess
import sys

SCRIPT = """
import importlib, pkgutil, sys
BLOCKED = {"objc", "AppKit", "Foundation", "Quartz", "ApplicationServices",
           "AVFoundation", "Speech", "rumps", "PyObjCTools"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
import sayso
for m in pkgutil.walk_packages(sayso.__path__, "sayso."):
    importlib.import_module(m.name)
    print(m.name)
"""

def test_every_module_imports_without_macos_libraries():
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "sayso.actions.backend_base" in done.stdout.split()
```

Later milestones narrow the import list to the four core modules and their imports.

- [ ] **Step 2:** Run `uv run pytest tests/test_backend_fake.py tests/test_portability.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `ActionBackend` and `FakeBackend`. Run the same command. Expected: all pass.
- [ ] **Step 4:** Run `uv run pytest --cov=sayso --cov-report=term-missing`. Expected: all pass, coverage at least 80%.
- [ ] **Step 5:** Commit: `feat: add action backend interface and portability test`.
- [ ] **Step 6:** Clean checkout: clone into a new scratch folder, then `uv sync --locked && uv run pytest`. Expected: all pass.
- [ ] **Step 7:** Linux run (needs Docker running):

```bash
docker run --rm -v "$PWD:/src:ro" ghcr.io/astral-sh/uv:python3.12-bookworm-slim \
  sh -c 'cp -r /src /tmp/app && cd /tmp/app && rm -rf .venv && uv sync --locked && uv run pytest -q'
```

Expected: all pass. If Docker or the image is unavailable, report it as not tested.

- [ ] **Step 8:** Write the milestone report required by spec section 0, item 8. No Mac features exist yet, so there are no manual Mac checks. Stop for the owner.
