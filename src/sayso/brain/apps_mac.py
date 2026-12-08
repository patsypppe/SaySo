"""Apps Launch Services knows about but the app folders do not hold (macOS only).

An app kept on the Desktop or in Downloads is still an app: asking Launch Services for the
few that people name aloud needs no access to those folders.
"""

from pathlib import Path

import AppKit

from sayso.brain.apps import WELL_KNOWN_IDS
from sayso.models import AppInfo


def well_known_apps() -> tuple[AppInfo, ...]:
    workspace = AppKit.NSWorkspace.sharedWorkspace()
    found: list[AppInfo] = []
    for bundle_id in WELL_KNOWN_IDS:
        url = workspace.URLForApplicationWithBundleIdentifier_(bundle_id)
        if url is not None and url.path():
            path = str(url.path())
            found.append(AppInfo(Path(path).stem, bundle_id, path))
    return tuple(found)
