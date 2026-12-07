import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

import sayso
from sayso.voice import smart_turn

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


def load_fetch_models() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "fetch_models", ROOT / "packaging" / "fetch_models.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_model_is_downloaded_once_and_only_kept_if_it_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"a pretend model"
    monkeypatch.setattr(smart_turn, "MODEL_BYTES", len(content))
    monkeypatch.setattr(smart_turn, "MODEL_SHA256", hashlib.sha256(content).hexdigest())
    fetch = load_fetch_models().fetch
    source = tmp_path / "source.onnx"
    folder = tmp_path / "models"
    source.write_bytes(b"something else")
    with pytest.raises(ValueError):
        fetch(folder, source.as_uri())
    assert list(folder.iterdir()) == []
    source.write_bytes(content)
    assert fetch(folder, source.as_uri()) is True
    assert (folder / smart_turn.MODEL_FILE).read_bytes() == content
    source.unlink()
    assert fetch(folder, source.as_uri()) is False  # a good file is already there


def test_the_download_is_pinned_to_one_version() -> None:
    url = load_fetch_models().URL
    assert url.startswith("https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/")
    assert "/main/" not in url and url.endswith(smart_turn.MODEL_FILE)


def test_the_app_bundle_must_hold_the_right_model(tmp_path: Path) -> None:
    bundle = tmp_path / "SaySo.app"
    folder = bundle / "Contents" / "Resources" / "sayso" / "voice" / "models"
    folder.mkdir(parents=True)
    done = check(bundle)
    assert done.returncode != 0 and smart_turn.MODEL_FILE in done.stderr
    (folder / smart_turn.MODEL_FILE).write_bytes(b"not the model")
    done = check(bundle)
    assert done.returncode != 0 and smart_turn.MODEL_FILE in done.stderr
    real = smart_turn.default_model_path()
    if real.is_file():
        (folder / smart_turn.MODEL_FILE).write_bytes(real.read_bytes())
        assert check(bundle).returncode == 0


def test_the_build_carries_the_model_without_unused_parts() -> None:
    spec = SPEC.read_text(encoding="utf-8")
    assert '("voice", "models")' in spec
    for unused in ("onnxruntime.transformers", "onnxruntime.quantization", "sympy"):
        assert unused in spec
    assert 'startswith("libonnxruntime.")' in spec
    assert '"LSMinimumSystemVersion": "14.0"' in spec
    assert "THIRD_PARTY_NOTICES.md" in spec
    script = BUILD_SCRIPT.read_text(encoding="utf-8")
    assert script.index("fetch_models.py") < script.index("pyinstaller")
    assert "src/sayso/voice/models/*.onnx" in (ROOT / ".gitignore").read_text(encoding="utf-8")


def test_the_notices_name_what_ships() -> None:
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for name in ("Smart Turn", "BSD 2-Clause", "Whisper", "ONNX Runtime", "NumPy"):
        assert name in notices
