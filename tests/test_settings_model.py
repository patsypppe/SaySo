"""What the settings screen may change. Everything it sends is checked here."""

import json
from pathlib import Path

import pytest

from sayso.models import AppInfo
from sayso.storage.config import Config, Folder, load_config
from sayso.storage.history import HistoryStore, UsageMeter
from sayso.storage.lessons import Lesson, LessonStore
from sayso.storage.live import LiveConfig
from sayso.ui.settings_model import SettingsError, SettingsService, apply

NOTES = AppInfo("Notes", "com.apple.Notes")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
OWN = AppInfo("SaySo", "local.sayso.app")


def test_a_switch_a_choice_and_a_number() -> None:
    config = apply(Config(), {"type": "set", "key": "screen_reading", "value": False})
    config = apply(config, {"type": "set", "key": "listen_mode", "value": "hold"})
    config = apply(config, {"type": "set", "key": "max_recording_s", "value": 45})
    assert (config.screen_reading, config.listen_mode, config.max_recording_s) == (False, "hold", 45)


@pytest.mark.parametrize(
    "message",
    [
        None,
        [],
        {"type": "nonsense"},
        {"type": "set", "key": "agent_base_url", "value": "https://evil.example"},
        {"type": "set", "key": "hotkey", "value": "a"},
        {"type": "set", "key": "pause_s", "value": 0},
        {"type": "set", "key": "pause_s", "value": "2"},
        {"type": "set", "key": "pause_s", "value": True},
        {"type": "set", "key": "max_recording_s", "value": 5000},
        {"type": "set", "key": "screen_reading", "value": 1},
        {"type": "set", "key": "listen_mode", "value": "always"},
        {"type": "add_site", "name": "x", "url": "http://plain.example"},
        {"type": "add_site", "name": "", "url": "https://x.example"},
        {"type": "add_alias", "spoken": "", "app": "Notes"},
    ],
)
def test_anything_else_is_refused(message: object) -> None:
    with pytest.raises(SettingsError):
        apply(Config(), message)


def test_apps_websites_nicknames_and_folders() -> None:
    config = apply(Config(), {"type": "app", "bundle_id": NOTES.bundle_id, "allowed": False})
    assert config.blocked_apps == (NOTES.bundle_id,)
    config = apply(config, {"type": "app", "bundle_id": NOTES.bundle_id, "allowed": True})
    assert config.blocked_apps == ()
    config = apply(config, {"type": "add_site", "name": "Docs", "url": "https://docs.example"})
    assert config.sites[-1].names == ("Docs",)
    config = apply(config, {"type": "remove_site", "id": config.sites[-1].id})
    assert len(config.sites) == len(Config().sites)
    config = apply(config, {"type": "add_alias", "spoken": "code", "app": "Visual Studio Code"})
    assert config.aliases["code"] == "Visual Studio Code"
    config = apply(config, {"type": "remove_alias", "spoken": "code"})
    assert "code" not in config.aliases
    config = apply(Config(folders=(Folder("a", "/a"),)), {"type": "remove_folder", "name": "a"})
    assert config.folders == ()


def send(made: SettingsService, **message: object) -> dict[str, object]:
    return made.handle(json.dumps(message))


def service(
    tmp_path: Path,
    *,
    locked: str | None = None,
    picked: str | None = None,
    history: HistoryStore | None = None,
    lessons: LessonStore | None = None,
    usage: UsageMeter | None = None,
):
    live = LiveConfig(Config())
    changed: list[str] = []
    made = SettingsService(
        live,
        tmp_path / "config.json",
        apps=lambda: (NOTES, TERMINAL, OWN),
        permissions=lambda: [],
        pick_folder=lambda: picked,
        transcripts_on=lambda: False,
        set_transcripts=lambda on: changed.append(f"transcripts {on}"),
        delete_transcripts=lambda: changed.append("deleted"),
        open_logs=lambda: changed.append("logs"),
        request_permission=changed.append,
        on_change=lambda old, new: changed.append("changed"),
        locked=locked,
        model_ready=True,
        history=history,
        lessons=lessons,
        usage=usage,
    )
    return made, live, changed


def test_a_change_is_saved_and_used_at_once(tmp_path: Path) -> None:
    made, live, changed = service(tmp_path)
    state = made.handle(json.dumps({"type": "set", "key": "pause_s", "value": 2.5}))
    assert state["settings"]["pause_s"] == 2.5 == live.pause_s
    assert load_config(tmp_path / "config.json").config.pause_s == 2.5
    assert changed == ["changed"] and state["error"] == ""


def test_a_refused_change_says_why_and_changes_nothing(tmp_path: Path) -> None:
    made, live, changed = service(tmp_path)
    state = made.handle(json.dumps({"type": "set", "key": "pause_s", "value": 99}))
    assert state["error"] and live.current == Config() and changed == []
    assert not (tmp_path / "config.json").exists()


def test_junk_from_the_page_is_survived(tmp_path: Path) -> None:
    made, live, _ = service(tmp_path)
    assert made.handle("{not json")["error"] and live.current == Config()


def test_a_broken_settings_file_is_never_overwritten(tmp_path: Path) -> None:
    made, live, _ = service(tmp_path, locked="config.json: it is not valid JSON.")
    state = made.handle(json.dumps({"type": "set", "key": "pause_s", "value": 2}))
    assert state["locked"] and live.current == Config()
    assert not (tmp_path / "config.json").exists()


def test_a_picked_folder_is_added_with_its_name(tmp_path: Path) -> None:
    made, live, _ = service(tmp_path, picked="/Users/someone/My Projects")
    made.handle(json.dumps({"type": "add_folder"}))
    made.handle(json.dumps({"type": "add_folder"}))
    assert live.folders == (Folder("My Projects", "/Users/someone/My Projects"),)


def test_the_app_list_hides_sayso_and_locks_terminals(tmp_path: Path) -> None:
    made, _, _ = service(tmp_path)
    apps = {app["bundle_id"]: app for app in made.state()["apps"]}
    assert OWN.bundle_id not in apps
    assert apps[NOTES.bundle_id]["allowed"] and not apps[NOTES.bundle_id]["terminal"]
    assert apps[TERMINAL.bundle_id]["terminal"]


def test_actions_that_are_not_settings(tmp_path: Path) -> None:
    made, _, changed = service(tmp_path)
    for message in (
        {"type": "transcripts", "on": True},
        {"type": "delete_transcripts"},
        {"type": "open_logs"},
        {"type": "permission", "name": "microphone"},
        {"type": "ready"},
    ):
        assert made.handle(json.dumps(message))["error"] == ""
    assert changed == ["transcripts True", "deleted", "logs", "microphone"]


def test_the_state_never_holds_the_model_key_or_address(tmp_path: Path) -> None:
    made, live, _ = service(tmp_path)
    live.current = Config(agent_base_url="https://secret-host.example/v1", agent_model="m1")
    text = json.dumps(made.state())
    assert "secret-host" not in text and '"m1"' in text


def test_the_page_is_one_document_that_loads_nothing() -> None:
    from sayso.ui.settings_page import page_html, render_call

    html = page_html()
    assert "/*STYLE*/" not in html and "/*SCRIPT*/" not in html
    assert "default-src 'none'" in html
    assert "http://" not in html and "src=" not in html and "innerHTML" not in html
    assert render_call({"name": "</script>\u2028"}).isascii()


def test_the_history_page_gets_the_commands_and_token_totals(tmp_path: Path) -> None:
    meter = UsageMeter(tmp_path / "usage.json", lambda: "2026-12-04")
    meter.add(1800, 40)
    history = HistoryStore(tmp_path / "history.json", lambda: True)
    history.add("open notes", result="ok", steps=("open_app",), tokens=0)
    made, _, _ = service(tmp_path, history=history, usage=meter)
    state = send(made, type="ready")
    assert [entry["heard"] for entry in state["history"]] == ["open notes"]
    assert state["usage"]["today"] == {"input": 1800, "output": 40, "total": 1840, "requests": 1}
    assert set(state["usage"]) == {"today", "week", "all"}
    assert state["settings"]["keep_history"] is True
    state = send(made, type="clear_history")
    assert state["history"] == [] and state["usage"]["all"]["total"] == 1840


def test_without_a_store_the_history_page_is_empty(tmp_path: Path) -> None:
    made, _, _ = service(tmp_path)
    state = send(made, type="ready")
    assert state["history"] == [] and state["usage"]["all"]["total"] == 0


def taught(tmp_path: Path) -> LessonStore:
    store = LessonStore(tmp_path / "lessons.json", lambda: "2026-12-04")
    store.add(Lesson("cloud", "Claude", "app", "com.anthropic.claudefordesktop", "2026-12-04"))
    store.add(Lesson("nodes", "Notes", "app", "com.apple.Notes", "2026-12-04"))
    return store


def test_the_page_lists_lessons_and_can_remove_or_forget_them(tmp_path: Path) -> None:
    store = taught(tmp_path)
    made, _, _ = service(tmp_path, lessons=store)
    state = send(made, type="ready")
    assert state["lessons"] == [
        {"heard": "cloud", "meant": "Claude"},
        {"heard": "nodes", "meant": "Notes"},
    ]
    assert state["lessons_warning"] == "" and state["settings"]["learn_corrections"] is True
    state = send(made, type="remove_lesson", heard="cloud")
    assert state["lessons"] == [{"heard": "nodes", "meant": "Notes"}] and not state["error"]
    state = send(made, type="clear_lessons")
    assert state["lessons"] == [] and store.all() == ()


def test_learning_can_be_switched_off(tmp_path: Path) -> None:
    made, _, _ = service(tmp_path)
    state = send(made, type="set", key="learn_corrections", value=False)
    assert state["settings"]["learn_corrections"] is False and not state["error"]


@pytest.mark.parametrize("heard", [None, 7, "", "a\u0000b", "x" * 500])
def test_a_bad_remove_lesson_message_is_refused(tmp_path: Path, heard: object) -> None:
    store = taught(tmp_path)
    made, _, _ = service(tmp_path, lessons=store)
    state = send(made, type="remove_lesson", heard=heard)
    assert state["error"] and len(store.all()) == 2


def test_a_damaged_lessons_file_is_shown_and_only_forget_all_changes_it(tmp_path: Path) -> None:
    path = tmp_path / "lessons.json"
    path.write_text("not json")
    made, _, _ = service(tmp_path, lessons=LessonStore(path, lambda: "2026-12-04"))
    state = send(made, type="remove_lesson", heard="cloud")
    assert state["lessons_warning"] and state["error"] and path.read_text() == "not json"
    state = send(made, type="clear_lessons")
    assert state["lessons_warning"] == "" and not state["error"] and not path.exists()


def test_token_display_can_be_changed_from_the_page(tmp_path) -> None:
    from sayso.ui.settings_model import apply
    from sayso.storage.config import Config

    changed = apply(Config(), {"type": "set", "key": "token_display", "value": "off"})
    assert changed.token_display == "off"
    import pytest
    from sayso.ui.settings_model import SettingsError

    with pytest.raises(SettingsError):
        apply(Config(), {"type": "set", "key": "token_display", "value": "huge"})


def test_speak_results_can_be_switched_on_and_off() -> None:
    from dataclasses import replace

    from sayso.storage.config import Config
    from sayso.ui.settings_model import SWITCHES, _set

    assert "speak_results" in SWITCHES
    on = _set(Config(), {"key": "speak_results", "value": True})
    assert on.speak_results is True
    assert _set(on, {"key": "speak_results", "value": False}) == replace(on, speak_results=False)


def test_page_typing_can_be_switched_on_and_off_for_an_app() -> None:
    on = apply(Config(typing_apps=()), {"type": "typing_app", "bundle_id": "com.x.Doc", "allowed": True})
    assert on.typing_apps == ("com.x.Doc",)
    again = apply(on, {"type": "typing_app", "bundle_id": "com.x.Doc", "allowed": True})
    assert again.typing_apps == ("com.x.Doc",)  # never listed twice
    assert apply(again, {"type": "typing_app", "bundle_id": "com.x.Doc", "allowed": False}).typing_apps == ()


@pytest.mark.parametrize("allowed", [1, "yes", None])
def test_page_typing_needs_a_real_yes_or_no(allowed: object) -> None:
    with pytest.raises(SettingsError):
        apply(Config(), {"type": "typing_app", "bundle_id": "com.x.Doc", "allowed": allowed})


def test_the_app_list_says_which_apps_type_on_the_page(tmp_path: Path) -> None:
    made, _, _ = service(tmp_path)
    made.handle(json.dumps({"type": "typing_app", "bundle_id": NOTES.bundle_id, "allowed": True}))
    apps = {app["bundle_id"]: app for app in made.state()["apps"]}
    assert apps[NOTES.bundle_id]["page"] is True
    assert apps[TERMINAL.bundle_id]["page"] is False


def test_terminal_typing_and_code_phrases_are_switches_that_start_the_safe_way() -> None:
    from sayso.storage.config import Config
    from sayso.ui.settings_model import SWITCHES, _set

    assert "allow_terminal_typing" in SWITCHES and "code_mode" in SWITCHES
    assert Config().allow_terminal_typing is False and Config().code_mode is False
    on = _set(Config(), {"key": "allow_terminal_typing", "value": True})
    assert on.allow_terminal_typing is True
    assert _set(on, {"key": "allow_terminal_typing", "value": False}).allow_terminal_typing is False
