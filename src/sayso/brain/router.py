"""The rules router: what a transcript asks for (spec sections 4 and 5).

route() is pure. A command matches the whole utterance, never a part of it.
Anything else is "no_match", which will go to the AI agent in Milestone 3.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from sayso.brain.apps import find_apps, normalize_name
from sayso.brain.fuzzy import Candidate, pick, rank
from sayso.models import Action, ActionName, AppInfo, Choice, RouteResult
from sayso.safety import BROWSER_IDS, quit_block_reason
from sayso.storage.config import Folder, Site
from sayso.storage.lessons import Lesson

NO_BROWSER_REASON = 'No browser to use. Say which one, such as "new tab in Chrome".'
NO_TERMINAL_REASON = "SaySo does not type into terminals, so nothing was typed."
LAST_NUMBERED_TAB = 8
MAX_CHOICES = 3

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

# "type a new message ..." and "type ... and send it" ask for more than dictation.
# A closing "send" counts only after "and", "then" or a pause that was written as
# punctuation, so "type can you send it" is still typed as heard.
_THEN_SEND = (
    r"(?:\b(?:and then|and|then)|(?<=\w)[.,;!?]) +(?:please )?"
    r"(?:(?:send|submit)(?: it| that| this| the (?:message|chat))?"
    r"|(?:press|hit|click) (?:the )?(?:enter|return|send)(?: button| key)?)"
    r"(?: (?:to|in|on) (?:claude|chatgpt|the chat))?[\s.!?]*$"
)
_TYPE_INSTRUCTION = re.compile(
    r"^(?:out )?(?:(?:a|the) )?new (?:message|chat|conversation)\b|" + _THEN_SEND,
    re.IGNORECASE,
)
# "type ... in the search bar" names a place, so the cursor must be put there first.
# A terminal is refused here: the words must not land wherever the cursor happens to be.
_THEN = r"(?:,? and (?:send|run|execute|press enter|hit enter|press return|hit return)(?: it)?)?"
_A_TERMINAL = (
    r"(?:(?:the|my|a) )?(?:(?:vs|visual|studio|code|vscode|mac|integrated|new) )*terminal"
)
_IN_TERMINAL = re.compile(
    rf"^(?:in|into) {_A_TERMINAL}\b"
    rf"|\b(?:in|into|on|to) {_A_TERMINAL}(?: (?:window|tab))?"
    rf"(?: (?:in|of|on) [\w .]+?)?{_THEN}[\s.!?]*$",
    re.IGNORECASE,
)
_IN_NAMED_PLACE = re.compile(
    r"\b(?:in|into|on) (?:the|my) (?:(?:google|chrome|youtube) )?"
    r"(?:search (?:bar|box|field)|address bar|url bar|chat(?: box| window| bar)?"
    r"|message (?:box|field)|text box|title field)"
    r"(?: (?:in|on|of) [\w .]+?)?[\s.!?]*$",
    re.IGNORECASE,
)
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
_OPEN = re.compile(r"open (?P<what>.+)")
_IN_APP = re.compile(r"(?P<what>.+) in (?P<app>.+)")
_NEVER_APPS = frozenset({"close window", "quit window"})


@dataclass(frozen=True)
class RouteContext:
    apps: tuple[AppInfo, ...]
    aliases: Mapping[str, str]
    sites: tuple[Site, ...]
    front_app: AppInfo | None = None
    default_browser: AppInfo | None = None
    folders: tuple[Folder, ...] = ()
    # What the owner taught, by the misheard words. Never used to quit or to type.
    lessons: Mapping[str, Lesson] = MappingProxyType({})


def _no_match() -> RouteResult:
    return RouteResult("no_match")


def _matched(name: ActionName, args: Mapping[str, str]) -> RouteResult:
    return RouteResult("matched", (Action(name, args),))


def _app_args(app: AppInfo) -> dict[str, str]:
    args = {"bundle_id": app.bundle_id, "name": app.name}
    return args if app.path is None else {**args, "path": app.path}


def _several(
    spoken: str, name: ActionName | None = None, apps: tuple[AppInfo, ...] = ()
) -> RouteResult:
    """Offered as choices when opening or switching; quitting is never offered."""
    offered = apps if name in (ActionName.OPEN_APP, ActionName.SWITCH_APP) else ()
    choices = tuple(
        Choice(f"{app.name} ({app.path or app.bundle_id})", Action(name, _app_args(app)))
        for app in offered[:MAX_CHOICES]
        if name is not None
    )
    return RouteResult(
        "ambiguous", reason=f'More than one app is called "{spoken}".', choices=choices
    )


def _asks_for_more(rest: str) -> bool:
    return bool(_TYPE_INSTRUCTION.search(rest) or _IN_NAMED_PLACE.search(rest))


def _asks_after_a_pause(marked: str | None) -> bool:
    """"type hello", a pause, "send it": punctuation is off, so the pause is the comma."""
    found = marked and _TYPE.match(_LEADING_PLEASE.sub("", marked).strip())
    return bool(found and _TYPE_INSTRUCTION.search(found["rest"]))


def _literal(text: str, context: RouteContext, marked: str | None) -> RouteResult | None:
    """Typed text and search queries keep the words exactly as heard."""
    command = _LEADING_PLEASE.sub("", text).strip()
    if found := _TYPE.match(command):
        if _IN_TERMINAL.search(found["rest"]):
            return RouteResult("unsupported", reason=NO_TERMINAL_REASON)
        if _asks_for_more(found["rest"]) or _asks_after_a_pause(marked):
            return _no_match()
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


def _open_site(site: Site) -> RouteResult:
    return _matched(ActionName.OPEN_SITE, {"url": site.url, "name": site.names[0]})


def _site(spoken: str, context: RouteContext) -> RouteResult:
    wanted = normalize_name(spoken)
    for site in context.sites:
        if wanted in {normalize_name(name) for name in site.names}:
            return _open_site(site)
    return _no_match()


def app_names(context: RouteContext) -> list[tuple[str, AppInfo]]:
    """Every name an app can be called by, for near misses."""
    names = [(app.name, app) for app in context.apps]
    for alias in context.aliases:
        names += [(alias, app) for app in find_apps(alias, context.apps, context.aliases)]
    return names


def _near_action(name: ActionName, target: AppInfo | Site | Folder) -> tuple[str, Action]:
    if isinstance(target, AppInfo):
        return target.name, Action(name, _app_args(target))
    if isinstance(target, Site):
        return target.names[0], _open_site(target).actions[0]
    args = {"name": target.name, "path": target.path}
    return f"{target.name} folder", Action(ActionName.OPEN_FOLDER, args)


def _taught(spoken: str, context: RouteContext) -> AppInfo | Site | Folder | None:
    """What a lesson says these words mean, if that thing is still there."""
    lesson = context.lessons.get(normalize_name(spoken))
    if lesson is None:
        return None
    if lesson.kind == "app":
        return next((app for app in context.apps if app.bundle_id == lesson.target), None)
    if lesson.kind == "site":
        return next((site for site in context.sites if site.id == lesson.target), None)
    return next((f for f in context.folders if f.name == lesson.target), None)


def _found(name: ActionName, target: AppInfo | Site | Folder, spoken: str, via: str) -> RouteResult:
    _, action = _near_action(name, target)
    return RouteResult("matched", (action,), note=f'heard "{spoken}"', via=via)


def _near(spoken: str, name: ActionName, context: RouteContext) -> RouteResult:
    """No exact name: a lesson, then a clear near miss; a close call is asked about."""
    taught = _taught(spoken, context)
    if taught is not None and (name is ActionName.OPEN_APP or isinstance(taught, AppInfo)):
        return _found(name, taught, spoken, "lesson")
    names: list[tuple[str, AppInfo | Site | Folder]] = list(app_names(context))
    if name is ActionName.OPEN_APP:  # "open" also means websites and folders
        names += [(spelling, site) for site in context.sites for spelling in site.names]
        names += [(folder.name, folder) for folder in context.folders]
    ranked: tuple[Candidate[AppInfo | Site | Folder], ...] = rank(spoken, names)
    if not ranked:
        return _no_match()
    if best := pick(ranked):
        return _found(name, best.target, spoken, "fuzzy")
    choices = tuple(Choice(*_near_action(name, item.target)) for item in ranked)
    *first, last = [choice.label for choice in choices]
    asked = f"{', '.join(first)} or {last}" if first else last
    return RouteResult("ambiguous", reason=f"Did you mean {asked}?", choices=choices)


def _unknown_name(
    spoken: str, name: ActionName, context: RouteContext, *, fuzzy: bool
) -> RouteResult:
    if name is ActionName.OPEN_APP and (site := _site(spoken, context)).actions:
        return site
    if not fuzzy:
        return _no_match()
    if name is not ActionName.QUIT_APP:
        return _near(spoken, name, context)
    # Quitting is never guessed. Say so only when a name was nearly heard.
    if not rank(spoken, app_names(context)):
        return _no_match()
    return RouteResult(
        "ambiguous", reason=f'No app is called "{spoken}". To quit, say its full name.'
    )


def _app_command(text: str, context: RouteContext, *, fuzzy: bool = False) -> RouteResult:
    for pattern, name in _APP_COMMANDS:
        found = pattern.fullmatch(text)
        if not found:
            continue
        apps = find_apps(found["name"], context.apps, context.aliases)
        if len(apps) > 1:
            return _several(found["name"], name, apps)
        if not apps:
            return _unknown_name(found["name"], name, context, fuzzy=fuzzy)
        refused = quit_block_reason(apps[0]) if name is ActionName.QUIT_APP else None
        if refused:
            return RouteResult("unsupported", reason=refused)
        return _matched(name, _app_args(apps[0]))
    return _no_match()


def saved_folder(spoken: str, context: RouteContext) -> Folder | None:
    bare = spoken.removeprefix("the ").removeprefix("my ").removesuffix(" folder")
    wanted = normalize_name(bare)
    return next((f for f in context.folders if normalize_name(f.name) == wanted), None)


def _folder_command(text: str, context: RouteContext) -> RouteResult | None:
    """"open projects folder" or "open projects in vs code", for saved folders only."""
    found = _OPEN.fullmatch(text)
    if not found:
        return None
    what, app = found["what"], None
    if split := _IN_APP.fullmatch(what):
        apps = find_apps(split["app"], context.apps, context.aliases)
        if len(apps) == 1:
            what, app = split["what"], apps[0]
    folder = saved_folder(what, context)
    if folder is None:
        return None
    # An app or website of the same name wins unless "folder" or an app was said.
    if app is None and not what.endswith(" folder"):
        if find_apps(what, context.apps, context.aliases) or _site(what, context).actions:
            return None
    args = {"name": folder.name, "path": folder.path}
    if app is not None:
        args |= {"bundle_id": app.bundle_id, "app_name": app.name}
        args |= {} if app.path is None else {"app_path": app.path}
    return _matched(ActionName.OPEN_FOLDER, args)


def _tab_phrase(command: str) -> re.Match[str] | None:
    patterns = (_NEW_TAB, *(pattern for pattern, _ in _TAB_PHRASES), *_SELECT_TAB)
    return next((found for p in patterns if (found := p.fullmatch(command))), None)


def command_kind(text: str, context: RouteContext) -> Literal["fixed", "quit", "literal", "none"]:
    """What the words are, from names alone: never the front app or default browser.

    "fixed" is a whole command with exact names; "literal" holds free text.
    """
    stripped = _LEADING_PLEASE.sub("", text).strip().rstrip(_END_MARKS)
    if _TYPE.match(stripped) or _SEARCH.match(stripped):
        return "literal"
    command = _normalize(text)
    if command in _NEVER_APPS:
        return "none"
    if command in ("scroll up", "scroll down"):
        return "fixed"
    if found := _tab_phrase(command):
        browser = found["browser"]
        if browser is None:
            return "fixed"
        return "fixed" if isinstance(_browser(browser, context), AppInfo) else "none"
    if _folder_command(command, context):
        return "fixed"
    result = _app_command(command, context)
    if result.status != "matched":
        return "none"
    return "quit" if result.actions[0].name is ActionName.QUIT_APP else "fixed"


def route(
    text: str, context: RouteContext, *, marked: str | None = None, fuzzy: bool = True
) -> RouteResult:
    """`marked` is the text with commas where the speaker paused. It is never typed.

    With `fuzzy`, a name that was nearly heard right may open or switch, never quit.
    """
    if literal := _literal(text, context, marked):
        return literal
    command = _normalize(text)
    if command in _NEVER_APPS:
        return _no_match()
    if command in ("scroll up", "scroll down"):
        return _matched(ActionName.SCROLL, {"direction": command.split()[1]})
    return (
        _tab(command, context)
        or _folder_command(command, context)
        or _app_command(command, context, fuzzy=fuzzy)
    )
