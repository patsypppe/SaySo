"""The rules router: what a transcript asks for (spec sections 4 and 5).

route() is pure. A command matches the whole utterance, never a part of it.
Anything else is "no_match", which will go to the AI agent in Milestone 3.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from sayso.brain.apps import find_apps, normalize_name
from sayso.models import Action, ActionName, AppInfo, RouteResult
from sayso.safety import BROWSER_IDS, quit_block_reason
from sayso.storage.config import Site

NO_BROWSER_REASON = 'No browser to use. Say which one, such as "new tab in Chrome".'
LAST_NUMBERED_TAB = 8

_WORDS = (
    "one", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "eleven", "twelve",
)  # fmt: skip
_ORDINALS = (
    "first", "second", "third", "fourth", "fifth", "sixth",
    "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth",
)  # fmt: skip
NUMBERS: Mapping[str, int] = {
    word: index for words in (_WORDS, _ORDINALS) for index, word in enumerate(words, start=1)
}
_DIGITS = re.compile(r"\d+")
_NUMBER = rf"(?P<number>\d+(?:st|nd|rd|th)?|{'|'.join(NUMBERS)})"
_ORDINAL = rf"(?P<number>\d+(?:st|nd|rd|th)|{'|'.join(_ORDINALS)})"

_LEADING_PLEASE = re.compile(r"^\s*please\b[\s,]*", re.IGNORECASE)
_TRAILING_PLEASE = re.compile(r"[\s,]*\bplease$", re.IGNORECASE)
_END_MARKS = " .!?,"
_TYPE = re.compile(r"^type\s*[,:]?\s+(?P<rest>.+)$", re.IGNORECASE | re.DOTALL)
_SEARCH = re.compile(r"^search\s+google\s+for\s*[,:]?\s+(?P<rest>.+)$", re.IGNORECASE | re.DOTALL)

_NEW_TAB = re.compile(r"(?:open (?:a )?)?new tab(?: in (?P<browser>.+))?")
# "go to the next tab in chrome": an optional verb before, an optional browser after.
_GO = r"(?:(?:go|switch|jump|move) to )?(?:the )?"
_IN_BROWSER = r"(?: (?:in|on) (?P<browser>.+))?"
_TAB_PHRASES: tuple[tuple[re.Pattern[str], ActionName], ...] = tuple(
    (re.compile(pattern + _IN_BROWSER), name)
    for pattern, name in (
        (_GO + "next tab", ActionName.NEXT_TAB),
        (_GO + "previous tab", ActionName.PREVIOUS_TAB),
        (_GO + "last tab", ActionName.LAST_TAB),
        (r"close (?:the |this )?tab", ActionName.CLOSE_TAB),
        (r"reopen (?:the )?(?:closed )?tab", ActionName.REOPEN_TAB),
    )
)
_SELECT_TAB = tuple(
    re.compile(pattern + _IN_BROWSER)
    for pattern in (
        _GO + _ORDINAL + " tab",
        "switch to the " + _NUMBER + " tab",  # the spec accepts any number form here
        _GO + "tab (?:number )?" + _NUMBER,
    )
)
_APP_COMMANDS = (
    (re.compile(r"open (?P<name>.+)"), ActionName.OPEN_APP),
    (re.compile(r"switch to (?P<name>.+)"), ActionName.SWITCH_APP),
    (re.compile(r"(?:close|quit) (?P<name>.+)"), ActionName.QUIT_APP),
)
_NEVER_APPS = frozenset({"close window", "quit window"})


@dataclass(frozen=True)
class RouteContext:
    apps: tuple[AppInfo, ...]
    aliases: Mapping[str, str]
    sites: tuple[Site, ...]
    front_app: AppInfo | None = None
    default_browser: AppInfo | None = None


def _no_match() -> RouteResult:
    return RouteResult("no_match")


def _matched(name: ActionName, args: Mapping[str, str]) -> RouteResult:
    return RouteResult("matched", (Action(name, args),))


def _app_args(app: AppInfo) -> dict[str, str]:
    args = {"bundle_id": app.bundle_id, "name": app.name}
    return args if app.path is None else {**args, "path": app.path}


def _several(spoken: str) -> RouteResult:
    return RouteResult("ambiguous", reason=f'More than one app is called "{spoken}".')


def _literal(text: str, context: RouteContext) -> RouteResult | None:
    """Typed text and search queries keep the words exactly as heard."""
    command = _LEADING_PLEASE.sub("", text).strip()
    if found := _TYPE.match(command):
        front = {} if context.front_app is None else _app_args(context.front_app)
        return _matched(ActionName.TYPE_TEXT, {"text": found["rest"], **front})
    if found := _SEARCH.match(command):
        return _matched(ActionName.SEARCH_GOOGLE, {"query": found["rest"]})
    return None


def _normalize(text: str) -> str:
    text = " ".join(text.split()).casefold().strip(_END_MARKS)
    text = _TRAILING_PLEASE.sub("", _LEADING_PLEASE.sub("", text))
    return text.strip(_END_MARKS)


def _browser(spoken: str | None, context: RouteContext) -> AppInfo | RouteResult:
    """The one named; else the front app; else the default browser."""
    if spoken is not None:
        named = [
            app
            for app in find_apps(spoken, context.apps, context.aliases)
            if app.bundle_id in BROWSER_IDS
        ]
        if len(named) > 1:
            return _several(spoken)
        return named[0] if named else _no_match()
    for app in (context.front_app, context.default_browser):
        if app is not None and app.bundle_id in BROWSER_IDS:
            return app
    return RouteResult("ambiguous", reason=NO_BROWSER_REASON)


def _in_browser(
    name: ActionName,
    context: RouteContext,
    spoken: str | None = None,
    extra: Mapping[str, str] | None = None,
) -> RouteResult:
    browser = _browser(spoken, context)
    if isinstance(browser, RouteResult):
        return browser
    return _matched(name, {**_app_args(browser), **(extra or {})})


def _tab(text: str, context: RouteContext) -> RouteResult | None:
    if found := _NEW_TAB.fullmatch(text):
        return _in_browser(ActionName.NEW_TAB, context, found["browser"])
    for pattern, name in _TAB_PHRASES:
        if found := pattern.fullmatch(text):
            return _in_browser(name, context, found["browser"])
    for pattern in _SELECT_TAB:
        if found := pattern.fullmatch(text):
            raw = found["number"]
            number = NUMBERS[raw] if raw in NUMBERS else int(_DIGITS.match(raw)[0])
            if not 1 <= number <= LAST_NUMBERED_TAB:
                return _no_match()
            return _in_browser(
                ActionName.SELECT_TAB, context, found["browser"], {"number": str(number)}
            )
    return None


def _site(spoken: str, context: RouteContext) -> RouteResult:
    wanted = normalize_name(spoken)
    for site in context.sites:
        if wanted in {normalize_name(name) for name in site.names}:
            return _matched(ActionName.OPEN_SITE, {"url": site.url, "name": site.names[0]})
    return _no_match()


def _app_command(text: str, context: RouteContext) -> RouteResult:
    for pattern, name in _APP_COMMANDS:
        found = pattern.fullmatch(text)
        if not found:
            continue
        apps = find_apps(found["name"], context.apps, context.aliases)
        if len(apps) > 1:
            return _several(found["name"])
        if not apps:
            return _site(found["name"], context) if name is ActionName.OPEN_APP else _no_match()
        refused = quit_block_reason(apps[0]) if name is ActionName.QUIT_APP else None
        if refused:
            return RouteResult("unsupported", reason=refused)
        return _matched(name, _app_args(apps[0]))
    return _no_match()


def route(text: str, context: RouteContext) -> RouteResult:
    if literal := _literal(text, context):
        return literal
    command = _normalize(text)
    if command in _NEVER_APPS:
        return _no_match()
    if command in ("scroll up", "scroll down"):
        return _matched(ActionName.SCROLL, {"direction": command.split()[1]})
    return _tab(command, context) or _app_command(command, context)
