"""Everyday phrases with one meaning: windows, desktops, media keys and the clipboard.

Pure words, no macOS. Only a whole command counts, so a sentence that merely mentions
music or a window is left to the assistant.
"""

import re

PLACES = ("left", "right", "top", "bottom", "fill", "center", "full_screen", "minimise")
MEDIA_KEYS = ("play_pause", "next", "previous", "volume_up", "volume_down", "mute")

_THIS = r"(?:(?:this|the|my) )?(?:window|app)?\s*"
_MOVE = r"(?:move|put|snap|send|tile|place)\s+" + _THIS


def _pattern(text: str) -> re.Pattern[str]:
    return re.compile(text)


_WINDOW: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (_pattern(pattern), place)
    for pattern, place in (
        (_MOVE + r"(?:to |on )?(?:the )?left(?: half| side)?(?: of the screen)?", "left"),
        (_MOVE + r"(?:to |on )?(?:the )?right(?: half| side)?(?: of the screen)?", "right"),
        (_MOVE + r"(?:to |on )?(?:the )?top(?: half)?(?: of the screen)?", "top"),
        (_MOVE + r"(?:to |on )?(?:the )?bottom(?: half)?(?: of the screen)?", "bottom"),
        (r"(?:left|right) half", ""),  # resolved below
        (r"(?:maximi[sz]e|fill the screen|make (?:this|the|it) (?:window )?(?:big|bigger|fill the screen))"
         r"(?: (?:this|the) window)?", "fill"),
        (r"(?:cent(?:er|re))(?: (?:this|the) window)?|" + _MOVE + r"(?:to )?(?:the )?(?:cent(?:er|re)|middle)", "center"),
        (r"(?:go |make (?:this|it) |enter |toggle )?full ?screen(?: mode)?|(?:exit|leave) full ?screen(?: mode)?",
         "full_screen"),
        (r"minimi[sz]e(?: (?:this|the|it|this window|the window))?|hide (?:this|the) window", "minimise"),
    )
)
_DESKTOP = (
    (re.compile(r"(?:go to |switch to |move to )?(?:the )?next (?:desktop|space)"
                r"|(?:desktop|space) (?:to the )?right"), "next"),
    (re.compile(r"(?:go to |switch to |move to )?(?:the )?previous (?:desktop|space)"
                r"|(?:go to |switch to )?(?:the )?last (?:desktop|space)|(?:desktop|space) (?:to the )?left"),
     "previous"),
)
_MEDIA = tuple(
    (re.compile(pattern), key)
    for pattern, key in (
        (r"(?:pause|play|resume)(?: (?:the )?(?:music|song|track|video|playback|audio|it))?"
         r"|stop (?:the )?(?:music|song|track|playback|audio)|(?:play|pause)(?: or |/)(?:play|pause)", "play_pause"),
        (r"(?:next|skip)(?: (?:the )?(?:song|track))?|skip (?:this )?(?:song|track)|next song", "next"),
        (r"(?:previous|last) (?:song|track)|go back a (?:song|track)", "previous"),
        (r"(?:turn (?:the )?)?volume up|turn (?:it|the volume) up|louder", "volume_up"),
        (r"(?:turn (?:the )?)?volume down|turn (?:it|the volume) down|quieter|softer", "volume_down"),
        (r"mute(?: (?:the )?(?:sound|volume|audio))?|unmute(?: (?:the )?(?:sound|volume|audio))?", "mute"),
    )
)
# "next" and "pause" alone are too short to be sure of: these need a music word.
_BARE = frozenset({"next", "play", "skip", "resume"})
_EARLIER = re.compile(
    r"paste (?:what i copied |the (?:thing|text|one) (?:i copied )?)?(?:before (?:that|this)|earlier|previously)"
    r"|paste (?:the )?(?:previous|last|second last|earlier) (?:copy|clipboard(?: item)?|thing i copied)"
    r"|paste (?:the )?one before (?:that|this)"
)
_SHOW_CLIPBOARD = re.compile(
    r"(?:what(?:'s| is) (?:on|in) (?:my |the )?clipboard|read (?:me )?(?:my |the )?clipboard"
    r"|show (?:me )?(?:my |the )?clipboard)"
)
_FORGET_CLIPBOARD = re.compile(r"(?:clear|forget|empty) (?:my |the )?clipboard history")

def parse_window(command: str) -> str | None:
    """One of PLACES, or None."""
    for pattern, place in _WINDOW:
        if pattern.fullmatch(command):
            return place or command.split()[0]  # "left half" -> "left"
    return None


def parse_desktop(command: str) -> str | None:
    """"next" or "previous", or None."""
    return next((way for pattern, way in _DESKTOP if pattern.fullmatch(command)), None)


def parse_media(command: str) -> str | None:
    """One of MEDIA_KEYS, or None. A lone "next" or "stop" is not enough."""
    if command in _BARE:
        return None
    return next((key for pattern, key in _MEDIA if pattern.fullmatch(command)), None)


def wants_earlier_copy(command: str) -> bool:
    return _EARLIER.fullmatch(command) is not None


def wants_clipboard_shown(command: str) -> bool:
    return _SHOW_CLIPBOARD.fullmatch(command) is not None


def wants_clipboard_forgotten(command: str) -> bool:
    return _FORGET_CLIPBOARD.fullmatch(command) is not None
