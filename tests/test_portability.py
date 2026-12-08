import subprocess
import sys

# Modules that talk to macOS. Everything else must import on Linux.
MAC_ONLY = (
    "sayso.voice.audio",
    "sayso.voice.stt_apple",
    "sayso.voice.hotkey_tap",
    "sayso.app",
    "sayso.ui.overlay",
    "sayso.ui.menubar",
    "sayso.ui.token_chip",
    "sayso.voice.speak_mac",
    "sayso.brain.apps_mac",
    "sayso.ui.permissions_mac",
    "sayso.__main__",
    "sayso.actions.backend_mac",
    "sayso.actions.mac_extras",
    "sayso.actions.mac_organizer",
    "sayso.ui.settings_window",
)

BLOCKER = """
import sys
BLOCKED = {"objc", "AppKit", "Foundation", "Quartz", "ApplicationServices",
           "AVFoundation", "Speech", "rumps", "PyObjCTools", "CoreFoundation", "WebKit",
           "EventKit"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
"""

WALK = """
import importlib, pkgutil
MAC_ONLY = {mac_only!r}
import sayso
for m in pkgutil.walk_packages(sayso.__path__, "sayso."):
    if any(m.name == name or m.name.startswith(name + ".") for name in MAC_ONLY):
        continue
    importlib.import_module(m.name)
    print(m.name)
"""


def run(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_blocker_really_blocks_macos_libraries() -> None:
    done = run(BLOCKER + "\nimport Quartz\n")
    assert done.returncode != 0
    assert "blocked: Quartz" in done.stderr


def test_every_non_mac_module_imports_without_macos_libraries() -> None:
    done = run(BLOCKER + WALK.format(mac_only=MAC_ONLY))
    assert done.returncode == 0, done.stderr
    imported = done.stdout.split()
    assert "sayso.actions.backend_base" in imported
    assert "sayso.controller" in imported
    assert "sayso.voice.hotkey" in imported
    assert "sayso.voice.stt_base" in imported
    assert "sayso.ui_events" in imported
    assert "sayso.evals.pretend_mac" in imported


def test_mac_only_list_is_not_hiding_the_core() -> None:
    core = {"sayso.controller", "sayso.models", "sayso.voice.hotkey", "sayso.storage.eventlog"}
    assert not any(name in MAC_ONLY for name in core)
