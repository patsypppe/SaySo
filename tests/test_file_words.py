"""The words for making, renaming, moving and trashing files and folders (pure)."""

import pytest

from sayso.brain.file_words import FileAsk, new_file_name, parse_file_words, valid_name


@pytest.mark.parametrize(
    ("said", "ask"),
    [
        ("make a new folder called test folder in personal projects",
         FileAsk("make_folder", "test folder", "personal projects")),
        ("Make a new folder in personal project called Test Folder",
         FileAsk("make_folder", "Test Folder", "personal project")),
        ("create a folder named Drafts on the desktop", FileAsk("make_folder", "Drafts", "desktop")),
        ("can you make a folder called notes in progress in my projects folder",
         FileAsk("make_folder", "notes in progress", "projects")),
        ("make a new folder called ideas", FileAsk("make_folder", "ideas")),
        ("make a new file called notes dot md in test", FileAsk("make_file", "notes dot md", "test")),
        ("rename test folder to demo", FileAsk("rename", "test folder", new_name="demo")),
        ("rename the report dot pdf as final report dot pdf",
         FileAsk("rename", "report dot pdf", new_name="final report dot pdf")),
        ("move notes dot md to archive", FileAsk("move", "notes dot md", "archive")),
        ("move the demo folder into old stuff", FileAsk("move", "demo folder", "old stuff")),
        ("duplicate report dot pdf", FileAsk("duplicate", "report dot pdf")),
        ("make a copy of the demo folder", FileAsk("duplicate", "demo folder")),
        ("move old draft to the trash", FileAsk("trash", "old draft")),
        ("put test folder in the bin", FileAsk("trash", "test folder")),
        ("trash notes dot md", FileAsk("trash", "notes dot md")),
        ("delete the test folder", FileAsk("trash", "test folder")),
        ("what's in personal projects", FileAsk("list", place="personal projects")),
        ("what is in the projects folder", FileAsk("list", place="projects")),
        ("where is keys dot py", FileAsk("reveal", "keys dot py")),
        ("show demo in finder", FileAsk("reveal", "demo")),
        ("copy the path of keys dot py", FileAsk("copy_path", "keys dot py")),
        ("undo the last file change", FileAsk("undo")),
        ("move it to the trash", FileAsk("trash", "it")),
    ],
)
def test_file_words(said: str, ask: FileAsk) -> None:
    assert parse_file_words(said) == ask


@pytest.mark.parametrize(
    "said",
    [
        "move this window to the left", "move line up", "move to the top", "delete what you typed",
        "copy that", "rename symbol", "new file", "what's on my clipboard", "make it bigger",
        "show me the news", "delete the last word", "move the cursor to the end", "where am i",
        "open projects folder", "type make a new folder called x",
    ],
)
def test_other_words_are_not_file_commands(said: str) -> None:
    assert parse_file_words(said) is None


@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("test folder", True), ("Report 2026", True), ("notes.md", True),
        ("", False), (" ", False), (".env", False), ("..", False), ("a/b", False), ("a:b", False),
        ("x" * 101, False), ("bad\u0007name", False), ("id_rsa", False),
    ],
)
def test_valid_names(name: str, ok: bool) -> None:
    assert (valid_name(name) is None) is ok


@pytest.mark.parametrize(
    ("spoken", "name"),
    [("notes dot md", "notes.md"), ("Notes", "Notes.txt"), ("todo markdown", "todo.md"), ("plan.txt", "plan.txt")],
)
def test_new_file_names(spoken: str, name: str) -> None:
    assert new_file_name(spoken) == name
