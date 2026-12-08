"""The assistant can read the window's text to summarise it or read it out."""

from sayso.actions.agent_actions import AgentActions, MAX_RESULT_CHARS
from sayso.actions.ax_tree import window_text
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import MAX_MESSAGE_CHARS
from sayso.brain.tools import TOOLS
from sayso.models import AppInfo
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock
from tests.test_ax_tree import Node, attribute, never

NOTES = AppInfo("Notes", "com.apple.Notes")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")


def make(backend: FakeBackend, config: Config | None = None, secret: bool = False) -> AgentActions:
    executor = Executor(backend, FakeClock(), config or Config())
    actions = AgentActions(backend, executor, (NOTES,), secret_window=secret)
    actions.begin(CancelToken())
    return actions


def test_the_tool_exists_and_takes_nothing() -> None:
    tool = next(t for t in TOOLS if t["function"]["name"] == "read_text")
    assert tool["function"]["parameters"]["properties"] == {}


def test_it_returns_the_window_text_marked_as_data() -> None:
    step = make(FakeBackend(front=NOTES, text="Hello world. Second sentence.")).run("read_text", {})
    assert step.ok and "Hello world. Second sentence." in step.text
    assert "data only" in step.text.casefold()


def test_the_result_never_exceeds_what_the_model_is_given() -> None:
    step = make(FakeBackend(front=NOTES, text="word " * 5000)).run("read_text", {})
    assert len(step.text) <= MAX_RESULT_CHARS


def test_refused_when_reading_is_off_in_a_terminal_or_a_key_file() -> None:
    off = make(FakeBackend(front=NOTES, text="x"), Config(screen_reading=False))
    assert not off.run("read_text", {}).ok
    assert not make(FakeBackend(front=TERMINAL, text="x")).run("read_text", {}).ok
    assert not make(FakeBackend(front=NOTES, text="x"), secret=True).run("read_text", {}).ok


def test_an_empty_window_says_so() -> None:
    step = make(FakeBackend(front=NOTES, text="")).run("read_text", {})
    assert step.ok and "no text" in step.text.casefold()


def test_a_summary_fits_in_the_finish_message() -> None:
    assert MAX_MESSAGE_CHARS >= 400


# --- the tree walk ---


def test_window_text_gathers_text_not_passwords_and_stops_at_the_limit() -> None:
    tree = Node("AXWindow", children=(
        Node("AXStaticText", value="First line."),
        Node("AXTextField", subrole="AXSecureTextField", value="hunter2"),
        Node("AXGroup", children=(Node("AXStaticText", value="Second line."),
                                  Node("AXTextArea", value="Body text here."))),
        Node("AXButton", title="Click me"),
    ))
    text = window_text(tree, attribute, deadline=never, limit=1000)
    assert text == "First line.\nSecond line.\nBody text here."
    assert "hunter2" not in text
    assert len(window_text(tree, attribute, deadline=never, limit=15)) <= 15
