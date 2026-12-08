"""Windows, desktops, media keys, an earlier copy and a site in a named browser."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.everyday import parse_desktop, parse_media, parse_window, wants_earlier_copy
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config, Site
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
SAFARI = AppInfo("Safari", "com.apple.Safari", "/Applications/Safari.app")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
GITHUB = Site("github", ("GitHub",), "https://github.com/")
BOX = FocusedField("AXTextArea", "", True)
PASSWORD = FocusedField("AXTextField", "AXSecureTextField", True)


def context(front: AppInfo | None = NOTES) -> RouteContext:
    return RouteContext((NOTES, SAFARI, CHROME, TERMINAL), {}, (GITHUB,), front_app=front)


def run(action: Action, backend: FakeBackend, config: Config | None = None):  # noqa: ANN201
    return Executor(backend, FakeClock(), config or Config()).run(action, CancelToken())


# --- the words ---


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("move this window to the left", "left"), ("snap to the right half", "right"),
        ("left half", "left"), ("maximise", "fill"), ("fill the screen", "fill"),
        ("center this window", "center"), ("full screen", "full_screen"),
        ("exit full screen", "full_screen"), ("minimize", "minimise"), ("move the window to the top", "top"),
    ],
)
def test_window_phrases(said: str, place: str) -> None:
    assert parse_window(said) == place


@pytest.mark.parametrize(("said", "way"), [("next desktop", "next"), ("go to the previous space", "previous")])
def test_desktop_phrases(said: str, way: str) -> None:
    assert parse_desktop(said) == way


@pytest.mark.parametrize(
    ("said", "key"),
    [
        ("pause the music", "play_pause"), ("pause", "play_pause"), ("play music", "play_pause"),
        ("next song", "next"), ("skip this track", "next"), ("previous track", "previous"),
        ("volume up", "volume_up"), ("turn it down", "volume_down"), ("mute", "mute"),
    ],
)
def test_media_phrases(said: str, key: str) -> None:
    assert parse_media(said) == key


@pytest.mark.parametrize("said", ["next", "stop", "stop it", "play", "next tab", "pause the download in chrome"])
def test_too_short_or_other_words_are_not_media(said: str) -> None:
    assert parse_media(said) is None


def test_scrolling_still_wins_for_move_to_the_top() -> None:
    assert route("move to the top", context()).actions[0].name is ActionName.SCROLL


def test_earlier_copy_phrases() -> None:
    assert wants_earlier_copy("paste what i copied before that")
    assert wants_earlier_copy("paste the one before that")
    assert not wants_earlier_copy("paste")


def test_the_router_builds_each_action() -> None:
    names = {
        "move this window to the left": ActionName.ARRANGE_WINDOW,
        "next desktop": ActionName.SWITCH_DESKTOP,
        "next song": ActionName.MEDIA_KEY,
        "paste what i copied before that": ActionName.PASTE_EARLIER,
    }
    for said, name in names.items():
        assert route(said, context()).actions[0].name is name, said


# --- a site in a named browser ---


def test_open_a_site_in_a_named_browser() -> None:
    (action,) = route("open github in safari", context()).actions
    assert action.name is ActionName.OPEN_SITE
    assert (action.args["url"], action.args["bundle_id"]) == ("https://github.com/", SAFARI.bundle_id)


def test_a_non_browser_or_unknown_site_is_not_this() -> None:
    assert "bundle_id" not in dict(route("open github", context()).actions[0].args)
    result = route("open github in notes", context())
    assert all("app_name" not in a.args or a.args["bundle_id"] != NOTES.bundle_id for a in result.actions)


def test_the_named_browser_is_used() -> None:
    backend = FakeBackend(front=SAFARI, running=(SAFARI,))
    (action,) = route("open github in safari", context()).actions
    assert run(action, backend).status == "sent_unconfirmed"
    assert backend.calls_to("open_url_in") == [("https://github.com/", SAFARI.bundle_id)]
    assert backend.calls_to("open_url") == []


def test_a_browser_switched_off_is_not_used() -> None:
    backend = FakeBackend(front=SAFARI, running=(SAFARI,))
    (action,) = route("open github in safari", context()).actions
    assert run(action, backend, Config(blocked_apps=(SAFARI.bundle_id,))).status == "blocked"
    assert backend.calls_to("open_url_in") == []


# --- doing it ---


def arrange(place: str, front: AppInfo = NOTES) -> Action:
    return Action(ActionName.ARRANGE_WINDOW, {"place": place, "bundle_id": front.bundle_id, "name": front.name})


def test_the_window_is_arranged_in_the_app_meant() -> None:
    backend = FakeBackend(front=NOTES)
    assert run(arrange("left"), backend).status == "sent_unconfirmed"
    assert backend.calls_to("arrange_window") == ["left"]
    moved = FakeBackend(front=CHROME)
    assert run(arrange("left"), moved).status == "blocked" and moved.calls_to("arrange_window") == []


def test_an_unknown_place_or_a_switched_off_app_is_refused() -> None:
    backend = FakeBackend(front=NOTES)
    assert run(arrange("upside_down"), backend).status == "blocked"
    assert run(arrange("left"), backend, Config(blocked_apps=(NOTES.bundle_id,))).status == "blocked"
    assert backend.calls_to("arrange_window") == []


def test_media_and_desktop_keys() -> None:
    backend = FakeBackend(front=NOTES)
    assert run(Action(ActionName.MEDIA_KEY, {"key": "next"}), backend).status == "sent_unconfirmed"
    assert run(Action(ActionName.SWITCH_DESKTOP, {"direction": "next"}), backend).status == "sent_unconfirmed"
    assert backend.calls_to("media_key") == ["next"] and backend.calls_to("switch_desktop") == ["next"]
    assert run(Action(ActionName.MEDIA_KEY, {"key": "eject"}), backend).status == "blocked"


def test_no_desktop_switch_during_password_entry() -> None:
    backend = FakeBackend(front=NOTES, secure=True)
    assert run(Action(ActionName.SWITCH_DESKTOP, {"direction": "next"}), backend).status == "blocked"


def test_a_cancel_does_nothing() -> None:
    backend = FakeBackend(front=NOTES)
    token = CancelToken()
    token.cancel()
    Executor(backend, FakeClock(), Config()).run(Action(ActionName.MEDIA_KEY, {"key": "mute"}), token)
    assert backend.calls_to("media_key") == []


# --- an earlier copy ---


def earlier(front: AppInfo = NOTES) -> Action:
    return Action(ActionName.PASTE_EARLIER, {"back": "1", "bundle_id": front.bundle_id, "name": front.name})


def test_the_copy_before_the_last_is_pasted() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, clips=("newest", "older"))
    assert run(earlier(), backend).status == "sent_unconfirmed"
    assert backend.calls_to("set_clipboard") == ["older"]
    assert [k.key for k in backend.calls_to("press")] == ["v"]


def test_nothing_earlier_means_nothing_pasted() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, clips=("only",))
    assert run(earlier(), backend).status == "failed" and backend.calls_to("press") == []


@pytest.mark.parametrize(
    "backend",
    [
        FakeBackend(front=TERMINAL, field=BOX, clips=("a", "b")),
        FakeBackend(front=NOTES, field=PASSWORD, clips=("a", "b")),
        FakeBackend(front=NOTES, field=BOX, secure=True, clips=("a", "b")),
    ],
)
def test_never_into_a_terminal_or_password(backend: FakeBackend) -> None:
    front = backend.front or NOTES
    assert run(earlier(front), backend).status == "blocked"
    assert backend.calls_to("set_clipboard") == [] and backend.calls_to("press") == []


def test_switched_off_copy_history_pastes_nothing() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, clips=("a", "b"))
    assert run(earlier(), backend, Config(clipboard_history=False)).status == "blocked"
    assert backend.calls_to("set_clipboard") == []
