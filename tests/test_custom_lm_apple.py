"""Apple accepts the training file SaySo writes. No audio is recorded or sent."""

import os
import threading
from pathlib import Path

import pytest

from sayso.storage.config import Config
from sayso.voice.custom_lm import command_phrases, training_zip

pytestmark = [
    pytest.mark.mac,
    pytest.mark.skipif(
        os.environ.get("SAYSO_MAC_TESTS") != "1", reason="set SAYSO_MAC_TESTS=1 on a Mac"
    ),
]


def test_apple_builds_a_model_from_a_small_file(tmp_path: Path) -> None:
    from sayso.voice.stt_apple import compile_custom_model

    training_zip(tmp_path / "commands.bin", command_phrases(Config(), ["Claude", "Notes"]))
    done = threading.Event()
    made: list[object] = []

    def finished(model: object) -> None:
        made.append(model)
        done.set()

    compile_custom_model(
        tmp_path / "commands.bin", tmp_path / "model", tmp_path / "vocabulary", finished
    )
    assert done.wait(60)
    assert made[0] is not None and (tmp_path / "model").stat().st_size > 0
