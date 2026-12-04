import subprocess
import sys
from pathlib import Path

import sayso

ROOT = Path(__file__).parents[1]
SPEC = ROOT / "packaging" / "SaySo.spec"
BUILD_SCRIPT = ROOT / "packaging" / "build_dev_app.sh"
CHECKER = ROOT / "packaging" / "check_bundle.py"


def check(bundle: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(CHECKER), str(bundle)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_spec_sets_bundle_id_plist_keys_and_arch() -> None:
    text = SPEC.read_text(encoding="utf-8")
    assert 'bundle_identifier="local.sayso.app"' in text
    assert '"LSUIElement": True' in text
    assert '"NSMicrophoneUsageDescription"' in text
    assert '"NSSpeechRecognitionUsageDescription"' in text
    assert '"LSMinimumSystemVersion"' in text
    assert 'target_arch="arm64"' in text
    assert "console=False" in text


def test_spec_version_matches_the_package_version() -> None:
    assert f'"CFBundleShortVersionString": "{sayso.__version__}"' in SPEC.read_text(
        encoding="utf-8"
    )


def test_build_script_stops_on_errors_and_runs_every_check() -> None:
    text = BUILD_SCRIPT.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text
    assert "check_bundle.py" in text
    assert "codesign --verify --deep --strict" in text
    assert "--check" in text


def test_clean_bundle_passes(tmp_path: Path) -> None:
    (tmp_path / "Contents").mkdir()
    (tmp_path / "Contents" / "Info.plist").write_text("<plist/>", encoding="utf-8")
    done = check(tmp_path)
    assert done.returncode == 0
    assert "clean" in done.stdout


def test_bundle_with_env_file_fails_and_names_it(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("X=1", encoding="utf-8")
    done = check(tmp_path)
    assert done.returncode != 0
    assert ".env" in done.stderr


def test_bundle_with_logs_or_transcripts_fails(tmp_path: Path) -> None:
    for name in ("events.jsonl", "events.jsonl.1", "test_transcripts.jsonl", "debug.log"):
        folder = tmp_path / name.replace(".", "_")
        folder.mkdir()
        (folder / name).write_text("x", encoding="utf-8")
        assert check(folder).returncode != 0, name


def test_bundle_containing_an_api_key_fails_without_printing_it(tmp_path: Path) -> None:
    key = "sk-ant-" + "a1B2c3D4e5F6g7H8"
    (tmp_path / "config.txt").write_text(f"key={key}", encoding="utf-8")
    done = check(tmp_path)
    assert done.returncode != 0
    assert key not in done.stderr + done.stdout
    assert "config.txt" in done.stderr


def test_missing_bundle_fails(tmp_path: Path) -> None:
    assert check(tmp_path / "nope").returncode != 0


def test_the_build_script_signs_after_the_build_without_the_hardened_runtime() -> None:
    # PyInstaller's own signing adds the hardened runtime, which blocks the microphone
    # without extra entitlements.
    assert "codesign_identity" not in SPEC.read_text(encoding="utf-8")
    text = BUILD_SCRIPT.read_text(encoding="utf-8")
    assert "SAYSO_SIGN_IDENTITY" in text and "SaySo Local" in text
    signing = text.index('codesign --force --sign "$identity"')
    assert signing < text.index("codesign --verify")
    assert "--options" not in text
