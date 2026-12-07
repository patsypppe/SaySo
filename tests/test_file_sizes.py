from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sayso"


def test_no_module_is_over_800_lines() -> None:
    too_long = {
        str(path.relative_to(SRC)): lines
        for path in SRC.rglob("*.py")
        if (lines := len(path.read_text(encoding="utf-8").splitlines())) > 800
    }
    assert too_long == {}
