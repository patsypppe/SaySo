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
    _tool("open_app", "Launch an installed app or bring it to the front.", name=_TEXT),
    _tool("quit_app", "Ask an installed app to quit normally.", name=_TEXT),
    _tool(
        "press_keys",
        "Press one key with modifiers in the front app, e.g. cmd+shift+p, return, tab, cmd+[.",
        keys=_TEXT,
    ),
    _tool("type_text", "Insert text where the cursor is. Does not press return.", text=_TEXT),
    _tool("list_menu", "List the front app's menu items."),
    _tool("choose_menu_item", "Choose an item, using a path from list_menu.", path=_TEXT),
    _tool("read_screen", "Read the front window: title and numbered elements."),
    _tool("click_element", "Click an element by its number from read_screen.", id={"type": "integer"}),
    _tool("scroll", "Scroll the window under the pointer.", direction={"type": "string", "enum": ["up", "down"]}),
    _tool("open_url", "Open an https link in the default browser.", url=_TEXT),
    _tool("open_folder", "Open one of the owner's saved folders in Finder.", name=_TEXT),
    _tool(
        FINISH,
        "End the task. Put it after your last step in the same reply when no checking is needed.",
        message={"type": "string", "description": "One short sentence for the person."},
        ok={"type": "boolean"},
        choices={
            "type": "array",
            "items": _TEXT,
            "description": "Up to 3 short readings to pick from when asking; otherwise empty.",
        },
    ),
]
