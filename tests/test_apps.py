import plistlib
import threading
from pathlib import Path

import pytest

from sayso.brain.apps import AppCache, find_apps, merge_apps, normalize_name, scan_apps
from sayso.models import AppInfo

CHROME = AppInfo("Google Chrome", "com.google.Chrome", "/Applications/Google Chrome.app")


def make_app(folder: Path, name: str, bundle_id: str | None) -> Path:
    contents = folder / f"{name}.app" / "Contents"
    contents.mkdir(parents=True)
    data = {} if bundle_id is None else {"CFBundleIdentifier": bundle_id}
    (contents / "Info.plist").write_bytes(plistlib.dumps(data))
    return contents.parent


def test_scan_reads_name_and_bundle_id(tmp_path: Path) -> None:
    bundle = make_app(tmp_path, "Google Chrome", "com.google.Chrome")
    assert scan_apps([tmp_path]) == (AppInfo("Google Chrome", "com.google.Chrome", str(bundle)),)


def test_scan_skips_bundle_with_broken_plist_and_keeps_others(tmp_path: Path) -> None:
    make_app(tmp_path, "Good", "x.good")
    make_app(tmp_path, "NoId", None)
    make_app(tmp_path, "Broken", "x.broken")
    (tmp_path / "Broken.app" / "Contents" / "Info.plist").write_bytes(b"not a plist")
    (tmp_path / "Empty.app").mkdir()
    listed = make_app(tmp_path, "ListPlist", "x.list")
    (listed / "Contents" / "Info.plist").write_bytes(plistlib.dumps(["a"]))
    apps = scan_apps([tmp_path / "missing", tmp_path])
    assert [app.name for app in apps] == ["Good"]


def test_scan_keeps_the_first_of_two_bundles_with_one_id(tmp_path: Path) -> None:
    make_app(tmp_path / "a", "First", "x.same")
    make_app(tmp_path / "b", "Second", "x.same")
    assert [app.name for app in scan_apps([tmp_path / "a", tmp_path / "b"])] == ["First"]


def test_normalize_ignores_case_spaces_and_invisible_marks() -> None:
    assert normalize_name("\u200eWhatsApp ") == "whatsapp"
    assert normalize_name("  Google   Chrome.app") == "google chrome"


def test_find_by_exact_name_and_alias() -> None:
    aliases = {"chrome": "Google Chrome"}
    assert find_apps("google chrome", [CHROME], {}) == (CHROME,)
    assert find_apps("Chrome", [CHROME], aliases) == (CHROME,)


def test_find_never_matches_part_of_a_name() -> None:
    assert find_apps("goog", [CHROME], {}) == ()
    assert find_apps("google", [CHROME], {}) == ()
    assert find_apps("", [CHROME], {}) == ()


def test_two_apps_with_one_name_return_both() -> None:
    one, two = AppInfo("Notes", "a.notes"), AppInfo("notes", "b.notes")
    assert find_apps("notes", [one, two, one], {}) == (one, two)


def test_merge_dedupes_by_bundle_id_and_does_not_mutate_inputs() -> None:
    running = [AppInfo("Google Chrome", "com.google.Chrome"), AppInfo("Finder", "com.apple.finder")]
    installed = [CHROME]
    merged = merge_apps(installed, running)
    assert merged == (CHROME, running[1])
    assert installed == [CHROME] and len(running) == 2


def test_merge_keeps_a_different_running_name_as_a_second_name() -> None:
    installed = [AppInfo("Visual Studio Code", "com.microsoft.VSCode")]
    running = [AppInfo("Code", "com.microsoft.VSCode")]
    merged = merge_apps(installed, running)
    assert find_apps("code", merged, {}) != ()
    assert find_apps("visual studio code", merged, {}) != ()


def test_cache_holds_the_last_scan_until_refreshed() -> None:
    scans = [(CHROME,), ()]
    cache = AppCache(lambda: scans.pop(0))
    assert cache.apps == (CHROME,) and cache.apps == (CHROME,)
    cache.refresh()
    assert cache.apps == ()


def test_cache_keeps_the_old_list_when_a_refresh_fails() -> None:
    def scan() -> tuple[AppInfo, ...]:
        if scan.calls:
            raise OSError("gone")
        scan.calls += 1
        return (CHROME,)

    scan.calls = 0
    cache = AppCache(scan)
    cache.refresh()
    assert cache.apps == (CHROME,)


def test_cache_refreshes_in_the_background_and_stops() -> None:
    refreshed = threading.Event()
    seen: list[int] = []

    def scan() -> tuple[AppInfo, ...]:
        seen.append(1)
        if len(seen) > 1:
            refreshed.set()
        return ()

    cache = AppCache(scan)
    cache.start_refreshing(0.01)
    assert refreshed.wait(2)
    cache.stop()


@pytest.mark.parametrize(
    "plist",
    [
        b'<?xml version="1.0" encoding="nope"?><plist version="1.0"><dict/></plist>',
        b"<plist><key>a</key></plist>",
    ],
    ids=["unknown-encoding", "key-outside-dict"],
)
def test_scan_survives_plists_that_raise_unusual_errors(tmp_path: Path, plist: bytes) -> None:
    make_app(tmp_path, "Good", "x.good")
    bad = make_app(tmp_path, "Bad", "x.bad")
    (bad / "Contents" / "Info.plist").write_bytes(plist)
    assert [app.name for app in scan_apps([tmp_path])] == ["Good"]


def test_cache_survives_any_error_from_a_refresh() -> None:
    results = [(CHROME,)]
    cache = AppCache(lambda: results.pop(0))
    cache.refresh()  # the list is empty now, so pop raises IndexError
    assert cache.apps == (CHROME,)


def test_vs_code_finds_visual_studio_code() -> None:
    from sayso.brain.apps import find_apps
    from sayso.models import AppInfo

    code = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
    apps = (code, AppInfo("Notes", "com.apple.Notes"))
    for spoken in ("VS Code", "vscode", "visual studio"):
        assert find_apps(spoken, apps, {}) == (code,)


def test_owner_alias_overrides_built_in() -> None:
    from sayso.brain.apps import find_apps
    from sayso.models import AppInfo

    code = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
    notes = AppInfo("Notes", "com.apple.Notes")
    assert find_apps("vs code", (code, notes), {"vs code": "Notes"}) == (notes,)


def test_an_app_really_called_vs_code_wins() -> None:
    from sayso.brain.apps import find_apps
    from sayso.models import AppInfo

    code = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
    odd = AppInfo("VS Code", "com.example.vscode")
    assert find_apps("vs code", (code, odd), {}) == (odd,)


# --- names people actually say ---


def _office():
    from sayso.models import AppInfo

    return (
        AppInfo("Microsoft Word", "com.microsoft.Word"),
        AppInfo("Microsoft Excel", "com.microsoft.Excel"),
        AppInfo("Microsoft Outlook", "com.microsoft.Outlook"),
        AppInfo("Microsoft PowerPoint", "com.microsoft.Powerpoint"),
        AppInfo("Microsoft Teams", "com.microsoft.teams2"),
        AppInfo("Comet", "ai.perplexity.comet"),
        AppInfo("Visual Studio Code", "com.microsoft.VSCode"),
    )


@pytest.mark.parametrize(
    ("spoken", "name"),
    [
        ("word", "Microsoft Word"), ("Excel", "Microsoft Excel"), ("outlook", "Microsoft Outlook"),
        ("powerpoint", "Microsoft PowerPoint"), ("teams", "Microsoft Teams"),
        ("code", "Visual Studio Code"), ("vs code", "Visual Studio Code"),
    ],
)
def test_the_company_name_is_optional(spoken: str, name: str) -> None:
    from sayso.brain.apps import find_apps

    assert [app.name for app in find_apps(spoken, _office(), {})] == [name]


def test_an_exact_name_still_wins_over_the_company_name() -> None:
    from sayso.brain.apps import find_apps
    from sayso.models import AppInfo

    apps = (AppInfo("Word", "com.other.word"), AppInfo("Microsoft Word", "com.microsoft.Word"))
    assert [app.bundle_id for app in find_apps("word", apps, {})] == ["com.other.word"]


def test_a_word_that_is_no_app_stays_unmatched() -> None:
    from sayso.brain.apps import find_apps

    assert find_apps("spreadsheet", _office(), {}) == ()
