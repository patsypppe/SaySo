"""Words that help Apple speech recognise SaySo's commands."""

from collections.abc import Iterable, Sequence

from sayso.storage.config import Config

# Apple's Speech.framework header (SFSpeechRecognitionRequest.h): "Limit the
# total number of phrases to no more than 100."
MAX_STRINGS = 100

COMMAND_WORDS = (
    "new tab", "next tab", "previous tab", "last tab", "close tab",
    "reopen tab", "scroll down", "scroll up", "open", "switch to",
    "quit", "close", "search", "search Google for", "type",
)  # fmt: skip


def _candidates(config: Config, extra_app_names: Sequence[str]) -> Iterable[str]:
    yield from COMMAND_WORDS
    for site in config.sites:
        yield from site.names
    for spoken, app in config.aliases.items():
        yield spoken
        yield app
    yield from extra_app_names


def build_contextual_strings(config: Config, extra_app_names: Sequence[str] = ()) -> list[str]:
    """Command words first, then sites, aliases and apps; no repeats; at most 100."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in _candidates(config, extra_app_names):
        text = raw.strip()
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        result.append(text)
        if len(result) == MAX_STRINGS:
            break
    return result
