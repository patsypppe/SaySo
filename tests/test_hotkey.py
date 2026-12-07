import pytest

from sayso.voice.hotkey import (
    HOTKEYS,
    OWN_EVENT_MARKER,
    HotkeySignal,
    HotkeyTranslator,
    KeyEvent,
    lookup_hotkey,
    translate_quartz,
)

SPEC = HOTKEYS["right_option"]
OPTION = SPEC.family_mask
SHIFT = 0x20000
RIGHT_OPTION_DOWN = KeyEvent("flags", SPEC.keycode, OPTION | SPEC.device_mask)
RIGHT_OPTION_UP = KeyEvent("flags", SPEC.keycode, 0)
LEFT_OPTION_KEYCODE = 58


def translator() -> HotkeyTranslator:
    return HotkeyTranslator(SPEC)


def feed_all(subject: HotkeyTranslator, *events: KeyEvent) -> list[HotkeySignal | None]:
    return [subject.feed(event) for event in events]


def test_press_then_release() -> None:
    assert feed_all(translator(), RIGHT_OPTION_DOWN, RIGHT_OPTION_UP) == [
        HotkeySignal.PRESS,
        HotkeySignal.RELEASE,
    ]


def test_right_option_while_left_option_is_held_does_not_start() -> None:
    both = KeyEvent("flags", SPEC.keycode, OPTION | SPEC.device_mask | 0x20)
    assert feed_all(translator(), both, KeyEvent("flags", SPEC.keycode, OPTION | 0x20)) == [
        None,
        None,
    ]


def test_left_option_is_ignored() -> None:
    left = KeyEvent("flags", LEFT_OPTION_KEYCODE, OPTION | 0x20)
    assert feed_all(translator(), left, KeyEvent("flags", LEFT_OPTION_KEYCODE, 0)) == [None, None]


def test_other_key_during_hold_cancels_once() -> None:
    key = KeyEvent("key_down", 0, OPTION | SPEC.device_mask)
    signals = feed_all(translator(), RIGHT_OPTION_DOWN, key, key, RIGHT_OPTION_UP)
    assert signals == [HotkeySignal.PRESS, HotkeySignal.CANCEL, None, None]


def test_another_modifier_pressed_during_hold_cancels() -> None:
    shift = KeyEvent("flags", 56, OPTION | SPEC.device_mask | SHIFT)
    assert feed_all(translator(), RIGHT_OPTION_DOWN, shift) == [
        HotkeySignal.PRESS,
        HotkeySignal.CANCEL,
    ]


def test_option_plus_shift_does_not_press() -> None:
    down = KeyEvent("flags", SPEC.keycode, OPTION | SPEC.device_mask | SHIFT)
    up = KeyEvent("flags", SPEC.keycode, SHIFT)
    assert feed_all(translator(), down, up) == [None, None]


def test_own_events_ignored() -> None:
    own = KeyEvent("flags", SPEC.keycode, OPTION | SPEC.device_mask, own=True)
    assert feed_all(translator(), own) == [None]
    subject = translator()
    subject.feed(RIGHT_OPTION_DOWN)
    assert subject.feed(KeyEvent("key_down", 0, 0, own=True)) is None
    assert subject.feed(RIGHT_OPTION_UP) is HotkeySignal.RELEASE


def test_tap_disabled_while_held_cancels() -> None:
    signals = feed_all(translator(), RIGHT_OPTION_DOWN, KeyEvent("tap_disabled", 0, 0))
    assert signals == [HotkeySignal.PRESS, HotkeySignal.CANCEL]


def test_sleep_while_held_cancels() -> None:
    signals = feed_all(translator(), RIGHT_OPTION_DOWN, KeyEvent("sleep", 0, 0))
    assert signals == [HotkeySignal.PRESS, HotkeySignal.CANCEL]


def test_tap_disabled_while_idle_is_none_but_sleep_still_cancels() -> None:
    signals = feed_all(translator(), KeyEvent("tap_disabled", 0, 0), KeyEvent("sleep", 0, 0))
    assert signals == [None, HotkeySignal.CANCEL]


def test_release_without_press_is_none() -> None:
    assert feed_all(translator(), RIGHT_OPTION_UP) == [None]


def test_double_press_without_release_is_one_press() -> None:
    signals = feed_all(translator(), RIGHT_OPTION_DOWN, RIGHT_OPTION_DOWN, RIGHT_OPTION_UP)
    assert signals == [HotkeySignal.PRESS, None, HotkeySignal.RELEASE]


def test_cancel_then_release_gives_nothing_more_and_next_press_works() -> None:
    key = KeyEvent("key_down", 0, 0)
    signals = feed_all(
        translator(), RIGHT_OPTION_DOWN, key, RIGHT_OPTION_UP, RIGHT_OPTION_DOWN, RIGHT_OPTION_UP
    )
    assert signals == [
        HotkeySignal.PRESS,
        HotkeySignal.CANCEL,
        None,
        HotkeySignal.PRESS,
        HotkeySignal.RELEASE,
    ]


def test_press_while_cancelled_is_ignored_until_release() -> None:
    key = KeyEvent("key_down", 0, 0)
    subject = translator()
    feed_all(subject, RIGHT_OPTION_DOWN, key)
    assert subject.feed(RIGHT_OPTION_DOWN) is None


def test_unknown_hotkey_name_raises_value_error() -> None:
    with pytest.raises(ValueError, match="right_option"):
        lookup_hotkey("secret-thing")


def test_lookup_returns_the_table_entry() -> None:
    assert lookup_hotkey("right_option") is SPEC


QUARTZ_KEY_DOWN = 10
QUARTZ_FLAGS_CHANGED = 12
QUARTZ_TAP_DISABLED_BY_TIMEOUT = 0xFFFFFFFE
QUARTZ_TAP_DISABLED_BY_USER_INPUT = 0xFFFFFFFF


def test_translate_quartz_flags_changed() -> None:
    event = translate_quartz(QUARTZ_FLAGS_CHANGED, 61, 0x80040, 0)
    assert event == KeyEvent("flags", 61, 0x80040)


def test_translate_quartz_key_down() -> None:
    assert translate_quartz(QUARTZ_KEY_DOWN, 0, 0, 0) == KeyEvent("key_down", 0, 0)


@pytest.mark.parametrize(
    "event_type", [QUARTZ_TAP_DISABLED_BY_TIMEOUT, QUARTZ_TAP_DISABLED_BY_USER_INPUT]
)
def test_translate_quartz_tap_disabled(event_type: int) -> None:
    assert translate_quartz(event_type, 0, 0, 0) == KeyEvent("tap_disabled", 0, 0)


def test_translate_quartz_marks_events_posted_by_saysos() -> None:
    event = translate_quartz(QUARTZ_KEY_DOWN, 8, 0, OWN_EVENT_MARKER)
    assert event is not None
    assert event.own


def test_translate_quartz_ignores_other_event_types() -> None:
    assert translate_quartz(1, 0, 0, 0) is None  # a mouse click
