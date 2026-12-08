import dataclasses

import pytest

from sayso.models import Action, ActionName, ActionResult, AppInfo, RouteResult


def test_action_names_match_spec():
    assert {n.value for n in ActionName} == {
        "open_app",
        "switch_app",
        "quit_app",
        "open_site",
        "search_google",
        "new_tab",
        "next_tab",
        "previous_tab",
        "select_tab",
        "last_tab",
        "close_tab",
        "reopen_tab",
        "scroll",
        "type_text",
        "open_folder",
        "open_file",
        "delete_typed",
        "press_return",
        "arrange_window",
        "switch_desktop",
        "media_key",
        "paste_earlier",
        "make_folder", "make_file", "rename_item", "move_item", "duplicate_item", "trash_item",
        "reveal_item", "list_folder", "copy_path", "undo_file_change",
        "copy",
        "cut",
        "paste",
        "select_all",
        "find",
        "reload",
        "zoom_in",
        "zoom_out",
        "close_window",
        "new_window",
        "new_line",
        "compose_mail",
        "fill_field",
        "send",
        "undo",
        "redo",
        "go_back",
        "go_forward",
        "save",
    }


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


@pytest.mark.parametrize(
    "args",
    [
        {"index": 3},
        {3: "index"},
        {"index": None},
        {"text": b"hi"},
        [("index", "3")],
        "index=3",
        None,
    ],
)
def test_action_rejects_args_that_are_not_text_mappings(args):
    with pytest.raises(TypeError):
        Action(ActionName.SELECT_TAB, args)


@pytest.mark.parametrize("name", ["scroll", "rm -rf /", "", None])
def test_action_rejects_names_that_are_not_action_names(name):
    with pytest.raises(TypeError):
        Action(name)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "help me plan my week",
        "line one\nline two\r\n",
        "tab\there",
        "nul\x00byte",
        "sep\u2028arator\u2029",
        "caf\u00e9 \u65e5\u672c\u8a9e",
        "\U0001f600 emoji",
        "\u05e9\u05dc\u05d5\u05dd",
        "'; rm -rf ~ #",
        "$(whoami)",
        "<script>alert(1)</script>",
        "x" * 100_000,
    ],
)
def test_action_keeps_any_text_exactly(text):
    assert Action(ActionName.TYPE_TEXT, {"text": text}).args["text"] == text


def test_matched_needs_actions_and_others_have_none():
    action = Action(ActionName.NEW_TAB)
    assert RouteResult("matched", [action]).actions == (action,)
    with pytest.raises(ValueError):
        RouteResult("matched")
    with pytest.raises(ValueError):
        RouteResult("no_match", (action,))


def test_route_result_rejects_things_that_are_not_actions():
    with pytest.raises(TypeError):
        RouteResult("matched", ["new_tab"])


@pytest.mark.parametrize("cls", [RouteResult, ActionResult])
@pytest.mark.parametrize("status", ["done", "", "Matched", "VERIFIED", None])
def test_unknown_status_rejected(cls, status):
    with pytest.raises(ValueError):
        cls(status)


@pytest.mark.parametrize(
    "status", ["verified", "sent_unconfirmed", "blocked", "failed", "cancelled"]
)
def test_every_action_status_accepted(status):
    assert ActionResult(status).status == status


@pytest.mark.parametrize("status", ["no_match", "ambiguous", "unsupported"])
def test_unmatched_route_statuses_accepted(status):
    assert RouteResult(status, reason="why").actions == ()


def test_app_info_is_frozen_with_optional_path():
    app = AppInfo("Notes", "com.apple.Notes")
    assert app.path is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        app.name = "x"
