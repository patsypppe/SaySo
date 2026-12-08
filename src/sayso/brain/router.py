"""The rules router: what a transcript asks for (spec sections 4 and 5).

route() is pure. A command matches the whole utterance, never a part of it.
Anything else is "no_match", which will go to the AI agent in Milestone 3.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import urlsplit
from typing import Literal

from sayso.brain.apps import find_apps, normalize_name
from sayso.brain.file_route import file_route
from sayso.brain.files import FileSearch
from sayso.brain.followups import followup
from sayso.brain.scrolling import parse_scroll
from sayso.brain.mail import MAIL_HOST, find_draft, find_fill
from sayso.brain.fuzzy import Candidate, pick, rank
from sayso.brain.memory import Turn
from sayso.brain.literal import (
    NO_TERMINAL_REASON,
    find_dictation,
    find_search,
    is_literal,
)
from sayso.models import Action, ActionName, AppInfo, Choice, RouteResult
from sayso.safety import BROWSER_IDS, quit_block_reason
from sayso.storage.config import Folder, Site
from sayso.storage.lessons import Lesson

NO_BROWSER_REASON = 'No browser to use. Say which one, such as "new tab in Chrome".'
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
MAIL_APP_IDS = frozenset({"com.apple.mail", "com.microsoft.Outlook"})
_NEVER_APPS = frozenset({"quit window"})  # "close window" is a key press now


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
    last: Turn | None = None  # the latest command, if it was recent
    files: FileSearch | None = None  # searches the saved folders, never anywhere else
    prefer: Callable[[], str] = lambda: ""  # the current project's name, for breaking ties
    running: tuple[str, ...] = ()  # names of the apps running now, for the assistant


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


def _asks_after_a_pause(marked: str | None) -> bool:
    """"type hello", a pause, "send it": punctuation is off, so the pause is the comma."""
    found = marked and find_dictation(marked)
    return bool(found and (found.send or found.instruction))


def _literal(text: str, context: RouteContext, marked: str | None) -> RouteResult | None:
    """Typed text and search queries keep the words exactly as heard."""
    if found := find_dictation(text):
        if not found.whole:
            return None  # "... and type X": the assistant acts, but X is fixed by code
        if found.terminal:
            return RouteResult("unsupported", reason=NO_TERMINAL_REASON)
        if found.send or found.place or found.instruction or _asks_after_a_pause(marked):
            return _no_match()
        front = {} if context.front_app is None else _app_args(context.front_app)
        return _matched(ActionName.TYPE_TEXT, {"text": found.text, **front})
    if query := find_search(text):
        return _matched(ActionName.SEARCH_GOOGLE, {"query": query})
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


_GO_TO = re.compile(r"^(?:(?:now|then|and) )?(?:go|navigate|jump|take me) to (?:the )?(?P<name>.+)$")


def _go_to(command: str, context: RouteContext) -> RouteResult | None:
    """"go to youtube" is "open youtube", but only for a name that exactly matches something."""
    found = _GO_TO.fullmatch(command)
    if found is None:
        return None
    opened = f"open {found['name']}"
    for result in (_folder_command(opened, context), _app_command(opened, context)):
        if result is not None and result.status == "matched":
            return result
    return None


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


def _open_file(command: str, context: RouteContext) -> RouteResult | None:
    return file_route(
        command, apps=context.apps, aliases=context.aliases, folders=context.folders,
        front_app=context.front_app, files=context.files, prefer=context.prefer(),
    )


def _tab_phrase(command: str) -> re.Match[str] | None:
    patterns = (_NEW_TAB, *(pattern for pattern, _ in _TAB_PHRASES), *_SELECT_TAB)
    return next((found for p in patterns if (found := p.fullmatch(command))), None)


def command_kind(text: str, context: RouteContext) -> Literal["fixed", "quit", "literal", "none"]:
    """What the words are, from names alone: never the front app or default browser.

    "fixed" is a whole command with exact names; "literal" holds free text.
    """
    if is_literal(text):
        return "literal"
    command = _normalize(text)
    if command in _NEVER_APPS:
        return "none"
    if parse_scroll(command) is not None:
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


def _mail(text: str, context: RouteContext) -> RouteResult | None:
    """A draft to an address, or one field of the draft that is open. Never sends."""
    if (draft := find_draft(text)) is not None:
        if not any(urlsplit(site.url).hostname == MAIL_HOST for site in context.sites):
            return None  # only Gmail is known; the assistant can try other mail
        args = {"to": draft.to, "subject": draft.subject, "body": draft.body}
        return _matched(ActionName.COMPOSE_MAIL, args)
    if (fill := find_fill(text)) is not None and _may_be_writing_mail(context.front_app):
        return _matched(ActionName.FILL_FIELD, {"field": fill.field, "text": fill.text})
    return None


def _may_be_writing_mail(front: AppInfo | None) -> bool:
    """"subject to change" in Word is not a mail field: only a mail app or a browser may fill."""
    return front is not None and (front.bundle_id in BROWSER_IDS or front.bundle_id in MAIL_APP_IDS)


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
    if (scrolled := parse_scroll(command)) is not None:
        args = {"direction": scrolled.direction}
        return _matched(ActionName.SCROLL, args | ({} if scrolled.amount == "page" else {"amount": scrolled.amount}))
    if (key := followup(command, context.front_app, context.last)) and context.front_app:
        return _matched(key[0], {**_app_args(context.front_app), **key[1]})
    if (mail := _mail(text, context)) is not None:
        return mail
    if (opened := _open_file(command, context)) is not None:
        return opened
    return (
        _tab(command, context)
        or _folder_command(command, context)
        or _go_to(command, context)
        or _app_command(command, context, fuzzy=fuzzy)
    )
