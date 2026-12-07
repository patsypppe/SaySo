"""Finding a file by what was said, inside the saved folders only."""

import os
from pathlib import Path

import pytest

from sayso.brain.files import (
    DiskFiles,
    FileHit,
    ListedFiles,
    inside,
    looks_like_file,
    rank_files,
    spoken_file_name,
)
from sayso.storage.config import Folder
from tests.fakes import FakeClock


@pytest.mark.parametrize(
    ("spoken", "stem", "ext"),
    [
        ("keys dot py", "keys", "py"),
        ("keys.py", "keys", "py"),
        ("Keys.pie", "keys", "py"),
        ("router py", "router", "py"),
        ("router pie", "router", "py"),
        ("test router file", "test router", ""),
        ("read me dot md", "read me", "md"),
        ("the readme file", "readme", ""),
        ("storage slash keys py", "storage/keys", "py"),
    ],
)
def test_spoken_names(spoken: str, stem: str, ext: str) -> None:
    assert spoken_file_name(spoken) == (stem, ext)


@pytest.mark.parametrize(
    ("spoken", "answer"),
    [("keys dot py", True), ("keys.py", True), ("router py", True), ("the readme file", True),
     ("notes", False), ("google chrome", False), ("my projects", False), ("keys", False)],
)
def test_looks_like_file(spoken: str, answer: bool) -> None:
    assert looks_like_file(spoken) is answer


def hit(rel: str, folder: str = "SaySo", root: str = "/Users/me/SaySo") -> FileHit:
    return FileHit(Path(rel).name, f"{root}/{rel}", folder, rel)


KEYS_A = hit("src/sayso/storage/keys.py")
KEYS_B = hit("tests/keys.py")
ROUTER = hit("src/sayso/brain/router.py")
README = hit("README.md")


def names(found: tuple[FileHit, ...]) -> list[str]:
    return [item.rel for item in found]


def test_exact_name_wins() -> None:
    assert names(rank_files("router py", [KEYS_A, ROUTER, README])) == [ROUTER.rel]


def test_a_path_end_picks_between_two() -> None:
    assert names(rank_files("storage slash keys py", [KEYS_A, KEYS_B])) == [KEYS_A.rel]


def test_two_equal_names_are_both_offered() -> None:
    assert sorted(names(rank_files("keys dot py", [KEYS_A, KEYS_B]))) == sorted([KEYS_A.rel, KEYS_B.rel])


def test_current_project_breaks_ties() -> None:
    other = hit("src/keys.py", folder="Other", root="/Users/me/Other")
    assert names(rank_files("keys py", [other, KEYS_A], prefer="SaySo")) == [KEYS_A.rel]


def test_three_way_tie_gives_three_choices() -> None:
    many = [hit(f"a{n}/keys.py") for n in range(5)]
    assert len(rank_files("keys py", many)) == 3


def test_fuzzy_stem_with_same_extension() -> None:
    assert names(rank_files("rooter py", [ROUTER, KEYS_A])) == [ROUTER.rel]


def test_same_stem_any_extension_is_a_weaker_match() -> None:
    assert names(rank_files("readme", [README, ROUTER])) == [README.rel]
    assert rank_files("zebra", [README, ROUTER]) == ()


def test_inside_rejects_dot_dot_and_links(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("x")
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    (root / "link.txt").symlink_to(outside)
    assert inside(str(root / "a.txt"), str(root))
    assert not inside(str(root / ".." / "secret.txt"), str(root))
    assert not inside(str(root / "link.txt"), str(root))


def build(tmp_path: Path) -> Path:
    root = tmp_path / "SaySo"
    for rel in ("src/keys.py", "src/.hidden/keys.py", "node_modules/x/keys.py", "docs/README.md"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    return root


def test_hidden_and_build_folders_skipped(tmp_path: Path) -> None:
    root = build(tmp_path)
    files = DiskFiles(lambda: (Folder("SaySo", str(root)),), FakeClock())
    assert [hit.rel for hit in files.search("keys py")] == ["src/keys.py"]


def test_symlink_out_of_the_folder_is_not_followed(tmp_path: Path) -> None:
    root = build(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keys.py").write_text("x")
    os.symlink(elsewhere, root / "src" / "out")
    files = DiskFiles(lambda: (Folder("SaySo", str(root)),), FakeClock())
    assert all("out" not in hit.rel for hit in files.search("keys py"))


def test_no_saved_folders_finds_nothing() -> None:
    assert DiskFiles(lambda: (), FakeClock()).search("keys py") == ()


def test_the_walk_stops_at_its_limits(tmp_path: Path) -> None:
    root = tmp_path / "big"
    root.mkdir()
    for number in range(30):
        (root / f"file{number}.txt").write_text("x")
    files = DiskFiles(lambda: (Folder("big", str(root)),), FakeClock(), max_entries=10)
    assert len(files.search("file1 txt")) <= 3


def test_listed_files_for_tests() -> None:
    folder = Folder("SaySo", "/Users/me/SaySo")
    files = ListedFiles((folder,), ("/Users/me/SaySo/src/keys.py", "/elsewhere/keys.py"))
    assert [hit.rel for hit in files.search("keys py")] == ["src/keys.py"]
