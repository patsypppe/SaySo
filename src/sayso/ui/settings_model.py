"""What the settings screen shows and may change. No macOS imports.

The page sends small messages. Each is checked here: only the settings listed
below can change, and never the model's address, key or the hotkey.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from sayso.brain.suggestions import suggest
from sayso.models import AppInfo
from sayso.policy import OWN_ID, SCRIPT_APP_IDS
from sayso.safety import NO_PAGE_TYPING_IDS, TERMINAL_IDS, url_block_reason
from sayso.storage.config import Config, Folder, Site, save_config
from sayso.storage.history import HistoryStore, Tokens, UsageMeter
from sayso.storage.lessons import LessonStore
from sayso.storage.live import LiveConfig
from sayso.storage.routines import Routine, RoutineError, RoutineStore, parse_steps
from sayso.storage.snippets import MAX_TEXT_CHARS as MAX_SNIPPET_CHARS
from sayso.storage.snippets import Snippet, SnippetError, SnippetStore
from sayso.ui.permissions import PermissionRow

SWITCHES = (
    "agent_enabled",
    "smart_pause",
    "screen_reading",
    "block_permanent_delete",
    "block_code_run",
    "allow_terminal_typing",
    "code_mode",
    "clipboard_history",
    "clock_timers",
    "reminders_app",
    "saved_sites_only",
    "keep_history",
    "learn_corrections",
    "custom_speech_model",
    "whisper_speech",
    "speak_results",
)
CHOICES: Mapping[str, tuple[str, ...]] = {
    "listen_mode": ("toggle", "hold"),
    "overlay_position": ("bottom", "top"),
    "token_display": ("off", "menu_bar", "menu_bar_and_panel"),
    "language": ("en-US", "en-GB", "en-IN", "en-AU"),
}
# Lowest, highest, and whether only whole numbers make sense.
RANGES: Mapping[str, tuple[float, float, bool]] = {
    "pause_s": (0.5, 5.0, False),
    "max_recording_s": (5, 60, True),  # Apple may end one recognition after about a minute
    "result_linger_s": (1, 15, True),
    "agent_max_tool_calls": (1, 30, True),
    "agent_command_timeout_s": (10, 180, True),
    "scroll_pixels": (100, 2000, True),
}
MAX_NAME_CHARS = 60
MAX_URL_CHARS = 500
MAX_ITEMS = 100


class SettingsError(Exception):
    """A sentence that is safe to show on the page."""


def _text(message: Mapping[str, object], name: str, limit: int = MAX_NAME_CHARS) -> str:
    value = message.get(name)
    if not isinstance(value, str):
        raise SettingsError("Fill in every box.")
    text = " ".join(value.split())
    if not text or len(text) > limit or not text.isprintable():
        raise SettingsError("Fill in every box with ordinary text.")
    return text


def _set(config: Config, message: Mapping[str, object]) -> Config:
    key, value = message.get("key"), message.get("value")
    if key in SWITCHES and type(value) is bool:
        return replace(config, **{str(key): value})
    if key in CHOICES and value in CHOICES[str(key)]:
        return replace(config, **{str(key): value})
    if key in RANGES and type(value) in (int, float):
        low, high, whole = RANGES[str(key)]
        if low <= value <= high and (not whole or value == int(value)):  # type: ignore[operator, arg-type]
            number = int(value) if str(key) in ("agent_max_tool_calls", "scroll_pixels") else value
            return replace(config, **{str(key): number})
    raise SettingsError("That value is not allowed.")


def _app(config: Config, message: Mapping[str, object]) -> Config:
    bundle_id, allowed = _text(message, "bundle_id", 200), message.get("allowed")
    if type(allowed) is not bool:
        raise SettingsError("That value is not allowed.")
    others = tuple(item for item in config.blocked_apps if item != bundle_id)
    return replace(config, blocked_apps=others if allowed else (*others, bundle_id))


def _typing_app(config: Config, message: Mapping[str, object]) -> Config:
    """Let SaySo type on the page of an app (Word, Pages) that macOS shows as no text field."""
    bundle_id, allowed = _text(message, "bundle_id", 200), message.get("allowed")
    if type(allowed) is not bool:
        raise SettingsError("That value is not allowed.")
    if allowed and bundle_id in NO_PAGE_TYPING_IDS:
        raise SettingsError("SaySo never types on the page of a browser, terminal or script app.")
    others = tuple(item for item in config.typing_apps if item != bundle_id)
    return replace(config, typing_apps=(*others, bundle_id) if allowed else others)


def _add_site(config: Config, message: Mapping[str, object]) -> Config:
    name = _text(message, "name")
    url = _text(message, "url", MAX_URL_CHARS)
    if "://" not in url:
        url = f"https://{url}"
    if url_block_reason(url):
        raise SettingsError("Websites need a plain https address.")
    if len(config.sites) >= MAX_ITEMS:
        raise SettingsError("That is too many websites.")
    if any(name.casefold() == n.casefold() for site in config.sites for n in site.names):
        raise SettingsError("A website already has that name.")
    taken = {site.id for site in config.sites}
    number = 1
    while f"site{number}" in taken:
        number += 1
    return replace(config, sites=(*config.sites, Site(f"site{number}", (name,), url)))


def _remove_site(config: Config, message: Mapping[str, object]) -> Config:
    wanted = _text(message, "id", 200)
    return replace(config, sites=tuple(s for s in config.sites if s.id != wanted))


def _add_alias(config: Config, message: Mapping[str, object]) -> Config:
    spoken, app = _text(message, "spoken"), _text(message, "app")
    if len(config.aliases) >= MAX_ITEMS:
        raise SettingsError("That is too many nicknames.")
    kept = {k: v for k, v in config.aliases.items() if k.casefold() != spoken.casefold()}
    return replace(config, aliases={**kept, spoken: app})


def _remove_alias(config: Config, message: Mapping[str, object]) -> Config:
    wanted = _text(message, "spoken", 200)
    return replace(config, aliases={k: v for k, v in config.aliases.items() if k != wanted})


def _remove_folder(config: Config, message: Mapping[str, object]) -> Config:
    wanted = _text(message, "name", 200)
    return replace(config, folders=tuple(f for f in config.folders if f.name != wanted))


CHANGES: Mapping[str, Callable[[Config, Mapping[str, object]], Config]] = {
    "set": _set,
    "app": _app,
    "typing_app": _typing_app,
    "add_site": _add_site,
    "remove_site": _remove_site,
    "add_alias": _add_alias,
    "remove_alias": _remove_alias,
    "remove_folder": _remove_folder,
}


def apply(config: Config, message: object) -> Config:
    """The settings after one change. SettingsError if it is not allowed."""
    if not isinstance(message, dict):
        raise SettingsError("SaySo did not understand that.")
    change = CHANGES.get(str(message.get("type")))
    if change is None:
        raise SettingsError("SaySo did not understand that.")
    return change(config, message)


def add_folder(config: Config, path: str) -> Config:
    """Named after the folder itself, so it can be said aloud."""
    if any(folder.path == path for folder in config.folders):
        return config
    if len(config.folders) >= MAX_ITEMS:
        raise SettingsError("That is too many folders.")
    base = " ".join(Path(path).name.replace("_", " ").replace("-", " ").split()) or "Folder"
    taken = {folder.name.casefold() for folder in config.folders}
    name, number = base, 2
    while name.casefold() in taken:
        name, number = f"{base} {number}", number + 1
    return replace(config, folders=(*config.folders, Folder(name, path)))


class SettingsService:
    def __init__(
        self,
        live: LiveConfig,
        path: Path,
        *,
        apps: Callable[[], tuple[AppInfo, ...]],
        permissions: Callable[[], list[PermissionRow]],
        pick_folder: Callable[[], str | None],
        transcripts_on: Callable[[], bool],
        set_transcripts: Callable[[bool], None],
        delete_transcripts: Callable[[], None],
        open_logs: Callable[[], None],
        request_permission: Callable[[str], None],
        on_change: Callable[[Config, Config], None],
        locked: str | None,
        model_ready: bool,
        history: HistoryStore | None = None,
        usage: UsageMeter | None = None,
        lessons: LessonStore | None = None,
        routines: RoutineStore | None = None,
        snippets: SnippetStore | None = None,
    ) -> None:
        self._live = live
        self._path = path
        self._apps = apps
        self._permissions = permissions
        self._pick_folder = pick_folder
        self._transcripts_on = transcripts_on
        self._set_transcripts = set_transcripts
        self._delete_transcripts = delete_transcripts
        self._open_logs = open_logs
        self._request_permission = request_permission
        self._on_change = on_change
        self._locked = locked  # set when config.json could not be trusted
        self._model_ready = model_ready
        self._history = history
        self._usage = usage
        self._lessons = lessons
        self._routines = routines
        self._snippets = snippets
        self._error = ""

    def handle(self, raw: str) -> dict[str, Any]:
        """One message from the page; returns what the page should now show."""
        self._error = ""
        try:
            self._dispatch(json.loads(raw))
        except SettingsError as error:
            self._error = str(error)
        except (ValueError, RecursionError):
            self._error = "SaySo did not understand that."
        except OSError:
            self._error = "The change could not be saved."
        return self.state()

    def _dispatch(self, message: object) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ready":
            return
        if kind == "transcripts" and type(message.get("on")) is bool:  # type: ignore[union-attr]
            self._set_transcripts(message["on"])  # type: ignore[index]
        elif kind == "delete_transcripts":
            self._delete_transcripts()
        elif kind == "clear_history":
            if self._history is not None:
                self._history.clear()
        elif kind == "remove_lesson":
            self._remove_lesson(_text(message, "heard"))  # type: ignore[arg-type]
        elif kind == "clear_lessons":
            if self._lessons is not None:
                self._lessons.clear()
        elif kind == "add_routine":
            self._add_routine(message)  # type: ignore[arg-type]
        elif kind == "remove_routine":
            self._remove_routine(_text(message, "name"))  # type: ignore[arg-type]
        elif kind == "clear_routines":
            if self._routines is not None:
                self._routines.clear()
        elif kind == "add_snippet":
            self._add_snippet(message)  # type: ignore[arg-type]
        elif kind == "remove_snippet":
            if self._snippets is not None and not self._snippets.remove(_text(message, "name")):  # type: ignore[arg-type]
                raise SettingsError("The change could not be saved.")
        elif kind == "clear_snippets":
            if self._snippets is not None:
                self._snippets.clear()
        elif kind == "open_logs":
            self._open_logs()
        elif kind == "permission":
            self._request_permission(_text(message, "name"))  # type: ignore[arg-type]
        elif kind == "add_folder":
            self._check_unlocked()
            if path := self._pick_folder():
                self._save(add_folder(self._live.current, path))
        else:
            self._check_unlocked()
            self._save(apply(self._live.current, message))

    def _remove_lesson(self, heard: str) -> None:
        if self._lessons is None:
            return
        if self._lessons.warning:
            raise SettingsError("Choose Forget all to start the lessons again.")
        if not self._lessons.remove(heard):
            raise SettingsError("The change could not be saved.")

    def _add_routine(self, message: Mapping[str, object]) -> None:
        store = self._routines
        if store is None:
            return
        if store.warning:
            raise SettingsError("Choose Forget all to start the routines again.")
        steps = message.get("steps")
        if not isinstance(steps, str) or len(steps) > 2000:
            raise SettingsError("List the apps, websites or folders to open.")
        try:
            kept = store.add(Routine(_text(message, "name"), parse_steps(steps)))
        except RoutineError as error:
            raise SettingsError(str(error)) from None
        if not kept:
            self._rejected_routine(Routine(_text(message, "name"), parse_steps(steps)))

    @staticmethod
    def _rejected_routine(routine: Routine) -> None:
        """The store only says no; say why, using the same checks."""
        from sayso.storage.routines import checked

        try:
            checked(routine)
        except RoutineError as error:
            raise SettingsError(str(error)) from None
        raise SettingsError("The routine could not be saved.")

    def _add_snippet(self, message: Mapping[str, object]) -> None:
        if self._snippets is None:
            return
        text = message.get("text")
        if not isinstance(text, str) or len(text) > MAX_SNIPPET_CHARS:
            raise SettingsError(f"A snippet is between 1 and {MAX_SNIPPET_CHARS} characters.")
        try:
            self._snippets.add(Snippet(_text(message, "name"), text))
        except SnippetError as error:
            raise SettingsError(str(error)) from None

    def _remove_routine(self, name: str) -> None:
        if self._routines is None:
            return
        if self._routines.warning:
            raise SettingsError("Choose Forget all to start the routines again.")
        if not self._routines.remove(name):
            raise SettingsError("The change could not be saved.")

    def _check_unlocked(self) -> None:
        if self._locked:
            raise SettingsError("Fix config.json first, so nothing in it is lost.")

    def _save(self, new: Config) -> None:
        old = self._live.current
        if new == old:
            return
        save_config(new, self._path)  # saved first: what runs always matches the file
        self._live.current = new
        self._on_change(old, new)

    def state(self) -> dict[str, Any]:
        config = self._live.current
        numbers = {key: getattr(config, key) for key in RANGES}
        return {
            "settings": {
                **{key: getattr(config, key) for key in (*SWITCHES, *CHOICES)},
                **numbers,
            },
            "ranges": {key: [low, high] for key, (low, high, _) in RANGES.items()},
            "apps": self._app_rows(config),
            "folders": [{"name": f.name, "path": f.path} for f in config.folders],
            "sites": [{"id": s.id, "name": s.names[0], "url": s.url} for s in config.sites],
            "aliases": [{"spoken": k, "app": v} for k, v in sorted(config.aliases.items())],
            "permissions": [
                {
                    "name": str(row.permission),
                    "title": row.title,
                    "why": row.why,
                    "granted": row.action is None,
                    "action": row.action or "",
                }
                for row in self._permissions()
            ],
            "transcripts": self._transcripts_on(),
            "history": [] if self._history is None else list(self._history.entries()),
            "usage": self._usage_rows(),
            "lessons": [
                {"heard": item.heard, "meant": item.meant}
                for item in (() if self._lessons is None else self._lessons.all())
            ],
            "routines": [
                {"name": item.name, "steps": list(item.steps)}
                for item in (() if self._routines is None else self._routines.all())
            ],
            "snippets": [
                {"name": item.name, "text": item.text}
                for item in (() if self._snippets is None else self._snippets.all())
            ],
            "snippets_warning": "" if self._snippets is None else self._snippets.warning or "",
            "suggestions": [] if self._history is None else suggest(self._history.entries()),
            "routines_warning": "" if self._routines is None else self._routines.warning or "",
            "lessons_warning": "" if self._lessons is None else self._lessons.warning or "",
            "model": {"name": config.agent_model, "ready": self._model_ready},
            "locked": self._locked or "",
            "error": self._error,
        }

    def _usage_rows(self) -> dict[str, dict[str, int]]:
        meter = self._usage
        spans = {
            "today": Tokens() if meter is None else meter.last_days(1),
            "week": Tokens() if meter is None else meter.last_days(7),
            "all": Tokens() if meter is None else meter.all_time(),
        }
        return {
            name: {"input": t.input, "output": t.output, "total": t.total, "requests": t.requests}
            for name, t in spans.items()
        }

    def _app_rows(self, config: Config) -> list[dict[str, Any]]:
        by_id: dict[str, AppInfo] = {}
        for app in self._apps():
            by_id.setdefault(app.bundle_id, app)
        by_id.pop(OWN_ID, None)
        return [
            {
                "bundle_id": app.bundle_id,
                "name": app.name,
                "allowed": app.bundle_id not in config.blocked_apps,
                "page": app.bundle_id in config.typing_apps,
                "terminal": app.bundle_id in TERMINAL_IDS,
                "script": app.bundle_id in SCRIPT_APP_IDS,
            }
            for app in sorted(by_id.values(), key=lambda a: a.name.casefold())
        ]
