"""Dictation versus doing (pure: no macOS imports).

The words after "type" are text for the box, as heard, even when they are a question or a
request. SaySo writes new text only when the owner says "compose" or "draft".
"""

import re
from dataclasses import dataclass

from sayso.brain.mail import find_draft, find_fill

NO_TERMINAL_REASON = "SaySo does not type into terminals, so nothing was typed."
RUN_SEPARATELY_REASON = 'SaySo types the words only. Say them, then say "press enter" to run them.'

LEADS: tuple[str, ...] = tuple(
    sorted(
        (
            "ok", "okay", "so", "now", "and", "then", "also", "um", "uh", "hey", "alright",
            "right", "well", "just", "please", "can you", "could you", "would you", "will you",
            "i want you to", "i'd like you to", "let's", "go ahead and", "sayso",
            "no", "nope", "actually", "i meant", "i mean", "i said", "sorry", "oh",
        ),
        key=len,
        reverse=True,
    )
)  # fmt: skip
# One misheard word may come before a capital "Type" (Apple capitalises a new sentence), unless
# it is one of these, where "type" is part of an ordinary sentence.
NOT_LEADS = frozenset(
    "i you we they he she it what which the a an this that font file blood data input change "
    "select set any each every my your".split()
)
# Words that ask for something to be sent. They count only as the verb that starts the
# request, or after "and" / "then" / a pause: never inside the words to be written.
SEND_WORDS: tuple[str, ...] = (
    "send", "submit", "ask", "tell", "message", "reply", "post", "search", "google", "look up",
)  # fmt: skip

# As the first word only ("find cats", "go to youtube dot com" end with Return).
LEADING_SEND_WORDS: tuple[str, ...] = ("go", "find")

_LEAD = "|".join(re.escape(word) for word in LEADS)
_LEADS = rf"(?:(?:{_LEAD})\b[\s,]*){{0,3}}"
_VERB = r"(?P<verb>type|dictate)\b\s*[,:]?\s+(?P<rest>.+)$"
_FLAGS = re.IGNORECASE | re.DOTALL
_DIRECT = re.compile(rf"^\s*{_LEADS}{_VERB}", _FLAGS)
_MISHEARD = re.compile(r"^\s*(?P<word>[A-Za-z']+)\s+(?P<verb>Type)\b\s*[,:]?\s+(?P<rest>.+)$", re.DOTALL)
_MIDWAY = re.compile(r"(?:\band then|\band|\bthen|,)\s+(?P<verb>type)\b\s*[,:]?\s+(?P<rest>.+)$", _FLAGS)
# "in the chat type ...", "in Slack type ...": a named place first. The words stay exact; the
# assistant puts the cursor there. Only known kinds of place, so "in this file the type of ..."
# is left alone.
_PLACES = (
    "chat|box|field|bar|window|message|messages|document|doc|page|editor|app|note|notes|input|"
    "prompt|thread|reply|comment|email|mail|draft|slack|discord|claude|chatgpt|gemini|whatsapp|"
    "word|pages|textedit|vs code|vscode|chrome|safari|terminal"
)
_PLACE_FIRST = re.compile(
    rf"^\s*{_LEADS}(?:in|into|on|inside)\s+(?:(?:the|my|a)\s+)?(?:[\w'.-]+\s+){{0,3}}"
    rf"(?:{_PLACES})\b[,:]?\s+(?P<verb>type)\b\s*[,:]?\s+(?P<rest>.+)$",
    _FLAGS,
)
_COMPOSE = re.compile(rf"^\s*{_LEADS}(?:compose|draft)\b", re.IGNORECASE)
_SEARCH = re.compile(
    rf"^\s*{_LEADS}(?:search\s+google\s+for|look\s+up)\s*[,:]?\s+(?P<rest>.+)$", _FLAGS
)

# A closing "send" counts only after "and", "then" or a pause written as punctuation, so
# "type can you send it" is still typed as heard.
THEN_SEND = (
    r"(?:\b(?:and then|and|then)|(?<=\w)[.,;!?]) +(?:please )?"
    r"(?:(?:send|submit)(?: it| that| this| the (?:message|chat))?"
    r"|(?:press|hit|click) (?:the )?(?:enter|return|send)(?: button| key)?|enter(?: it)?)"
    r"(?: (?:to|in|on) (?:claude|chatgpt|the chat))?[\s.!?]*$"
)
_NEW_MESSAGE = re.compile(r"^(?:out )?(?:(?:a|the) )?new (?:message|chat|conversation)\b", re.IGNORECASE)
_SEND_CLAUSE = re.compile(THEN_SEND, re.IGNORECASE)
_THEN = r"(?:,? and (?:send|run|execute|press enter|hit enter|press return|hit return)(?: it)?)?"
_A_TERMINAL = (
    r"(?:(?:the|my|a) )?(?:(?:vs|visual|studio|code|vscode|mac|integrated|new) )*terminal"
)
IN_TERMINAL = re.compile(
    rf"^(?:in|into) {_A_TERMINAL}\b"
    rf"|\b(?:in|into|on|to) {_A_TERMINAL}(?: (?:window|tab))?"
    rf"(?: (?:in|of|on) [\w .]+?)?{_THEN}[\s.!?]*$",
    re.IGNORECASE,
)
IN_NAMED_PLACE = re.compile(
    r"\b(?:in|into|on) (?:the|my) (?:(?:google|chrome|youtube) )?"
    r"(?:search (?:bar|box|field)|address bar|url bar|chat(?: box| window| bar)?"
    r"|message (?:box|field)|text box|title field)"
    r"(?: (?:in|on|of) [\w .]+?)?[\s.!?]*$",
    re.IGNORECASE,
)
_MARKS = re.compile(r"[^\w\s']")


@dataclass(frozen=True)
class Dictation:
    text: str  # what to type, as heard; place and send clauses removed
    whole: bool  # only lead words (or one capital-T miss) came before "type"
    send: bool = False  # an "and send it" clause followed
    place: bool = False  # a named place followed ("in the search bar")
    terminal: bool = False  # the place is a terminal
    instruction: bool = False  # "type a new message ...": more than dictation
    before: str = ""  # the words said before "type"
    terminal_text: str = ""  # what to type with "in the terminal" removed
    terminal_run: bool = False  # the terminal clause also asked to run it


def plain(text: str) -> str:
    """Case, punctuation and spacing removed, for comparing typed words with spoken ones."""
    return " ".join(_MARKS.sub(" ", text.casefold()).split())


def wants_compose(text: str) -> bool:
    return _COMPOSE.match(text) is not None


_RUN_WORDS = re.compile(r"\b(?:run|execute|press|hit|enter)\b", re.IGNORECASE)


def _split(rest: str, *, whole: bool, before: str) -> Dictation:
    in_terminal = IN_TERMINAL.search(rest)
    terminal = in_terminal is not None
    terminal_text, terminal_run = "", False
    if in_terminal is not None:
        clause = in_terminal.group(0)
        terminal_text = f"{rest[: in_terminal.start()]} {rest[in_terminal.end():]}".strip(" ,.")
        terminal_run = _RUN_WORDS.search(clause) is not None
    instruction = _NEW_MESSAGE.search(rest) is not None
    text, send, place = rest.strip(), False, False
    if found := _SEND_CLAUSE.search(text):
        text, send = text[: found.start()].rstrip(" ,"), True
    if found := IN_NAMED_PLACE.search(text):
        text, place = text[: found.start()].rstrip(" ,"), True
    return Dictation(
        text, whole, send, place, terminal, instruction or send, before.strip(),
        terminal_text, terminal_run,
    )


def find_dictation(text: str) -> Dictation | None:
    """None when there is no dictation, or when the owner asked to compose."""
    if wants_compose(text):
        return None
    if found := _DIRECT.match(text):
        return _split(found["rest"], whole=True, before=text[: found.start("verb")])
    miss = _MISHEARD.match(text)
    if miss and miss["word"].casefold() not in NOT_LEADS:
        return _split(miss["rest"], whole=True, before="")
    if found := _PLACE_FIRST.match(text):
        return _split(found["rest"], whole=False, before=text[: found.start("verb")])
    if found := _MIDWAY.search(text):
        return _split(found["rest"], whole=False, before=text[: found.start()])
    return None


def find_search(text: str) -> str | None:
    found = _SEARCH.match(text)
    return found["rest"] if found else None


def is_literal(text: str) -> bool:
    """Free text follows: the words are not a fixed command."""
    return (
        find_dictation(text) is not None
        or find_search(text) is not None
        or find_draft(text) is not None
        or find_fill(text) is not None
    )


def unsure_in(dictated: str | None, unsure_words: tuple[str, ...]) -> bool:
    """A word heard unclearly is part of the words to be typed, so a send must wait.

    Unsure words outside the dictation (a misheard lead-in) change nothing that is typed.
    """
    if not dictated:
        return False
    typed = set(plain(dictated).split())
    return any(word in typed for item in unsure_words for word in plain(item).split())


_AFTER_LEADS = re.compile(rf"^\s*{_LEADS}", re.IGNORECASE)
_SEND_VERBS = "|".join(re.escape(word) for word in SEND_WORDS)
_LEADING = "|".join(re.escape(word) for word in LEADING_SEND_WORDS)
_ASKS_TO_SEND = re.compile(
    rf"^(?:(?:{_SEND_VERBS}|{_LEADING})\b"
    rf"|.*?(?:\b(?:and then|and|then)\s+|[,.;]\s*)(?:please\s+)?(?:{_SEND_VERBS})\b)",
    re.IGNORECASE | re.DOTALL,
)


def may_send(text: str) -> bool:
    """Did the owner ask to send? Words inside the text to be written never count."""
    found = find_dictation(text)
    if found is not None and found.send:
        return True
    outside = plain(text if found is None else found.before)
    outside = _AFTER_LEADS.sub("", outside)
    if found is None and _SEND_CLAUSE.search(text):
        return True  # "write hi in the chat and send it"
    return _ASKS_TO_SEND.match(outside) is not None
