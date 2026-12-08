"""The owner's access switches. No macOS imports.

Each *_refusal returns None when allowed, else a short sentence for the owner.
These only ever take away; the rules in safety.py cannot be switched off. The
code-running and permanent-delete blocks are not airtight: apps have other routes.
"""

from urllib.parse import urlsplit

from sayso.models import AppInfo
from sayso.safety import RUNNER_IDS, TERMINAL_IDS
from sayso.storage.config import Config

OWN_ID = "local.sayso.app"
SCRIPT_APP_IDS = frozenset({"com.apple.shortcuts", "com.apple.Automator", "com.apple.ScriptEditor2"})
CODE_EDITOR_IDS = frozenset(
    {
        "com.microsoft.VSCode",
        "com.microsoft.VSCodeInsiders",
        "com.vscodium",
        "com.todesktop.230313mzl4w4u92",  # Cursor
        "com.exafunction.windsurf",
        "com.google.antigravity",
        "com.apple.dt.Xcode",
        "dev.zed.Zed",
        "com.sublimetext.4",
    }
)
JETBRAINS_PREFIX = "com.jetbrains."
SEARCH_HOSTS = ("google.com", "www.google.com")

_DELETE_KEYS = ("delete", "forwarddelete")
_PERMANENT = (
    "empty trash", "empty bin", "delete immediately", "secure empty",
    "permanently delete", "delete permanently",
)  # fmt: skip
_RUN_MENUS = ("run", "terminal", "product", "tools")
_RUN_WORDS = ("run", "start debugging", "command palette", "terminal", "debug")


def app_refusal(app: AppInfo, config: Config) -> str | None:
    """May SaySo act on this app at all?"""
    if app.bundle_id == OWN_ID:
        return "SaySo does not control its own window."
    if app.bundle_id in config.blocked_apps:
        return f"You switched off {app.name} in SaySo Settings."
    if config.block_code_run and app.bundle_id in SCRIPT_APP_IDS:
        return f"SaySo does not control {app.name} while running code is blocked."
    return None


def is_editor(app: AppInfo) -> bool:
    return app.bundle_id in CODE_EDITOR_IDS or app.bundle_id.startswith(JETBRAINS_PREFIX)


def _runs_code(key: str, held: frozenset[str], app: AppInfo) -> bool:
    command, shift = "command" in held, "shift" in held
    if key == "f5":
        return "shift" not in held  # Shift-F5 stops a program
    if key == "f1":
        return True
    if command and key == "p":  # the command palette and quick open can start tasks
        return True
    if command and shift and key == "b":
        return True
    if held == {"control", "option"} and key == "n":
        return True
    if app.bundle_id == "com.apple.dt.Xcode":
        return command and key == "r"
    return app.bundle_id.startswith(JETBRAINS_PREFIX) and "control" in held and key == "r"


def key_refusal(
    app: AppInfo, key: str, modifiers: tuple[str, ...], config: Config
) -> str | None:
    held = frozenset(modifiers)
    if config.block_permanent_delete and key in _DELETE_KEYS and "command" in held:
        in_finder = app.bundle_id == "com.apple.finder"
        if "shift" in held or (in_finder and "option" in held):
            return "Permanent delete is blocked in SaySo Settings."
    if config.block_code_run and is_editor(app) and _runs_code(key, held, app):
        return "Running code is blocked in SaySo Settings."
    return None


def click_refusal(app: AppInfo, label: str, config: Config) -> str | None:
    words = " ".join(label.split()).casefold()
    if config.block_permanent_delete and words.startswith(_PERMANENT):
        return "Permanent delete is blocked in SaySo Settings."
    if config.block_code_run and is_editor(app) and words.startswith(_RUN_WORDS):
        return "Running code is blocked in SaySo Settings."
    return None


def menu_path_refusal(app: AppInfo, path: tuple[str, ...], config: Config) -> str | None:
    if config.block_code_run and is_editor(app) and path[0].casefold() in _RUN_MENUS:
        return "Running code is blocked in SaySo Settings."
    return click_refusal(app, path[-1], config)


def folder_app_refusal(app: AppInfo, config: Config) -> str | None:
    if app.bundle_id in TERMINAL_IDS:
        return "SaySo does not open folders in terminals."
    return app_refusal(app, config)


def file_app_refusal(app: AppInfo, config: Config) -> str | None:
    """Files are never opened in an app that would run them."""
    if app.bundle_id in RUNNER_IDS:
        return f"SaySo does not open files in {app.name}."
    return app_refusal(app, config)


def link_refusal(url: str, config: Config) -> str | None:
    """For links the model chooses: optionally only saved websites and Google searches."""
    if not config.saved_sites_only:
        return None
    parts = urlsplit(url)
    if parts.hostname in SEARCH_HOSTS and parts.path == "/search":
        return None
    if parts.hostname in {urlsplit(site.url).hostname for site in config.sites}:
        return None
    return "Only saved websites and Google searches are allowed in SaySo Settings."
