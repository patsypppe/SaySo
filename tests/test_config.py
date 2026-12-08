import json
import os
import tempfile
from pathlib import Path

import pytest

from sayso.storage.config import (
    Config,
    Site,
    default_config_path,
    load_config,
    save_config,
)


def write(tmp_path, text, encoding="utf-8"):
    path = tmp_path / "config.json"
    path.write_text(text, encoding=encoding)
    return path


def site(**changes):
    entry = {"id": "x", "names": ["x"], "url": "https://x.com", **changes}
    return json.dumps({"sites": [entry]})


def test_missing_file_creates_defaults(tmp_path):
    path = tmp_path / "SaySo" / "config.json"
    result = load_config(path)
    assert result.config == Config() and result.warning is None
    assert path.is_file()
    assert load_config(path) == result


def test_spec_defaults():
    c = Config()
    assert (c.hotkey, c.min_press_ms, c.audio_tail_ms, c.scroll_pixels) == (
        "right_option",
        250,
        150,
        500,
    )
    assert (c.agent_model, c.agent_effort, c.agent_max_tool_calls) == (
        "claude-haiku-5-5",
        "low",
        30,
    )
    assert (c.max_recording_s, c.speech_timeout_s, c.language) == (30, 2, "en-US")
    assert (c.agent_command_timeout_s, c.agent_request_timeout_s) == (120, 15)
    assert (c.app_front_timeout_s, c.app_quit_timeout_s) == (10, 5)
    assert dict(c.aliases) == {"chrome": "Google Chrome"}
    assert [(s.id, s.names, s.url) for s in c.sites] == [
        ("youtube", ("youtube",), "https://www.youtube.com"),
        ("gmail", ("gmail",), "https://mail.google.com"),
        ("github", ("github",), "https://github.com"),
    ]


def test_default_path():
    assert default_config_path().parts[-4:] == (
        "Library",
        "Application Support",
        "SaySo",
        "config.json",
    )


def test_config_cannot_be_changed_through_callers_objects():
    aliases = {"code": "Visual Studio Code"}
    config = Config(aliases=aliases)
    aliases["code"] = "Terminal"
    assert config.aliases["code"] == "Visual Studio Code"
    with pytest.raises(TypeError):
        config.aliases["code"] = "Terminal"


def test_save_then_load_round_trips_unicode(tmp_path):
    path = tmp_path / "config.json"
    changed = Config(
        scroll_pixels=250,
        aliases={"caf\u00e9 \U0001f600": "\u30e1\u30e2"},
        sites=(
            Site("news", ("the news", "\u65b0\u805e"), "https://example.com/a?b=c"),
        ),
    )
    save_config(changed, path)
    assert load_config(path).config == changed


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_partial_file_fills_defaults(tmp_path, encoding):
    path = write(tmp_path, '{"scroll_pixels": 100}', encoding)
    result = load_config(path)
    assert result.config == Config(scroll_pixels=100) and result.warning is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("{}", Config()),
        (
            '{"min_press_ms": 0, "audio_tail_ms": 0}',
            Config(min_press_ms=0, audio_tail_ms=0),
        ),
        ('{"speech_timeout_s": 3}', Config(speech_timeout_s=3.0)),
        ('{"aliases": {}, "sites": []}', Config(aliases={}, sites=())),
    ],
)
def test_unusual_but_valid_files(tmp_path, text, expected):
    result = load_config(write(tmp_path, text))
    assert result.config == expected and result.warning is None


def test_unknown_key_warns_and_keeps_other_values(tmp_path):
    path = write(tmp_path, '{"scroll_pixel": 100, "min_press_ms": 300}')
    result = load_config(path)
    assert result.config == Config(min_press_ms=300)
    assert "scroll_pixel" in result.warning


def test_huge_unknown_key_gives_short_warning(tmp_path):
    path = write(tmp_path, json.dumps({"k" * 10_000: 1}))
    assert len(load_config(path).warning) < 500


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   \n",
        "{not json",
        "[]",
        "null",
        '"text"',
        "42",
        '{"scroll_pixels": 1,}',
        "{'scroll_pixels': 1}",
        '{"scroll_pixels": 1} extra',
        '{"scroll_pixels": 1, "scroll_pixels": 2}',
        '{"scroll_pixels": "500"}',
        '{"scroll_pixels": -1}',
        '{"scroll_pixels": 0}',
        '{"scroll_pixels": true}',
        '{"scroll_pixels": 1.5}',
        '{"scroll_pixels": null}',
        '{"min_press_ms": -1}',
        '{"speech_timeout_s": "2"}',
        '{"speech_timeout_s": true}',
        '{"speech_timeout_s": NaN}',
        '{"speech_timeout_s": Infinity}',
        '{"speech_timeout_s": 1e400}',
        '{"speech_timeout_s": 0}',
        '{"speech_timeout_s": ' + "9" * 400 + "}",
        '{"speech_timeout_s": ' + "9" * 5000 + "}",
        '{"max_recording_s": 1e12}',
        '{"hotkey": ""}',
        '{"hotkey": "  "}',
        '{"hotkey": 5}',
        '{"language": null}',
        '{"hotkey": "\\ud800"}',
        '{"aliases": {"a": "\\udfff"}}',
        '{"aliases": []}',
        '{"aliases": {"a": 1}}',
        '{"aliases": {"": "Notes"}}',
        '{"aliases": {"a": " "}}',
        '{"sites": {}}',
        '{"sites": ["youtube"]}',
        '{"sites": [{}]}',
        site(url="http://x.com"),
        site(url="https://"),
        site(url="HTTP://x.com"),
        site(url="javascript:alert(1)"),
        site(url="file:///etc/passwd"),
        site(url="https://x.com/a b"),
        site(url="https://x.com\nhttp://y.com"),
        site(url="https://x.com\u0000"),
        site(url="https://[bad"),
        site(url="https://x.com:notaport"),
        site(url="https://user:secret@x.com"),
        site(url="https:///path"),
        site(url=None),
        site(names=[]),
        site(names="x"),
        site(names=[""]),
        site(names=[1]),
        site(id=""),
        site(id=3),
        site(extra=1),
        json.dumps(
            {"sites": [{"id": "x", "names": ["x"], "url": "https://x.com"}] * 2}
        ),
        "[" * 100_000,
        '{"scroll_pixels": 100, "junk": "' + "a" * 2_000_000 + '"}',
    ],
)
def test_damaged_file_gives_defaults_and_is_not_overwritten(tmp_path, text):
    path = write(tmp_path, text)
    result = load_config(path)
    assert result.config == Config() and result.warning
    assert path.read_text(encoding="utf-8") == text


def test_warning_does_not_repeat_file_values(tmp_path):
    path = write(tmp_path, site(url="https://user:hunter2@x.com"))
    assert "hunter2" not in load_config(path).warning


@pytest.mark.parametrize(
    "data", [b"\xff\xfe\x00", b"\x00\x01\x02", b'{"hotkey": "\xff"}']
)
def test_binary_or_non_utf8_file(tmp_path, data):
    path = tmp_path / "config.json"
    path.write_bytes(data)
    result = load_config(path)
    assert result.config == Config() and result.warning
    assert path.read_bytes() == data


def test_path_is_a_folder(tmp_path):
    result = load_config(tmp_path)
    assert result.config == Config() and result.warning


def test_path_is_a_pipe_does_not_hang(tmp_path):
    path = tmp_path / "config.json"
    os.mkfifo(path)
    result = load_config(path)
    assert result.config == Config() and result.warning


def test_broken_link_is_left_in_place(tmp_path):
    path = tmp_path / "config.json"
    path.symlink_to(tmp_path / "gone.json")
    result = load_config(path)
    assert result.config == Config() and result.warning
    assert path.is_symlink() and not (tmp_path / "gone.json").exists()


def test_save_through_a_link_keeps_the_link(tmp_path):
    real = tmp_path / "real.json"
    real.write_text("{}")
    link = tmp_path / "config.json"
    link.symlink_to(real)
    save_config(Config(scroll_pixels=9), link)
    assert link.is_symlink()
    assert load_config(real).config.scroll_pixels == 9


def test_unwritable_location_still_returns_defaults(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    result = load_config(blocker / "config.json")
    assert result.config == Config() and result.warning


def test_failed_save_keeps_old_file_and_leaves_no_temp_file(tmp_path):
    path = write(tmp_path, '{"scroll_pixels": 100}')
    with pytest.raises(ValueError):
        save_config(Config(speech_timeout_s=float("nan")), path)
    assert path.read_text() == '{"scroll_pixels": 100}'
    assert list(tmp_path.iterdir()) == [path]


def test_no_permission_to_create_still_returns_defaults(tmp_path, monkeypatch):
    # Simulated: real folder permissions are ignored when tests run as root.
    def refuse(**_):
        raise PermissionError

    monkeypatch.setattr(tempfile, "mkstemp", refuse)
    result = load_config(tmp_path / "config.json")
    assert result.config == Config()
    assert "could not create" in result.warning


@pytest.mark.parametrize(
    "changes",
    [
        {"min_press_ms": -5},
        {"language": ""},
        {"scroll_pixels": "500"},
        {"aliases": {"a": ""}},
        {"aliases": {"Chrome": "Google Chrome", "chrome ": "Safari"}},
        {"sites": (Site("x", ("x",), "http://x.com"),)},
    ],
)
def test_save_refuses_settings_that_load_would_reject(tmp_path, changes):
    path = write(tmp_path, '{"scroll_pixels": 100}')
    with pytest.raises(ValueError):
        save_config(Config(**changes), path)
    assert path.read_text() == '{"scroll_pixels": 100}'
    assert list(tmp_path.iterdir()) == [path]


def test_spaces_around_text_are_removed(tmp_path):
    text = json.dumps(
        {
            "language": "  de-DE \n",
            "aliases": {" chrome ": "\tGoogle Chrome\u00a0"},
            "sites": [{"id": " x ", "names": [" my site "], "url": "https://x.com"}],
        }
    )
    result = load_config(write(tmp_path, text))
    assert result.warning is None
    assert result.config.language == "de-DE"
    assert dict(result.config.aliases) == {"chrome": "Google Chrome"}
    assert result.config.sites == (Site("x", ("my site",), "https://x.com"),)


@pytest.mark.parametrize(
    "text",
    [
        "\u200b",
        "\u200d",
        "\ufeff",
        "\u200bchrome",
        "chr\u00adome",
        "chrome\u202e",
        "chr\nome",
        "chr\u0000ome",
    ],
)
def test_invisible_or_control_characters_are_rejected(tmp_path, text):
    path = write(tmp_path, json.dumps({"aliases": {text: "Google Chrome"}}))
    result = load_config(path)
    assert result.config == Config() and result.warning


@pytest.mark.parametrize("text", ["\u0645\u06cc\u200c\u0631\u0648\u0645", "caf\u00e9"])
def test_real_text_in_other_languages_is_accepted(tmp_path, text):
    path = write(tmp_path, json.dumps({"aliases": {text: "Notes"}}))
    assert dict(load_config(path).config.aliases) == {text: "Notes"}


@pytest.mark.parametrize(
    "aliases",
    [
        {"Chrome": "a", "chrome": "b"},
        {"chrome": "a", "chrome ": "b"},
        {"my  notes": "a", "my notes": "b"},
    ],
)
def test_aliases_that_differ_only_by_case_or_spaces_are_rejected(tmp_path, aliases):
    result = load_config(write(tmp_path, json.dumps({"aliases": aliases})))
    assert result.config == Config() and result.warning


def test_site_ids_that_differ_only_by_spaces_are_duplicates(tmp_path):
    entry = {"names": ["x"], "url": "https://x.com"}
    sites = [{"id": "x", **entry}, {"id": "x ", **entry}]
    result = load_config(write(tmp_path, json.dumps({"sites": sites})))
    assert result.config == Config() and result.warning


def test_token_display_values(tmp_path) -> None:
    assert Config().token_display == "menu_bar"
    path = tmp_path / "config.json"
    for value in ("off", "menu_bar", "menu_bar_and_panel"):
        path.write_text(json.dumps({"token_display": value}), encoding="utf-8")
        assert load_config(path).config.token_display == value
    path.write_text(json.dumps({"token_display": "huge"}), encoding="utf-8")
    assert "token_display" in (load_config(path).warning or "")


def test_speak_results_is_off_by_default_and_validated(tmp_path) -> None:
    assert Config().speak_results is False
    from sayso.storage.config import load_config

    path = tmp_path / "config.json"
    path.write_text('{"speak_results": true}', encoding="utf-8")
    assert load_config(path).config.speak_results is True
    path.write_text('{"speak_results": "yes"}', encoding="utf-8")
    assert load_config(path).config.speak_results is False  # a bad value falls back, with a warning


def test_the_page_typing_list_is_saved_and_loaded(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    save_config(Config(typing_apps=("com.x.Doc",)), path)
    assert load_config(path).config.typing_apps == ("com.x.Doc",)


def test_a_good_value_next_to_a_bad_one_is_kept(tmp_path):
    path = write(tmp_path, '{"min_press_ms": 300, "aliases": {"a": 1}}')
    result = load_config(path)
    assert result.config.min_press_ms == 300 and result.config.aliases == Config().aliases
    assert result.warning and "aliases" in result.warning
