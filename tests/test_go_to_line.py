"""Going to a line in a code editor is one step SaySo does itself.

Seen on 2026-12-08 in VS Code: for "in line 43 add a comment" the model pressed cmd+g (Find
Next) instead of ctrl+g, so "43" was typed into the file. For "go to line 43" it pressed ctrl+g,
was told to finish, and left the Go to Line box open.
"""

from sayso.actions.executor import CancelToken, Executor
from sayso.actions.keys import Shortcut
from sayso.brain.code_brief import code_brief
from sayso.brain.agent import Agent
from sayso.brain.tools import CODE_TOOLS, EDITOR_TOOLS, TOOLS
from sayso.models import AppInfo, FocusedField
from sayso.storage.config import Config
from sayso.actions.agent_actions import AgentActions
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, say
from tests.test_agent_actions import APPS, make

VSCODE = AppInfo("Code", "com.microsoft.VSCode")
XCODE = AppInfo("Xcode", "com.apple.dt.Xcode")
NOTES = AppInfo("Notes", "com.apple.Notes")
EDITOR = FocusedField("AXTextArea", "", True, label="Editor content")
LINE_BOX = FocusedField("AXComboBox", "", True, label="Type to narrow down results.")


def in_code(backend: FakeBackend) -> AgentActions:
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), APPS, project="/Users/x/p")
    actions.begin(CancelToken())
    return actions


def test_goes_to_the_end_of_the_line_once_the_box_has_opened() -> None:
    # The end, so typing next adds to the line and never pushes its code along or comments it out.
    backend = FakeBackend(front=VSCODE, fields=(EDITOR, LINE_BOX), field=EDITOR)
    step = in_code(backend).run("go_to_line", {"line": 43})
    assert step.ok and "end of line 43" in step.text
    assert backend.calls == [
        ("press", Shortcut("g", ("control",))),
        ("type_keys", "43"),
        ("press", Shortcut("return")),
        ("press", Shortcut("right", ("command",))),
    ]


def test_stays_at_the_start_if_the_box_does_not_close() -> None:
    backend = FakeBackend(front=VSCODE, fields=(EDITOR,), field=LINE_BOX)
    step = in_code(backend).run("go_to_line", {"line": 43})
    assert step.ok and "start of line 43" in step.text
    assert ("press", Shortcut("right", ("command",))) not in backend.calls


def test_nothing_is_typed_when_the_box_never_opens() -> None:
    backend = FakeBackend(front=VSCODE, field=EDITOR)  # the cursor stays in the file
    step = in_code(backend).run("go_to_line", {"line": 43})
    assert not step.ok and "Nothing was typed" in step.text
    assert backend.calls == [("press", Shortcut("g", ("control",)))]


def test_xcode_uses_its_own_key() -> None:
    backend = FakeBackend(front=XCODE, fields=(EDITOR,), field=LINE_BOX)
    assert in_code(backend).run("go_to_line", {"line": 7}).ok
    assert backend.calls[0] == ("press", Shortcut("l", ("command",)))


def test_only_in_a_code_editor() -> None:
    backend = FakeBackend(front=NOTES, fields=(EDITOR,), field=LINE_BOX)
    step = in_code(backend).run("go_to_line", {"line": 3})
    assert not step.ok and backend.calls == []


def test_never_while_a_password_is_being_typed() -> None:
    backend = FakeBackend(front=VSCODE, fields=(EDITOR,), field=LINE_BOX, secure=True)
    assert not in_code(backend).run("go_to_line", {"line": 3}).ok
    assert backend.calls == []


def test_a_line_must_be_a_whole_number_from_one() -> None:
    for line in (0, -4, "43", 4.5, 10_000_000):
        backend = FakeBackend(front=VSCODE, fields=(EDITOR,), field=LINE_BOX)
        assert not in_code(backend).run("go_to_line", {"line": line}).ok
        assert backend.calls == []


def names(tools: list) -> set[str]:
    return {t["function"]["name"] for t in tools}


def test_the_tool_lists_keep_finish_last() -> None:
    assert "go_to_line" in names(CODE_TOOLS) and "go_to_line" in names(EDITOR_TOOLS)
    assert "go_to_line" not in names(TOOLS)
    assert CODE_TOOLS[-1]["function"]["name"] == EDITOR_TOOLS[-1]["function"]["name"] == "finish"


def offered(front: AppInfo) -> set[str]:
    backend = FakeBackend(front=front)
    model = ScriptedModel(say("Done."))
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), APPS)
    Agent(model, Config()).run(
        "scroll to line 43", actions, CancelToken(), thinking=lambda: True, starting=lambda *_: True
    )
    return names(model.tools[0])


def test_offered_whenever_a_code_editor_is_in_front_even_outside_code_mode() -> None:
    # Seen on 2026-12-08: after a restart Code Mode was off, so "scroll to line 43" only scrolled.
    assert "go_to_line" in offered(VSCODE)
    assert "go_to_line" not in offered(NOTES)


def test_works_outside_code_mode() -> None:
    backend = FakeBackend(front=VSCODE, fields=(EDITOR,), field=LINE_BOX)
    step = make(backend).run("go_to_line", {"line": 43})
    assert step.ok and ("type_keys", "43") in backend.calls


def test_the_tool_says_how_to_add_to_or_replace_the_line() -> None:
    # Outside Code Mode there is no coding brief, so the tool itself carries the recipe.
    [tool] = [t for t in EDITOR_TOOLS if t["function"]["name"] == "go_to_line"]
    text = tool["function"]["description"]
    assert "end of the line" in text and "cmd+shift+left" in text and "two spaces" in text


def test_the_brief_points_at_the_tool_not_at_keys() -> None:
    brief = code_brief("/Users/x/p", run_blocked=True)
    assert "go_to_line" in brief and "ctrl+g" not in brief


def test_a_key_press_never_tells_the_assistant_to_stop_midway() -> None:
    step = make(FakeBackend(front=NOTES)).run("press_keys", {"keys": "cmd+b"})
    assert step.ok and "unless" not in step.text and "next step" in step.text


def test_adding_to_a_line_keeps_its_code() -> None:
    brief = " ".join(code_brief("/Users/x/p", run_blocked=True).split())
    assert "Adding to a line (a comment, a word) keeps its code; replace a line only when asked" in brief
    assert "cmd+l, then type" not in brief  # cmd+l takes the line break too: the line would join the next


# --- what is on the line, so a comment about it can be written ---

from sayso.actions.editor_lines import MAX_LINE_TEXT, line_at  # noqa: E402


def test_the_line_around_the_cursor() -> None:
    text = "int a;\n    return a + 1;\n}"
    assert line_at(text, text.index("return") + 5) == "    return a + 1;"
    assert line_at(text, len("int a;")) == "int a;"  # the cursor at a line's end
    assert line_at(text, len(text)) == "}"
    assert line_at("", 0) == ""


def test_offsets_count_utf16_like_macos() -> None:
    text = "s = '😀'\nx = 1"  # the emoji is two units to macOS
    assert line_at(text, len("s = '😀'") + 1 + 1 + 3) == "x = 1"


def test_a_long_line_is_cut() -> None:
    assert len(line_at("x" * 5000, 10)) == MAX_LINE_TEXT


def test_the_reply_shows_the_line_as_data() -> None:
    backend = FakeBackend(front=VSCODE, fields=(EDITOR, LINE_BOX), field=EDITOR, line="    total += x;")
    step = in_code(backend).run("go_to_line", {"line": 32})
    assert step.ok and 'Line 32 reads, data only: "    total += x;"' in step.text


def test_no_line_text_when_it_cannot_be_read() -> None:
    backend = FakeBackend(front=VSCODE, fields=(EDITOR, LINE_BOX), field=EDITOR)
    step = in_code(backend).run("go_to_line", {"line": 32})
    assert step.ok and "reads" not in step.text


def test_scrolling_to_a_line_points_at_go_to_line() -> None:
    [tool] = [t for t in EDITOR_TOOLS if t["function"]["name"] == "go_to_line"]
    assert "scroll to" in tool["function"]["description"]
