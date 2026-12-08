"""The tools the model may call. There is no shell or script tool, on purpose."""

from typing import Any

FINISH = "finish"


def _tool(tool: str, description: str, /, **properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        },
    }


_TEXT = {"type": "string"}

TOOLS: list[dict[str, Any]] = [
    _tool("open_app", "Open an app or bring it to the front.", name=_TEXT),
    _tool("quit_app", "Ask an app to quit normally.", name=_TEXT),
    _tool(
        "press_keys",
        "Press one key with modifiers, e.g. cmd+shift+p, return, cmd+[.",
        keys=_TEXT,
    ),
    _tool("type_text", "Insert text at the cursor; does not press return.", text=_TEXT),
    _tool("list_menu", "List the front app's menus."),
    _tool("choose_menu_item", "Choose an item by its list_menu path.", path=_TEXT),
    _tool(
        "read_screen",
        "Read the front window: numbered elements on screen. With find (a few words of a link,"
        " button or item), search the whole window, also off screen, for clickable matches.",
        find=_TEXT,
    ),
    _tool(
        "read_text",
        "Read the window's text, to summarise it or read it out.",
    ),
    _tool("click_element", "Click an element by its read_screen number.", id={"type": "integer"}),
    _tool(
        "scroll",
        "Scroll the window under the pointer.",
        direction={"type": "string", "enum": ["up", "down"]},
        amount={"type": "string", "enum": ["little", "page", "edge"]},
    ),
    _tool("open_url", "Open an https link.", url=_TEXT),
    _tool(
        "open_folder",
        "Open a saved folder in the named app (Finder if app is empty).",
        name=_TEXT,
        app=_TEXT,
    ),
    _tool(
        "open_file",
        "Open a file from the saved folders by name in the named app (usual app if empty). "
        "Never open files with keys.",
        name=_TEXT,
        app=_TEXT,
    ),
    _tool(
        FINISH,
        "End the task. Put it after your last step when no checking is needed.",
        message=_TEXT,
        ok={"type": "boolean"},
        choices={
            "type": "array",
            "items": _TEXT,
            "description": "Up to 3 readings when asking; else empty.",
        },
    ),
]

GO_TO_LINE = _tool(
    "go_to_line",
    "Code editor only: go to or scroll to a line of the open file; the cursor ends at the end "
    "of the line, and the reply gives its text. "
    "Never use keys for this. Then type to add there (a comment after two spaces); to replace "
    "the line, cmd+shift+left (its code, not the indent), then type.",
    line={"type": "integer"},
)
# Whenever a code editor is in front, in Code Mode or not: going to a line changes no file.
EDITOR_TOOLS: list[dict[str, Any]] = [*TOOLS[:-1], GO_TO_LINE, TOOLS[-1]]

MAKE_ITEM = "make_item"
# Only in Code Mode, and only inside the project open in the editor.
CODE_TOOLS: list[dict[str, Any]] = [
    *TOOLS[:-1],
    _tool(
        MAKE_ITEM,
        "Make a new empty file or folder in the open project. folder is a path inside the "
        "project, such as src/utils, or empty for its top. A new file opens in the editor.",
        kind={"type": "string", "enum": ["file", "folder"]},
        name=_TEXT,
        folder=_TEXT,
    ),
    GO_TO_LINE,
    TOOLS[-1],  # finish stays last
]
