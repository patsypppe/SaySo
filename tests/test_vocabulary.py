from sayso.storage.config import Config, Site
from sayso.voice.vocabulary import MAX_STRINGS, build_contextual_strings

COMMAND_WORDS = [
    "new tab", "next tab", "previous tab", "last tab", "close tab",
    "reopen tab", "scroll down", "scroll up", "open", "quit", "search",
]  # fmt: skip


def test_includes_command_words() -> None:
    strings = build_contextual_strings(Config())
    for word in COMMAND_WORDS:
        assert word in strings


def test_includes_site_names_and_aliases() -> None:
    config = Config(
        aliases={"chatty": "ChatGPT"},
        sites=(Site(id="docs", names=("my docs", "documents"), url="https://example.com"),),
    )
    strings = build_contextual_strings(config)
    assert "my docs" in strings
    assert "documents" in strings
    assert "chatty" in strings
    assert "ChatGPT" in strings


def test_includes_extra_app_names() -> None:
    assert "Claude" in build_contextual_strings(Config(), ["Claude", "Safari"])


def test_dedupes_case_insensitively_keeping_first() -> None:
    strings = build_contextual_strings(Config(), ["Open", "NEW TAB", "Claude", "claude"])
    lowered = [text.casefold() for text in strings]
    assert len(lowered) == len(set(lowered))
    assert "open" in strings
    assert "Claude" in strings


def test_caps_at_max_strings_keeping_commands_first() -> None:
    apps = [f"App{number}" for number in range(500)]
    strings = build_contextual_strings(Config(), apps)
    assert len(strings) == MAX_STRINGS
    for word in COMMAND_WORDS:
        assert word in strings


def test_skips_empty_and_padded() -> None:
    strings = build_contextual_strings(Config(), ["", "   ", "  Notes  "])
    assert "" not in strings
    assert "Notes" in strings
    assert all(text == text.strip() and text for text in strings)


def test_does_not_mutate_inputs() -> None:
    apps = ["Claude", "claude"]
    config = Config()
    before = (list(apps), config)
    build_contextual_strings(config, apps)
    assert (apps, config) == before
