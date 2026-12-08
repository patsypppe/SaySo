"""Load and save config.json. The file never holds secrets.

A file that cannot be trusted is never overwritten: defaults are used and the
caller gets a warning to show. Warnings never repeat values from the file.
"""

import json
import os
import stat
import tempfile
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from sayso.safety import is_safe_base_url

MAX_FILE_BYTES = 1_000_000
MAX_NUMBER = 1_000_000
MAX_NAMED_UNKNOWN_KEYS = 5
MAX_KEY_CHARS = 40
# Invisible, but part of normal spelling in some languages.
JOINERS = frozenset("\u200c\u200d")


@dataclass(frozen=True)
class Site:
    id: str
    names: tuple[str, ...]
    url: str


@dataclass(frozen=True)
class Folder:
    name: str
    path: str


def _default_sites() -> tuple[Site, ...]:
    urls = {
        "youtube": "https://www.youtube.com",
        "gmail": "https://mail.google.com",
        "github": "https://github.com",
    }
    return tuple(Site(name, (name,), url) for name, url in urls.items())


@dataclass(frozen=True)
class Config:
    hotkey: str = "right_option"
    listen_mode: str = "toggle"  # tap to start and stop; "hold" is press and hold
    pause_s: float = 1.5  # in toggle mode, this long without new words runs them
    min_press_ms: int = 250
    audio_tail_ms: int = 150
    max_recording_s: float = 30.0
    speech_timeout_s: float = 2.0
    agent_model: str = "claude-haiku-5-5"
    agent_effort: str = "low"
    agent_max_tool_calls: int = 30  # long tasks, such as working through an editor, need room
    agent_command_timeout_s: float = 120.0  # 30 steps at a few seconds each fit in this
    agent_request_timeout_s: float = 15.0
    language: str = "en-US"
    aliases: Mapping[str, str] = field(
        default_factory=lambda: {"chrome": "Google Chrome"}
    )
    sites: tuple[Site, ...] = field(default_factory=_default_sites)
    scroll_pixels: int = 500
    app_front_timeout_s: float = 10.0
    app_quit_timeout_s: float = 5.0
    agent_base_url: str = ""  # an OpenAI-compatible address; empty means no model
    # What the owner lets SaySo do. See policy.py.
    blocked_apps: tuple[str, ...] = ()
    # Apps whose page is not a text field to macOS (Word, Pages): typing is allowed there.
    typing_apps: tuple[str, ...] = ("com.microsoft.Word", "com.apple.iWork.Pages")
    folders: tuple[Folder, ...] = ()
    agent_enabled: bool = True
    smart_pause: bool = True  # wait longer or less long depending on the words
    screen_reading: bool = True
    learn_corrections: bool = True  # "no, I meant X" teaches a name
    custom_speech_model: bool = False  # experiment: Apple's recogniser taught your phrases
    whisper_speech: bool = False  # the finished command's audio goes to the model service's whisper
    speak_results: bool = False  # say a short sentence when a command is done
    keep_history: bool = True  # the owner's words, on this Mac, for the History page
    block_permanent_delete: bool = True
    block_code_run: bool = True
    allow_terminal_typing: bool = False  # words the owner speaks may be typed into a terminal
    code_mode: bool = False  # Code Mode on from the start; only the owner switches it on
    clipboard_history: bool = True  # the last few copies, in memory only, for "paste the one before"
    clock_timers: bool = False  # plain timers run the owner's "SaySo Timer" shortcut for Clock
    reminders_app: bool = True  # "remind me to…" goes to the Reminders app
    saved_sites_only: bool = False
    overlay_position: str = "bottom"  # or "top"
    token_display: str = "menu_bar"  # "off", "menu_bar" or "menu_bar_and_panel"
    result_linger_s: float = 3.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))
        object.__setattr__(self, "sites", tuple(self.sites))
        object.__setattr__(self, "blocked_apps", tuple(self.blocked_apps))
        object.__setattr__(self, "typing_apps", tuple(self.typing_apps))
        object.__setattr__(self, "folders", tuple(self.folders))


@dataclass(frozen=True)
class LoadResult:
    config: Config
    warning: str | None = None


def _is_visible_or_space(char: str) -> bool:
    return char.isprintable() or unicodedata.category(char) == "Zs"


def _text(value: object) -> str:
    """Text with the surrounding spaces removed and nothing hidden inside."""
    if not isinstance(value, str):
        raise ValueError("expected text")  # noqa: TRY004
    text = value.strip()
    visible = [char for char in text if char not in JOINERS]
    # A hidden character would stop a name from ever matching, with no clue why.
    # This also rejects lone surrogates, which cannot be saved.
    if not visible or not all(map(_is_visible_or_space, visible)):
        raise ValueError("expected text without hidden or control characters")
    return text


clean_text = _text  # lessons.json keeps to the same rules


def _listen_mode(value: object) -> str:
    if value not in ("toggle", "hold"):
        raise ValueError("expected toggle or hold")
    return str(value)


def _whole_number(minimum: int) -> Callable[[object], int]:
    def check(value: object) -> int:
        # type() rather than isinstance(): true and false are not numbers here.
        if type(value) is not int or not minimum <= value <= MAX_NUMBER:
            raise ValueError("expected a whole number in range")
        return value

    return check


def _seconds(value: object) -> float:
    # The range comparison is False for NaN and safe for very large integers.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a number")  # noqa: TRY004
    if not 0 < value <= MAX_NUMBER:
        raise ValueError("expected a positive number")
    return float(value)


def _aliases(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("expected an object")  # noqa: TRY004
    aliases = {_text(spoken): _text(app) for spoken, app in value.items()}
    spoken_forms = {" ".join(spoken.split()).casefold() for spoken in aliases}
    if len(spoken_forms) != len(value):
        raise ValueError("two aliases differ only by case or spaces")
    return aliases


def _https_url(value: object) -> str:
    # A URL is opened unchanged, so it is checked as written, not trimmed.
    if not isinstance(value, str) or not value.startswith("https://"):
        raise ValueError("expected an https URL")
    url = value
    if any(char.isspace() or not char.isprintable() for char in url):
        raise ValueError("URL has spaces or control characters")
    parts = urlsplit(url)
    _ = parts.port  # raises ValueError for a port that is not a number
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise ValueError("URL needs a host and no user name or password")
    return url


def _base_url(value: object) -> str:
    if value == "":
        return ""
    if not isinstance(value, str) or not is_safe_base_url(value):
        raise ValueError("expected an https address")
    return value


def _site(value: object) -> Site:
    if not isinstance(value, dict) or set(value) != {"id", "names", "url"}:
        raise ValueError("a site needs exactly id, names and url")
    names = value["names"]
    if not isinstance(names, list) or not names:
        raise ValueError("a site needs a list of names")
    return Site(
        _text(value["id"]),
        tuple(_text(name) for name in names),
        _https_url(value["url"]),
    )


def _sites(value: object) -> tuple[Site, ...]:
    if not isinstance(value, list):
        raise ValueError("expected a list")  # noqa: TRY004
    sites = tuple(_site(item) for item in value)
    if len({site.id for site in sites}) != len(sites):
        raise ValueError("duplicate site id")
    return sites


def _flag(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError("expected true or false")
    return value


def _token_display(value: object) -> str:
    if value not in ("off", "menu_bar", "menu_bar_and_panel"):
        raise ValueError("expected off, menu_bar or menu_bar_and_panel")
    return str(value)


def _position(value: object) -> str:
    if value not in ("bottom", "top"):
        raise ValueError("expected bottom or top")
    return str(value)


def _blocked_apps(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError("expected a list")  # noqa: TRY004
    return tuple(dict.fromkeys(_text(item) for item in value))


def _folder(value: object) -> Folder:
    if not isinstance(value, dict) or set(value) != {"name", "path"}:
        raise ValueError("a folder needs exactly name and path")
    path = value["path"]
    if not isinstance(path, str) or not path.startswith("/") or "\0" in path:
        raise ValueError("a folder needs a full path")
    return Folder(_text(value["name"]), path)


def _folders(value: object) -> tuple[Folder, ...]:
    if not isinstance(value, list):
        raise ValueError("expected a list")  # noqa: TRY004
    folders = tuple(_folder(item) for item in value)
    if len({folder.name.casefold() for folder in folders}) != len(folders):
        raise ValueError("two folders have the same name")
    return folders


# Settings older versions saved, dropped quietly: "code_mode_auto" turned Code Mode on by itself.
RETIRED = frozenset({"code_mode_auto"})
VALIDATORS: Mapping[str, Callable[[object], object]] = MappingProxyType(
    {
        "hotkey": _text,
        "min_press_ms": _whole_number(0),
        "audio_tail_ms": _whole_number(0),
        "max_recording_s": _seconds,
        "speech_timeout_s": _seconds,
        "agent_model": _text,
        "agent_effort": _text,
        "agent_max_tool_calls": _whole_number(1),
        "agent_command_timeout_s": _seconds,
        "agent_request_timeout_s": _seconds,
        "listen_mode": _listen_mode,
        "pause_s": _seconds,
        "language": _text,
        "aliases": _aliases,
        "sites": _sites,
        "scroll_pixels": _whole_number(1),
        "app_front_timeout_s": _seconds,
        "app_quit_timeout_s": _seconds,
        "agent_base_url": _base_url,
        "blocked_apps": _blocked_apps,
        "typing_apps": _blocked_apps,  # the same shape: a list of app ids
        "folders": _folders,
        "agent_enabled": _flag,
        "smart_pause": _flag,
        "screen_reading": _flag,
        "keep_history": _flag,
        "custom_speech_model": _flag,
        "whisper_speech": _flag,
        "speak_results": _flag,
        "learn_corrections": _flag,
        "block_permanent_delete": _flag,
        "block_code_run": _flag,
        "allow_terminal_typing": _flag,
        "code_mode": _flag,
        "clipboard_history": _flag,
        "clock_timers": _flag,
        "reminders_app": _flag,
        "saved_sites_only": _flag,
        "overlay_position": _position,
        "token_display": _token_display,
        "result_linger_s": _seconds,
    }
)


def default_config_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "config.json"


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("a key appears twice")
    return result


# Lists that only ever take something away from SaySo: a damaged one keeps its readable items.
LISTS_TO_SALVAGE = frozenset({"blocked_apps"})


def _readable_items(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(dict.fromkeys(item for item in value if isinstance(item, str) and 0 < len(item) <= 200))


def _defaults(problem: str) -> LoadResult:
    return LoadResult(Config(), f"config.json: {problem}. Using default settings.")


def _create_default_file(path: Path) -> LoadResult:
    if path.is_symlink():
        return _defaults("it is a link to a missing file")
    try:
        save_config(Config(), path)
    except OSError as error:
        return _defaults(f"could not create it ({type(error).__name__})")
    return LoadResult(Config())


def _parse(data: bytes) -> LoadResult:
    try:
        # utf-8-sig accepts the byte order mark some editors add.
        raw = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        return _defaults("it is not valid JSON")
    if not isinstance(raw, dict):
        return _defaults("it must hold a JSON object")

    values: dict[str, Any] = {}
    ignored: list[str] = []
    for item in fields(Config):
        if item.name not in raw:
            continue
        try:
            values[item.name] = VALIDATORS[item.name](raw[item.name])
        except ValueError:
            ignored.append(item.name)
            if item.name in LISTS_TO_SALVAGE:  # a damaged list keeps what can be read
                values[item.name] = _readable_items(raw[item.name])

    unknown = [key for key in raw if key not in VALIDATORS and key not in RETIRED]
    problems = []
    if ignored:
        problems.append(f"ignored invalid values for {', '.join(ignored)}; using defaults for them")
    if unknown:
        named = ", ".join(ascii(key[:MAX_KEY_CHARS]) for key in unknown[:MAX_NAMED_UNKNOWN_KEYS])
        problems.append(f"ignored unknown settings: {named}")
    warning = f"config.json: {'; '.join(problems)}" if problems else None
    return LoadResult(Config(**values), warning)


def load_config(path: Path) -> LoadResult:
    """Never raises for a problem with the file."""
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            return _defaults("it is not a regular file")
        with path.open("rb") as file:
            data = file.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        return _create_default_file(path)
    except OSError as error:
        return _defaults(f"could not read it ({type(error).__name__})")
    if len(data) > MAX_FILE_BYTES:
        return _defaults("it is too large")
    return _parse(data)


def save_config(config: Config, path: Path) -> None:
    """Replace the file in one step, so a failure leaves the old file intact.

    Raises ValueError, writing nothing, for settings that load would not accept.
    """
    data = {item.name: getattr(config, item.name) for item in fields(config)}
    data["aliases"] = dict(config.aliases)
    data["sites"] = [asdict(site) for site in config.sites]
    data["folders"] = [asdict(folder) for folder in config.folders]
    data["blocked_apps"] = list(config.blocked_apps)
    data["typing_apps"] = list(config.typing_apps)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_FILE_BYTES:
        raise ValueError("config.json would be too large")
    problem = _parse(encoded).warning
    if problem is not None:
        raise ValueError(f"refusing to save invalid settings. {problem}")

    target = path.resolve()  # write through a link instead of replacing it
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
