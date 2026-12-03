"""Short wording for what SaySo did. Never includes typed text or a search query."""

from sayso.models import Action, ActionName, ActionResult

_PHRASES = {
    ActionName.OPEN_APP: "open {name}",
    ActionName.SWITCH_APP: "switch to {name}",
    ActionName.QUIT_APP: "quit {name}",
    ActionName.OPEN_SITE: "open {name}",
    ActionName.SEARCH_GOOGLE: "Google search",
    ActionName.NEW_TAB: "new tab in {name}",
    ActionName.NEXT_TAB: "next tab in {name}",
    ActionName.PREVIOUS_TAB: "previous tab in {name}",
    ActionName.SELECT_TAB: "tab {number} in {name}",
    ActionName.LAST_TAB: "last tab in {name}",
    ActionName.CLOSE_TAB: "close tab in {name}",
    ActionName.REOPEN_TAB: "reopen tab in {name}",
    ActionName.SCROLL: "scroll {direction}",
    ActionName.TYPE_TEXT: "typing",
}
_VERIFIED = {
    ActionName.OPEN_APP: "Opened {name}.",
    ActionName.SWITCH_APP: "Switched to {name}.",
    ActionName.QUIT_APP: "Quit {name}.",
    ActionName.NEW_TAB: "Opened {name}.",  # only verified when it had to be launched
    ActionName.TYPE_TEXT: "Typed the text.",
}


def phrase(action: Action) -> str:
    args = {"name": "", "number": "", "direction": "", **action.args}
    return _PHRASES[action.name].format_map(args)


def describe(action: Action, result: ActionResult) -> str:
    if result.status == "verified":
        wording = _VERIFIED.get(action.name)
        return f"Done: {phrase(action)}." if wording is None else wording.format_map(action.args)
    if result.status == "sent_unconfirmed":
        extra = f" {result.reason}" if result.reason else ""
        return f"Sent: {phrase(action)}.{extra}"
    if result.status == "cancelled":
        return "Stopped."
    return result.reason or "That did not work."
