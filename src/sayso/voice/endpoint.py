"""How long to wait in silence before the words are taken as finished. Pure.

The owner's pause setting stays the normal wait. Nothing ends sooner than that
without Smart Turn's agreement, and nothing that sounds unfinished ever does.
"""

from dataclasses import dataclass

from sayso.voice.turn_words import WordsKind

# The model-agreed early wait is a share of the pause, but never more than a cap: with a long
# pause (5 s) a finished command used to wait 1.5 s and a finished sentence 2.5 s.
FIXED_SHARE, FIXED_MIN_S, FIXED_MAX_S = 0.3, 0.7, 1.0
SOONER_SHARE, SOONER_MIN_S, SOONER_MAX_S = 0.5, 1.0, 1.5
COMPOSING_EXTRA_S, UNFINISHED_EXTRA_S, MODEL_UNSURE_EXTRA_S = 1.0, 2.0, 1.0
# Probabilities of "finished". Starting values, to be tuned on the owner's cases.
FIXED_GATE, FINISHED_GATE, UNFINISHED_GATE = 0.30, 0.85, 0.15


@dataclass(frozen=True)
class Wait:
    seconds: float
    reason: str  # for the log


def wait_for(pause_s: float, kind: WordsKind, verdict: float | None, *, smart: bool) -> Wait:
    usual = Wait(pause_s, "pause")
    if not smart or kind is WordsKind.STRICT:
        return usual
    if kind is WordsKind.UNFINISHED:  # the words overrule the model
        return Wait(pause_s + UNFINISHED_EXTRA_S, "unfinished")
    if kind is WordsKind.COMPOSING:
        if verdict is not None and verdict >= FINISHED_GATE:
            return usual
        return Wait(pause_s + COMPOSING_EXTRA_S, "composing")
    if verdict is None:
        return usual
    if verdict < UNFINISHED_GATE:
        return Wait(pause_s + MODEL_UNSURE_EXTRA_S, "model_unsure")
    if kind is WordsKind.FIXED and verdict >= FIXED_GATE:
        early = max(FIXED_MIN_S, min(FIXED_SHARE * pause_s, FIXED_MAX_S))
        return Wait(min(pause_s, early), "fixed_short")
    if kind is WordsKind.OTHER and verdict >= FINISHED_GATE:
        early = max(SOONER_MIN_S, min(SOONER_SHARE * pause_s, SOONER_MAX_S))
        return Wait(min(pause_s, early), "finished_short")
    return usual
