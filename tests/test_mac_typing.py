"""Text goes in as keystrokes: web-based apps accept an Accessibility insert and ignore it.

Nothing is posted to the Mac. Run with SAYSO_MAC_TESTS=1.
"""

from typing import Any

import pytest

from sayso.actions.backend_base import BackendError
from sayso.models import FocusedField

pytestmark = pytest.mark.mac


class Box:
    """A pretend text box that keystrokes are typed into."""

    def __init__(self, *, focused: bool = True, listens: bool = True) -> None:
        self.value = ""
        self.focused = focused
        self.listens = listens
        self.events: list[tuple[bool, str, int]] = []


def use(monkeypatch: pytest.MonkeyPatch, box: Box) -> Any:
    import Quartz

    from sayso.actions import backend_mac

    def attribute(_element: object, name: str) -> object:
        return {"AXValue": box.value, "AXFocused": box.focused}.get(name)

    def post(event: Any) -> None:
        length, text = Quartz.CGEventKeyboardGetUnicodeString(event, 100, None, None)
        down = Quartz.CGEventGetType(event) == Quartz.kCGEventKeyDown
        box.events.append((down, text[:length], int(Quartz.CGEventGetFlags(event))))
        if down and box.listens:
            box.value += text[:length]

    monkeypatch.setattr(backend_mac, "_attribute", attribute)
    monkeypatch.setattr(backend_mac, "_post", post)
    monkeypatch.setattr(backend_mac, "INSERT_CHECK_S", 0.05)
    monkeypatch.setattr(backend_mac.AS, "AXUIElementSetAttributeValue", lambda *_: 0)
    return backend_mac.MacBackend()


FIELD = FocusedField("AXTextArea", "", True, handle="box")


def test_text_is_typed_as_keystrokes_with_no_modifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    box = Box()
    text = "what is today's date? " * 5 + "\N{GRINNING FACE}"
    assert use(monkeypatch, box).insert_text(FIELD, text) is True
    assert box.value == text
    assert all(flags == 0 for _, _, flags in box.events)


def test_typing_that_does_not_show_up_is_unconfirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    box = Box(listens=False)
    assert use(monkeypatch, box).insert_text(FIELD, "hello") is False
    assert [text for down, text, _ in box.events if down] == ["hello"]  # typed once only


def test_nothing_is_typed_unless_the_cursor_is_in_that_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    box = Box(focused=False)
    with pytest.raises(BackendError):
        use(monkeypatch, box).insert_text(FIELD, "hello")
    assert box.events == []
