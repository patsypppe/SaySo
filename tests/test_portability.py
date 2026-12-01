import subprocess
import sys

SCRIPT = """
import importlib, pkgutil, sys
BLOCKED = {"objc", "AppKit", "Foundation", "Quartz", "ApplicationServices",
           "AVFoundation", "Speech", "rumps", "PyObjCTools"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
import sayso
for m in pkgutil.walk_packages(sayso.__path__, "sayso."):
    importlib.import_module(m.name)
    print(m.name)
"""


def test_every_module_imports_without_macos_libraries():
    done = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert "sayso.actions.backend_base" in done.stdout.split()
