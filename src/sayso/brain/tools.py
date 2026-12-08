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
    _tool("read_screen", "Read the front window: title, numbered elements."),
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
