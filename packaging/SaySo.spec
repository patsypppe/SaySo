# Builds dist/SaySo.app. Run with packaging/build_dev_app.sh.
# Python spec file: PyInstaller provides Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH.
import os

SOURCE = os.path.join(SPECPATH, "..", "src")

a = Analysis(
    [os.path.join(SOURCE, "sayso", "__main__.py")],
    pathex=[SOURCE],
    hiddenimports=["sayso.app", "keyring.backends.macOS"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SaySo",
    console=False,
    target_arch="arm64",
    # Optional: a code-signing certificate name, so macOS keeps permissions across
    # rebuilds. Unset means an ad hoc signature.
    codesign_identity=os.environ.get("SAYSO_SIGN_IDENTITY") or None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="SaySo")
app = BUNDLE(
    coll,
    name="SaySo.app",
    bundle_identifier="local.sayso.app",
    info_plist={
        "CFBundleName": "SaySo",
        "CFBundleShortVersionString": "0.1.0",
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,
        "NSMicrophoneUsageDescription": "SaySo listens while you hold the hotkey.",
        "NSSpeechRecognitionUsageDescription": "SaySo turns your speech into text on this Mac.",
    },
)
