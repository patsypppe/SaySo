# Builds dist/SaySo.app. Run with packaging/build_dev_app.sh.
# Python spec file: PyInstaller provides Analysis, PYZ, EXE, COLLECT, BUNDLE and SPECPATH.
import os

from PyInstaller.utils.hooks import collect_data_files

SOURCE = os.path.join(SPECPATH, "..", "src")

a = Analysis(
    [os.path.join(SOURCE, "sayso", "__main__.py")],
    pathex=[SOURCE],
    datas=[
        (os.path.join(SOURCE, "sayso", *folder), os.path.join("sayso", *folder))
        for folder in (("ui", "web"), ("ui", "assets"), ("voice", "models"))
    ]
    + [(os.path.join(SPECPATH, "..", "THIRD_PARTY_NOTICES.md"), ".")]
    + collect_data_files("onnxruntime", includes=["LICENSE", "ThirdPartyNotices.txt"]),
    hiddenimports=["sayso.app", "keyring.backends.macOS"],
    # Parts of onnxruntime for training and converting models, and what only they use.
    excludes=[
        "onnxruntime.transformers",
        "onnxruntime.quantization",
        "onnxruntime.tools",
        "sympy",
        "google.protobuf",
        "tkinter",
    ],
)
# The Python module has the whole library inside it; this second copy is never loaded.
a.binaries = [
    binary for binary in a.binaries
    if not os.path.basename(binary[0]).startswith("libonnxruntime.")
]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SaySo",
    console=False,
    target_arch="arm64",
)
coll = COLLECT(exe, a.binaries, a.datas, name="SaySo")
app = BUNDLE(
    coll,
    name="SaySo.app",
    icon=os.path.join(SPECPATH, "SaySo.icns"),
    bundle_identifier="local.sayso.app",
    info_plist={
        "CFBundleName": "SaySo",
        "CFBundleShortVersionString": "0.1.0",
        "LSMinimumSystemVersion": "14.0",
        "LSUIElement": True,
        "NSMicrophoneUsageDescription": "SaySo listens while you hold the hotkey.",
        "NSSpeechRecognitionUsageDescription": "SaySo turns your speech into text on this Mac.",
        "NSCalendarsWriteOnlyAccessUsageDescription": "SaySo adds the events you ask for. It never reads your calendar.",
        "NSCalendarsUsageDescription": "SaySo adds the events you ask for. It never reads your calendar.",
        "NSRemindersFullAccessUsageDescription": "SaySo adds the reminders you ask for.",
        "NSRemindersUsageDescription": "SaySo adds the reminders you ask for.",
    },
)
