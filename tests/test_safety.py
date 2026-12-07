"""Section 7 of the spec: every rule has a blocked and an allowed case."""

from pathlib import Path

import pytest

from sayso.models import AppInfo, FocusedField
from sayso.safety import (
    TERMINAL_IDS,
    field_block_reason,
    keys_block_reason,
    quit_block_reason,
    sanitize_text,
    typing_block_reason,
    url_block_reason,
)

CHROME = AppInfo("Google Chrome", "com.google.Chrome", "/Applications/Google Chrome.app")
TEXT = FocusedField("AXTextArea", "", True)


@pytest.mark.parametrize(
    "app",
    [
        AppInfo("Finder", "com.apple.finder"),
        AppInfo("SaySo", "local.sayso.app"),
        AppInfo("Dock", "com.apple.dock"),
        AppInfo("Helper", "com.apple.helper", "/System/Library/CoreServices/Helper.app"),
    ],
)
def test_never_quit_finder_sayso_or_system_process(app: AppInfo) -> None:
    assert quit_block_reason(app)


def test_ordinary_and_system_applications_apps_may_quit() -> None:
    notes = AppInfo("Notes", "com.apple.Notes", "/System/Applications/Notes.app")
    assert quit_block_reason(CHROME) is None
    assert quit_block_reason(notes) is None


@pytest.mark.parametrize("bundle_id", sorted(TERMINAL_IDS))
def test_keys_blocked_into_each_terminal(bundle_id: str) -> None:
    terminal = AppInfo("T", bundle_id)
    assert keys_block_reason(terminal, bundle_id)
    assert typing_block_reason(terminal, bundle_id, False)


def test_terminal_list_covers_terminal_and_script_editor() -> None:
    assert {"com.apple.Terminal", "com.apple.ScriptEditor2"} <= TERMINAL_IDS


def test_keys_blocked_when_front_app_changed_or_unknown() -> None:
    assert keys_block_reason(CHROME, "com.apple.Safari")
    assert keys_block_reason(None, "com.google.Chrome")
    assert keys_block_reason(CHROME, None)
    assert keys_block_reason(CHROME, "com.google.Chrome") is None


def test_typing_blocked_during_secure_input() -> None:
    assert typing_block_reason(CHROME, CHROME.bundle_id, True)
    assert typing_block_reason(CHROME, CHROME.bundle_id, False) is None


def test_secure_field_blocked() -> None:
    assert field_block_reason(FocusedField("AXTextField", "AXSecureTextField", True))


@pytest.mark.parametrize(
    "field",
    [
        None,
        FocusedField("AXButton", "", True),
        FocusedField("", "", True),
        FocusedField("AXTextField", "", False),
    ],
)
def test_unknown_or_read_only_field_blocked(field: FocusedField | None) -> None:
    assert field_block_reason(field)


@pytest.mark.parametrize("role", ["AXTextField", "AXTextArea", "AXComboBox"])
def test_text_field_allowed(role: str) -> None:
    assert field_block_reason(FocusedField(role, "", True)) is None


def test_field_handle_is_not_compared_or_shown() -> None:
    assert FocusedField("AXTextArea", "", True, handle=object()) == TEXT
    assert "SECRET" not in repr(FocusedField("AXTextArea", "", True, handle="SECRET"))


@pytest.mark.parametrize(
    "url",
    [
        "http://x.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://",
        "https://user:pw@host.com",
        "https://a b.com",
        "https://x.com/\n",
        "https://x.com:abc",
    ],
)
def test_unsafe_urls_blocked(url: str) -> None:
    assert url_block_reason(url)


def test_https_url_allowed() -> None:
    assert url_block_reason("https://www.google.com/search?q=a+b") is None


def test_sanitize() -> None:
    assert sanitize_text("a\r\nb\u2028c\u2029d\x00e\u202ef") == "a b c def"
    assert sanitize_text("one\ntwo\rthree\x0bfour\x85five") == "one two three four five"
    assert sanitize_text("x\ty") == "x y"


def test_sanitize_cuts_to_the_limit() -> None:
    assert len(sanitize_text("a" * 2001)) == 2000


def test_sanitize_keeps_emoji_joiners() -> None:
    family = "\U0001f468\u200d\U0001f469"
    assert sanitize_text(family) == family


def test_no_shell_or_applescript_anywhere_in_the_package() -> None:
    banned = (
        "subprocess", "os.system", "os.popen", "NSAppleScript", "NSTask", "osascript",
        "eval(", "exec(",
    )  # fmt: skip
    for source in (Path(__file__).parents[1] / "src" / "sayso").rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert [word for word in banned if word in text] == [], source.name


import pytest as _pytest

from sayso.models import AppInfo as _AppInfo
from sayso.safety import key_file_reason, would_run_reason


@_pytest.mark.parametrize(
    "name",
    [".env", ".env.local", "server.pem", "id_rsa", "id_ed25519.pub", "creds.p12", "x.key",
     "vault.kdbx", ".netrc", ".npmrc", ".pypirc", "credentials.json", "secrets.yaml", "ID_RSA"],
)
def test_key_files_refused(name: str) -> None:
    assert key_file_reason(name)


@_pytest.mark.parametrize("name", ["keys.py", "environment.md", "README.md", "monkey.txt", "env.py"])
def test_ordinary_files_are_not_key_files(name: str) -> None:
    assert key_file_reason(name) is None


@_pytest.mark.parametrize("name", ["run.sh", "setup.command", "x.PY", "tool.app", "a.jar", "x.pkg", "x.webloc"])
def test_runnable_extensions_refused_without_an_app(name: str) -> None:
    assert would_run_reason(name, False, None)


def test_executable_refused_without_an_app() -> None:
    assert would_run_reason("noext", True, None)
    assert would_run_reason("notes.txt", False, None) is None


def test_runner_default_apps_refused() -> None:
    launcher = _AppInfo("Python Launcher", "org.python.PythonLauncher")
    assert would_run_reason("notes.txt", False, launcher)
    assert would_run_reason("notes.txt", False, _AppInfo("TextEdit", "com.apple.TextEdit")) is None
