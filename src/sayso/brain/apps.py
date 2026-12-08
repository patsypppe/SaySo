"""The apps SaySo knows about, and which one a spoken name means.

Pure logic: folders are read with plistlib, and running apps are passed in.
Names must match exactly (or through a configured alias). Nothing is fuzzy.
"""

import plistlib
import threading
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from sayso.models import AppInfo

APP_FOLDERS = (
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path.home() / "Applications",
)
MAX_PLIST_BYTES = 1_000_000


def normalize_name(name: str) -> str:
    # Some apps put invisible marks in their names (category Cf), which no one can say.
    visible = "".join(char for char in name if unicodedata.category(char) != "Cf")
    return " ".join(visible.split()).casefold().removesuffix(".app")


def _read_app(bundle: Path) -> AppInfo | None:
    try:
        with (bundle / "Contents" / "Info.plist").open("rb") as file:
            data = file.read(MAX_PLIST_BYTES)
        info = plistlib.loads(data)
    except Exception:  # noqa: BLE001 - a trust boundary: plistlib raises many error types
        return None  # one bad bundle must not hide the others
    bundle_id = info.get("CFBundleIdentifier") if isinstance(info, dict) else None
    if not isinstance(bundle_id, str) or not bundle_id:
        return None
    return AppInfo(bundle.stem, bundle_id, str(bundle))


def _bundles(folder: Path) -> list[Path]:
    try:
        return sorted(folder.glob("*.app"))
    except OSError:
        return []


def scan_apps(folders: Sequence[Path] = APP_FOLDERS) -> tuple[AppInfo, ...]:
    """The first bundle found for a bundle id wins."""
    found: dict[str, AppInfo] = {}
    for folder in folders:
        for bundle in _bundles(folder):
            app = _read_app(bundle)
            if app is not None:
                found.setdefault(app.bundle_id, app)
    return tuple(found.values())


def merge_apps(installed: Sequence[AppInfo], running: Sequence[AppInfo]) -> tuple[AppInfo, ...]:
    """Installed apps first. A running app with another name stays as a second name."""
    seen: set[tuple[str, str]] = set()
    merged: list[AppInfo] = []
    for app in (*installed, *running):
        key = (app.bundle_id, normalize_name(app.name))
        if key not in seen:
            seen.add(key)
            merged.append(app)
    return tuple(merged)


# Apps people name aloud, looked up by identifier wherever they are kept (see apps_mac.py).
WELL_KNOWN_IDS: tuple[str, ...] = (
    "com.microsoft.VSCode", "com.microsoft.Word", "com.microsoft.Excel",
    "com.microsoft.Powerpoint", "com.microsoft.Outlook", "com.apple.iWork.Pages",
    "com.apple.iWork.Numbers", "com.apple.iWork.Keynote",
)  # fmt: skip
# "word" means "Microsoft Word": the company name is rarely said.
VENDOR_PREFIXES = ("microsoft", "google", "adobe", "apple")

# What people say for apps whose names are long. The owner's own aliases and exact names win.
BUILT_IN_ALIASES: Mapping[str, str] = {
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "visual studio": "Visual Studio Code",
    "chat gpt": "ChatGPT",
    "code": "Visual Studio Code",
}


def _matching(wanted: set[str], apps: Sequence[AppInfo]) -> tuple[AppInfo, ...]:
    found: dict[str, AppInfo] = {}
    for app in apps:
        if normalize_name(app.name) in wanted:
            found.setdefault(app.bundle_id, app)
    return tuple(found.values())


def find_apps(spoken: str, apps: Sequence[AppInfo], aliases: Mapping[str, str]) -> tuple[AppInfo, ...]:
    """Every different app (by bundle id) whose name is exactly the spoken one or its alias."""
    wanted = {normalize_name(spoken)}
    wanted |= {
        normalize_name(target)
        for alias, target in aliases.items()
        if normalize_name(alias) in wanted
    }
    wanted.discard("")
    if (found := _matching(wanted, apps)) or len(wanted) > 1:
        return found
    spoken_name = normalize_name(spoken)
    for vendor in VENDOR_PREFIXES:
        if found := _matching({f"{vendor} {spoken_name}"}, apps):
            return found
    built_in = BUILT_IN_ALIASES.get(normalize_name(spoken))
    return _matching({normalize_name(built_in)}, apps) if built_in else ()


class AppCache:
    """The last scan of the app folders, refreshed away from the main thread."""

    def __init__(self, scan: Callable[[], tuple[AppInfo, ...]] = scan_apps) -> None:
        self._scan = scan
        self._stopped = threading.Event()
        self._apps = scan()

    @property
    def apps(self) -> tuple[AppInfo, ...]:
        return self._apps

    def refresh(self) -> None:
        try:
            self._apps = self._scan()
        except Exception:  # noqa: BLE001 - the refresh thread must survive anything
            pass  # keep the list we have; the next refresh tries again

    def start_refreshing(self, interval_s: float) -> None:
        def loop() -> None:
            while not self._stopped.wait(interval_s):
                self.refresh()

        threading.Thread(target=loop, daemon=True, name="sayso-apps").start()

    def stop(self) -> None:
        self._stopped.set()
