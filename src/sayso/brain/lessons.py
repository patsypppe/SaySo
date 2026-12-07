""""No, I meant X": working out what was misheard (pure).

Only the owner's own earlier words can teach, and only a name that is already on
this Mac. Nothing the model, the screen or the clipboard says ever gets here.
"""

import re

from sayso.brain.apps import find_apps, normalize_name
from sayso.brain.fuzzy import similarity
from sayso.brain.router import RouteContext, saved_folder
from sayso.clock import Clock
from sayso.policy import OWN_ID
from sayso.storage.lessons import MAX_HEARD_WORDS, Kind, Lesson

LESSON_MIN_SIMILARITY = 0.55
KEEP_S = 120.0
_CORRECTION = (
    re.compile(
        r"(?:no|nope|not that|wrong)\b[,.!]?\s*(?:i (?:meant|said|wanted)|i mean|it'?s|it is)"
        r"\s+(?P<meant>.+?)[.!]?",
        re.IGNORECASE,
    ),
    re.compile(r"i meant\s+(?P<meant>.+?)[.!]?", re.IGNORECASE),
)
_VERB = re.compile(r"^(?:open|switch to)\s+", re.IGNORECASE)


class Corrections:
    """The owner's last command, for a short while. In memory only."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._said = ""
        self._at = 0.0

    def note(self, said: str) -> None:
        self._said, self._at = said, self._clock.monotonic()

    def previous(self) -> str | None:
        recent = self._clock.monotonic() - self._at <= KEEP_S
        return self._said if self._said and recent else None


def parse_correction(text: str) -> str | None:
    """What the owner says they meant, or None."""
    words = " ".join(text.split())
    for pattern in _CORRECTION:
        if found := pattern.fullmatch(words):
            return _VERB.sub("", found["meant"])
    return None


def _resolve(name: str, context: RouteContext) -> tuple[str, Kind, str] | None:
    """(real name, kind, target) for an exact name of something on this Mac."""
    apps = find_apps(name, context.apps, context.aliases)
    if len(apps) == 1:
        if apps[0].bundle_id == OWN_ID:
            return None
        return apps[0].name, "app", apps[0].bundle_id
    wanted = normalize_name(name)
    for site in context.sites:
        if wanted in {normalize_name(other) for other in site.names}:
            return site.names[0], "site", site.id
    if folder := saved_folder(name.casefold(), context):
        return folder.name, "folder", folder.name
    return None


def derive(previous_said: str, meant: str, context: RouteContext, added: str) -> Lesson | None:
    """A lesson if some words of the last command sound or look like what was meant."""
    resolved = _resolve(meant, context)
    if resolved is None:
        return None
    name, kind, target = resolved
    words = previous_said.strip(" .!?,").split()
    spans = [
        " ".join(words[start : start + size])
        for size in range(1, MAX_HEARD_WORDS + 1)  # shortest first, so it wins a tie
        for start in range(len(words) - size + 1)
    ]
    usable = [
        (similarity(span, name), span)
        for span in spans
        if normalize_name(span) != normalize_name(name) and _resolve(span, context) is None
    ]
    score, heard = max(usable, key=lambda item: item[0], default=(0.0, ""))
    if score < LESSON_MIN_SIMILARITY:
        return None
    return Lesson(heard.casefold(), name, kind, target, added)


def corrected(previous_said: str, lesson: Lesson) -> str:
    """The earlier words with the misheard part put right."""
    return re.sub(
        re.escape(lesson.heard), lambda _: lesson.meant, previous_said, count=1,
        flags=re.IGNORECASE,
    )
