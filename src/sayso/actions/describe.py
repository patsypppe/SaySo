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
    ActionName.OPEN_FOLDER: "open the {name} folder",
    ActionName.OPEN_FILE: "open {name}",
    ActionName.SEND: "send",
    ActionName.UNDO: "undo",
    ActionName.REDO: "redo",
    ActionName.GO_BACK: "go back",
    ActionName.GO_FORWARD: "go forward",
    ActionName.SAVE: "save",
    ActionName.COPY: "copy",
    ActionName.CUT: "cut",
    ActionName.PASTE: "paste",
    ActionName.SELECT_ALL: "select all",
    ActionName.FIND: "find",
    ActionName.RELOAD: "reload",
    ActionName.ZOOM_IN: "zoom in",
    ActionName.ZOOM_OUT: "zoom out",
    ActionName.CLOSE_WINDOW: "close the window",
    ActionName.NEW_WINDOW: "new window",
    ActionName.NEW_LINE: "new line",
    ActionName.COMPOSE_MAIL: "open a draft",
    ActionName.FILL_FIELD: "fill in {field}",
}
_VERIFIED = {
    ActionName.OPEN_APP: "Opened {name}.",
    ActionName.SWITCH_APP: "Switched to {name}.",
    ActionName.QUIT_APP: "Quit {name}.",
    ActionName.NEW_TAB: "Opened {name}.",  # only verified when it had to be launched
}
# Typing never presses Return, so say that and how to do it.
TYPED = "Typed, not sent. Say “send it” to send."


def phrase(action: Action) -> str:
    args = {"name": "", "number": "", "direction": "", "field": "", **action.args}
    return _PHRASES[action.name].format_map(args)


def describe(action: Action, result: ActionResult) -> str:
    if action.name is ActionName.TYPE_TEXT and result.status in ("verified", "sent_unconfirmed"):
        return f"{TYPED} {result.reason}".rstrip()
    if action.name is ActionName.COMPOSE_MAIL and result.status in ("verified", "sent_unconfirmed"):
        return f"Opened a draft to {action.args['to']}. Not sent. Say “send it” to send."
    if action.name is ActionName.FILL_FIELD and result.status in ("verified", "sent_unconfirmed"):
        return f"Filled in the {action.args['field']}. Not sent."
    if action.name is ActionName.OPEN_FILE and result.status in ("verified", "sent_unconfirmed"):
        where = action.args.get("app_name")
        return f"Opened {action.args['name']}" + (f" in {where}." if where else ".")
    if result.status == "verified":
        wording = _VERIFIED.get(action.name)
        return f"Done: {phrase(action)}." if wording is None else wording.format_map(action.args)
    if result.status == "sent_unconfirmed":
        extra = f" {result.reason}" if result.reason else ""
        return f"Pressed: {phrase(action)}.{extra}"
    if result.status == "cancelled":
        return "Stopped."
    return result.reason or "That did not work."
