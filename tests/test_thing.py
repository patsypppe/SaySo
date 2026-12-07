"""What the owner is working on, read from the front window (pure)."""

from sayso.brain.thing import thing_from, thing_line
from sayso.models import AppInfo, FrontDetails
from sayso.storage.config import Folder

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
FINDER = AppInfo("Finder", "com.apple.finder")
NOTES = AppInfo("Notes", "com.apple.Notes")
FOLDERS = (Folder("SaySo", "/Users/me/SaySo"),)


def read(app: AppInfo, title: str, **extra: object):
    return thing_from(app, FrontDetails(title, **extra), FOLDERS)  # type: ignore[arg-type]


def test_vs_code_title_gives_file_and_project() -> None:
    thing = read(CODE, "keys.py — SaySo")
    assert (thing.kind, thing.file, thing.project) == ("editor", "keys.py", "SaySo")


def test_dirty_marker_and_remote_suffix_are_removed() -> None:
    thing = read(CODE, "● keys.py — SaySo [SSH: box]")
    assert (thing.file, thing.project) == ("keys.py", "SaySo")


def test_settings_tab_gives_project_only() -> None:
    thing = read(CODE, "Settings — SaySo")
    assert (thing.file, thing.project) == ("", "SaySo")


def test_hyphen_separator_fallback() -> None:
    thing = read(CODE, "router.py - SaySo - Visual Studio Code")
    assert (thing.file, thing.project) == ("router.py", "SaySo")


def test_document_path_gives_name_and_saved_folder() -> None:
    thing = read(AppInfo("TextEdit", "com.apple.TextEdit"), "Untitled", document="/Users/me/SaySo/docs/a.md")
    assert thing.file == "a.md" and thing.folder == "SaySo"
    assert "/Users" not in thing_line(thing)


def test_browser_title_and_host_only() -> None:
    thing = read(CHROME, "Two Sum - LeetCode", controls=())
    assert thing.kind == "browser" and thing.title == "Two Sum - LeetCode"
    assert thing.site == ""


def test_finder_title_is_the_folder() -> None:
    thing = read(FINDER, "Downloads")
    assert thing.kind == "finder" and thing.title == "Downloads"


def test_key_file_window_is_secret() -> None:
    assert read(CODE, ".env — SaySo").secret
    assert read(CODE, "id_rsa — SaySo").secret
    assert not read(CODE, "keys.py — SaySo").secret


def test_unknown_app_keeps_the_title() -> None:
    thing = read(NOTES, "Groceries")
    assert (thing.kind, thing.title, thing.file) == ("other", "Groceries", "")


def test_no_window_is_an_empty_thing() -> None:
    thing = thing_from(None, None, FOLDERS)
    assert thing.app == "" and thing_line(thing) == ""


def test_the_line_names_the_app_file_and_project() -> None:
    line = thing_line(read(CODE, "keys.py — SaySo"))
    assert line == "Visual Studio Code (keys.py, SaySo)"
