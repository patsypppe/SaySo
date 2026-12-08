"""The rules router: what a transcript asks for (spec sections 4 and 5).

route() is pure. A command matches the whole utterance, never a part of it.
Anything else is "no_match", which will go to the AI agent in Milestone 3.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from urllib.parse import urlsplit
from typing import Literal

from sayso.brain.apps import find_apps, normalize_name
from sayso.brain.file_commands import file_route as file_commands
from sayso.brain.file_route import file_route as open_file_route
from sayso.brain.places import Places
from sayso.brain.files import FileSearch
from sayso.brain.followups import followup
from sayso.brain.scrolling import parse_scroll
from sayso.brain.mail import MAIL_HOST, find_draft, find_fill
from sayso.brain.fuzzy import Candidate, pick, rank
from sayso.brain.memory import Turn
from sayso.brain.everyday import parse_desktop, parse_media, parse_window, wants_earlier_copy
from sayso.brain.literal import (
    NO_TERMINAL_REASON,
    RUN_SEPARATELY_REASON,
    find_dictation,
    find_search,
    is_literal,
)
from sayso.models import Action, ActionName, AppInfo, Choice, RouteResult
from sayso.policy import is_editor
from sayso.safety import BROWSER_IDS, TERMINAL_IDS, quit_block_reason
from sayso.storage.config import Folder, Site
from sayso.storage.lessons import Lesson
from sayso.storage.routines import Routine, key_of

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
    routines: Mapping[str, Routine] = MappingProxyType({})  # by lower-case name
    terminal_typing: bool = False  # the owner allows words they speak to be typed into a terminal
    snippets: Mapping[str, str] = MappingProxyType({})  # saved text, by lower-case name
    places: Places | None = None  # files and folders in the saved folders, for file commands
    last_item: str = ""  # what the last file command acted on, for "move it to the trash"
    file_undo: bool = False  # the last command changed a file, so "undo that" takes it back
    # The folder of the project open in the code editor in front, read only when asked; "" if none.
    project: Callable[[], str] = lambda: ""


def _no_match() -> RouteResult:
    return RouteResult("no_match")


def _matched(name: ActionName, args: Mapping[str, str]) -> RouteResult:
    return RouteResult("matched", (Action(name, args),))


def _app_args(app: AppInfo) -> dict[str, str]:
    args = {"bundle_id": app.bundle_id, "name": app.name}
    return args if app.path is None else {**args, "path": app.path}


def _where(app: AppInfo) -> str:
    """The folder an app is in, short: "Applications", "~/Applications/Chrome Apps"."""
    if not app.path:
        return app.bundle_id
    folder = app.path.rsplit("/", 1)[0]
    home = folder.split("/", 3)
    if len(home) > 3 and home[1] == "Users":
        return "~/" + home[3]
    return folder.lstrip("/") or app.bundle_id


def _choice_label(app: AppInfo, offered: tuple[AppInfo, ...]) -> str:
    """Just the name, unless another choice has the same name."""
    twins = [other for other in offered if other.name.casefold() == app.name.casefold()]
    return app.name if len(twins) < 2 else f"{app.name} (in {_where(app)})"


def _several(
    spoken: str, name: ActionName | None = None, apps: tuple[AppInfo, ...] = ()
) -> RouteResult:
    """Offered as choices when opening or switching; quitting is never offered."""
    offered = (apps if name in (ActionName.OPEN_APP, ActionName.SWITCH_APP) else ())[:MAX_CHOICES]
    choices = tuple(
        Choice(_choice_label(app, offered), Action(name, _app_args(app)))
        for app in offered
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
        if found.terminal and not context.terminal_typing:
            return RouteResult("unsupported", reason=NO_TERMINAL_REASON)
        if found.terminal and found.terminal_run:
            return RouteResult("unsupported", reason=RUN_SEPARATELY_REASON)
        if found.send or found.place or found.instruction or _asks_after_a_pause(marked):
            return _no_match()
        text = found.terminal_text if found.terminal else found.text
        if not text.strip():
            return _no_match()
        front = {} if context.front_app is None else _app_args(context.front_app)
        return _matched(ActionName.TYPE_TEXT, {"text": text, "spoken": "1", **front})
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
    return open_file_route(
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
    if _everyday(command, context) is not None or _site_in_browser(command, context) is not None:
        return "fixed"
    if (routine := _routine(command, context)) is not None and routine.status == "matched":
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


# Only these may come out of a routine: opening and switching, never quitting or typing.
ROUTINE_ACTIONS = frozenset({
    ActionName.OPEN_APP, ActionName.SWITCH_APP, ActionName.OPEN_SITE, ActionName.OPEN_FOLDER,
})  # fmt: skip
_ROUTINE_ASK = re.compile(
    r"^(?:(?:run|start|launch|do|set up)\s+)?(?:(?:my|the)\s+)?(?P<name>.+)$"
)


def _routine(command: str, context: RouteContext) -> RouteResult | None:
    """A saved routine by name: each step is routed like a spoken "open ..." and anything
    that is not an opening is dropped, so a routine can never do more than open things."""
    if not context.routines:
        return None
    found = context.routines.get(command)
    if found is None and (asked := _ROUTINE_ASK.fullmatch(command)):
        found = context.routines.get(asked["name"])
    if found is None:
        return None
    inner = replace(context, routines=MappingProxyType({}))  # no routine starts a routine
    actions: list[Action] = []
    for step in found.steps:
        result = route(step, inner, fuzzy=False)
        if result.status == "matched" and all(a.name in ROUTINE_ACTIONS for a in result.actions):
            actions += result.actions
    skipped = len(found.steps) - len(actions)
    if not actions:
        return RouteResult("unsupported", reason=f'Nothing in "{found.name}" can be opened now.')
    note = "" if not skipped else f"{skipped} step{'s' if skipped > 1 else ''} not found"
    return RouteResult("matched", tuple(actions), note=note)


_SNIPPET = re.compile(
    r"(?:type|insert|paste|enter|put in) (?:my (?P<mine>.+?)|(?:the )?(?P<named>.+?) snippet)"
)


def _snippet(command: str, context: RouteContext) -> RouteResult | None:
    """"type my address": saved text. Only "my NAME" or "the NAME snippet", so ordinary
    dictation such as "type address line" is still typed as heard."""
    if not context.snippets or (found := _SNIPPET.fullmatch(command)) is None:
        return None
    text = context.snippets.get(found["mine"] or found["named"])
    if text is None:
        return None
    front = {} if context.front_app is None else _app_args(context.front_app)
    return _matched(ActionName.TYPE_TEXT, {"text": text, **front})


def _everyday(command: str, context: RouteContext) -> RouteResult | None:
    """Windows, desktops, media keys and an earlier copy: whole phrases only."""
    front = context.front_app
    if (place := parse_window(command)) is not None and front is not None:
        return _matched(ActionName.ARRANGE_WINDOW, {"place": place, **_app_args(front)})
    if (direction := parse_desktop(command)) is not None:
        return _matched(ActionName.SWITCH_DESKTOP, {"direction": direction})
    if (key := parse_media(command)) is not None:
        return _matched(ActionName.MEDIA_KEY, {"key": key})
    if wants_earlier_copy(command) and front is not None:
        return _matched(ActionName.PASTE_EARLIER, {"back": "1", **_app_args(front)})
    return None


def _site_in_browser(command: str, context: RouteContext) -> RouteResult | None:
    """"open github in safari": a saved website in a browser that was named."""
    found = _OPEN.fullmatch(command)
    split = _IN_APP.fullmatch(found["what"]) if found else None
    if split is None:
        return None
    site = _site(split["what"], context)
    browsers = [a for a in find_apps(split["app"], context.apps, context.aliases) if a.bundle_id in BROWSER_IDS]
    if not site.actions or len(browsers) != 1:
        return None
    browser = browsers[0]
    args = {**site.actions[0].args, "bundle_id": browser.bundle_id, "app_name": browser.name}
    args |= {} if browser.path is None else {"app_path": browser.path}
    return _matched(ActionName.OPEN_SITE, args)


_PRESS_RETURN = re.compile(
    r"(?:press|hit|push) (?:the )?(?:enter|return)(?: key)?|(?:run|execute) (?:it|that|the command)"
)


def _press_return(command: str, context: RouteContext) -> RouteResult | None:
    """"press enter" in a terminal, only when the owner allowed typing into terminals. In any
    other app the words are left to the assistant, as before."""
    front = context.front_app
    if not context.terminal_typing or front is None or not _PRESS_RETURN.fullmatch(command):
        return None
    if front.bundle_id not in TERMINAL_IDS and not is_editor(front):
        return None
    return _matched(ActionName.PRESS_RETURN, _app_args(front))


def _may_be_writing_mail(front: AppInfo | None) -> bool:
    """"subject to change" in Word is not a mail field: only a mail app or a browser may fill."""
    return front is not None and (front.bundle_id in BROWSER_IDS or front.bundle_id in MAIL_APP_IDS)


def route(
    text: str, context: RouteContext, *, marked: str | None = None, fuzzy: bool = True
) -> RouteResult:
    """`marked` is the text with commas where the speaker paused. It is never typed.

    With `fuzzy`, a name that was nearly heard right may open or switch, never quit.
    """
    if (snippet := _snippet(_normalize(text), context)) is not None:
        return snippet
    if literal := _literal(text, context, marked):
        return literal
    command = _normalize(text)
    if command in _NEVER_APPS:
        return _no_match()
    if (scrolled := parse_scroll(command)) is not None:
        args = {"direction": scrolled.direction}
        args |= {} if scrolled.amount == "page" else {"amount": scrolled.amount}
        args |= {"pane": scrolled.pane} if scrolled.pane else {}
        return _matched(ActionName.SCROLL, args)
    if (everyday := _everyday(command, context)) is not None:
        return everyday
    if (on_files := file_commands(text, command, context)) is not None:
        return on_files
    if (returned := _press_return(command, context)) is not None:
        return returned
    if (key := followup(command, context.front_app, context.last)) and context.front_app:
        return _matched(key[0], {**_app_args(context.front_app), **key[1]})
    if (routine := _routine(command, context)) is not None:
        return routine
    if (mail := _mail(text, context)) is not None:
        return mail
    if (opened := _open_file(command, context)) is not None:
        return opened
    if (in_browser := _site_in_browser(command, context)) is not None:
        return in_browser
    return (
        _tab(command, context)
        or _folder_command(command, context)
        or _go_to(command, context)
        or _app_command(command, context, fuzzy=fuzzy)
    )
