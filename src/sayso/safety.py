"""The rules SaySo enforces in code (spec section 7). No macOS imports.

Each *_block_reason returns None when allowed, else a short sentence for the
owner. The sentences never contain the owner's words or anything on screen.
"""

import fnmatch
import unicodedata
from urllib.parse import urlsplit

from sayso.models import AppInfo, FocusedField

BROWSER_IDS = (
    "com.apple.Safari", "com.google.Chrome", "ai.perplexity.comet", "company.thebrowser.Browser",
    "com.brave.Browser", "com.microsoft.edgemac", "org.mozilla.firefox", "com.vivaldi.Vivaldi",
)  # fmt: skip
# Not airtight: other apps can also run commands.
TERMINAL_IDS = frozenset(
    {
        "com.apple.Terminal",
        "com.apple.ScriptEditor2",
        "com.googlecode.iterm2",
        "dev.warp.Warp-Stable",
        "com.github.wez.wezterm",
        "net.kovidgoyal.kitty",
        "org.alacritty",
        "com.mitchellh.ghostty",
        "co.zeit.hyper",
        "org.tabby",
    }
)
PROTECTED_IDS = frozenset(
    {
        "com.apple.finder",
        "com.apple.dock",
        "com.apple.systemuiserver",
        "com.apple.loginwindow",
        "com.apple.WindowManager",
        "com.apple.controlcenter",
        "com.apple.notificationcenterui",
        "com.apple.Spotlight",
        "local.sayso.app",
    }
)
SYSTEM_PREFIX = "/System/Library/"
LOCAL_HOSTS = ("localhost", "127.0.0.1")
TEXT_ROLES = ("AXTextField", "AXTextArea", "AXComboBox")
# What a document page shows up as in Word (a split group) and similar apps. Never a control.
PAGE_ROLES = ("AXSplitGroup", "AXScrollArea", "AXGroup", "AXLayoutArea", "AXWebArea", "AXUnknown")
SECURE_SUBROLE = "AXSecureTextField"
MAX_TYPED_CHARS = 2000
MAX_PASTED_CHARS = 10_000  # several lines, such as code, go in as one paste
LINE_BREAKS = ("\r\n", "\n", "\r", "\x0b", "\x0c", "\x85", "\u2028", "\u2029", "\t")
JOINERS = frozenset("\u200c\u200d")  # part of emoji and normal spelling
REMOVED_CATEGORIES = ("Cc", "Cf", "Cs")


def quit_block_reason(app: AppInfo) -> str | None:
    if app.bundle_id in PROTECTED_IDS or (app.path or "").startswith(SYSTEM_PREFIX):
        return f"SaySo does not quit {app.name}."
    return None


def keys_block_reason(
    front: AppInfo | None, intended_id: str | None, *, terminal_ok: bool = False
) -> str | None:
    """`terminal_ok` is only ever true for words the owner spoke, with the Settings switch on."""
    if front is None or not intended_id:
        return "Could not tell which app is in front."
    if front.bundle_id != intended_id:
        return "The front app changed, so SaySo stopped."
    if front.bundle_id in TERMINAL_IDS and not terminal_ok:
        return f"SaySo does not type or press keys in {front.name}."
    return None


def typing_block_reason(
    front: AppInfo | None, intended_id: str | None, secure_input: bool, *, terminal_ok: bool = False
) -> str | None:
    if secure_input:
        return "A password field is active. SaySo does not type there."
    return keys_block_reason(front, intended_id, terminal_ok=terminal_ok)


def field_block_reason(
    field: FocusedField | None, *, page_ok: bool = False, terminal_ok: bool = False
) -> str | None:
    """Why typing into the focused element is refused, or None.

    `page_ok` is for apps the owner lists (Word, Pages): their page is a plain area to macOS,
    so such an area is accepted, but never a button, menu or list. `terminal_ok` accepts the
    terminal inside an app such as VS Code, never a password box.
    """
    if field is None:
        return "No text field has the cursor."
    if field.subrole == SECURE_SUBROLE:
        return "SaySo does not type into password fields."
    if is_terminal_field(field):
        return None if terminal_ok else "SaySo does not type into terminals."
    if page_ok and field.role in PAGE_ROLES:
        return None
    if field.role not in TEXT_ROLES or not field.settable:
        return "The cursor is not in a text field SaySo can type into."
    return None


def is_terminal_field(field: FocusedField) -> bool:
    """A terminal inside another app, such as VS Code's. Not airtight."""
    return field.label.strip().casefold().startswith("terminal")


def may_read_selection(field: FocusedField | None, secure_input: bool) -> bool:
    """Selected text is never read from a password box or a terminal."""
    if secure_input or field is None:
        return False
    return field.subrole != SECURE_SUBROLE and not is_terminal_field(field)


def press_block_reason(
    front: AppInfo | None,
    intended_id: str | None,
    key: str,
    modifiers: tuple[str, ...],
    secure_input: bool,
    field: FocusedField | None,
) -> str | None:
    """Rules for any key press the model asks for."""
    if secure_input or (field is not None and field.subrole == SECURE_SUBROLE):
        return "A password field is active. SaySo does not press keys there."
    if field is not None and is_terminal_field(field):
        return "SaySo does not press keys in terminals."
    if refused := keys_block_reason(front, intended_id):
        return refused
    held = set(modifiers)
    if "control" in held and key == "`":
        return "SaySo does not open terminals inside apps."
    if "command" in held and key == "escape" and "option" in held:
        return "SaySo never force quits."
    if "command" in held and key == "q":
        if held - {"command"}:
            return "SaySo does not log out, lock or force quit."
        return quit_block_reason(front) if front else None
    return None


def menu_block_reason(front: AppInfo, path: tuple[str, ...]) -> str | None:
    words = path[-1].casefold()
    top = path[0].casefold()
    if top in ("apple", "terminal") or "force quit" in words:
        return "SaySo does not use that menu item."
    if words.startswith("quit"):
        return quit_block_reason(front)
    return None


def url_block_reason(url: str) -> str | None:
    refused = "SaySo only opens plain https links."
    if not url.startswith("https://") or any(c.isspace() or not c.isprintable() for c in url):
        return refused
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises for a port that is not a number
    except ValueError:
        return refused
    if not parts.hostname or parts.username is not None or parts.password is not None:
        return refused
    return None


def is_safe_base_url(url: str) -> bool:
    """Where the model key may be sent: https, or plain http only to this Mac."""
    if any(c.isspace() or not c.isprintable() for c in url):
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return False
    if not parts.hostname or parts.username is not None or parts.password is not None:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)


_OTHER_NEWLINES = ("\r\n", "\r", "\x0b", "\x0c", "\x85", "\u2028", "\u2029")


def has_line_break(text: str) -> bool:
    return any(mark in text for mark in ("\n", *_OTHER_NEWLINES))


def sanitize_block(text: str) -> str:
    """Several lines kept as they are: line breaks and tabs stay, other control characters go.
    Only ever pasted, never typed as keys, so a line break cannot press Return."""
    for mark in _OTHER_NEWLINES:
        text = text.replace(mark, "\n")
    kept = (
        c for c in text
        if c in "\n\t" or c in JOINERS or unicodedata.category(c) not in REMOVED_CATEGORIES
    )
    return "".join(kept)[:MAX_PASTED_CHARS]


def sanitize_text(text: str) -> str:
    """One line, no control characters, limited length. Never adds a Return."""
    for line_break in LINE_BREAKS:
        text = text.replace(line_break, " ")
    kept = (
        c for c in text if c in JOINERS or unicodedata.category(c) not in REMOVED_CATEGORIES
    )
    return "".join(kept)[:MAX_TYPED_CHARS]


# Files that hold keys or passwords: never opened by voice, even in an editor, so a model
# steered by a web page could not open one and read it back.
KEY_FILE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "*.kdbx",
    "*.keychain*", ".netrc", ".npmrc", ".pypirc", "credentials*", "secrets.*",
)  # fmt: skip
# Apps SaySo never drives by menu or click: a terminal, or an app that runs the script it holds.
CODE_RUNNER_IDS = TERMINAL_IDS | {
    "com.apple.ScriptEditor2",
    "com.apple.PythonLauncher",
    "org.python.PythonLauncher",
    "com.apple.JarLauncher",
}
# Apps whose page can never be typed into without a text field: typed letters would be shortcuts.
NO_PAGE_TYPING_IDS = (
    frozenset(BROWSER_IDS) | CODE_RUNNER_IDS | {"com.apple.shortcuts", "com.apple.Automator"}
)
# Apps that run what they are given. A file is never opened in one of these.
RUNNER_IDS = TERMINAL_IDS | {
    "com.apple.ScriptEditor2",
    "com.apple.Automator",
    "com.apple.shortcuts",
    "com.apple.PythonLauncher",
    "org.python.PythonLauncher",
    "com.apple.JarLauncher",
    "com.apple.installer",
    "com.apple.systempreferences",
}
RUNNABLE_EXTENSIONS = frozenset(
    ".app .command .tool .terminal .sh .bash .zsh .csh .ksh .fish .py .pyw .rb .pl .php .jar "
    ".scpt .scptd .applescript .workflow .action .pkg .mpkg .dmg .prefpane .saver .plugin "
    ".bundle .shortcut .webloc .inetloc .fileloc .url .xpc .osax .dylib .so .exe .bat .ps1".split()
)
WOULD_RUN = 'That file would run. Say which app, such as "in VS Code".'


def key_file_reason(name: str) -> str | None:
    lowered = name.casefold()
    if any(fnmatch.fnmatchcase(lowered, pattern) for pattern in KEY_FILE_PATTERNS):
        return "SaySo does not open files that hold keys or passwords."
    return None


def would_run_reason(name: str, executable: bool, handler: AppInfo | None) -> str | None:
    """Used only when no app was named: the usual app for the file must not run it."""
    suffix = "." + name.rsplit(".", 1)[-1].casefold() if "." in name else ""
    if executable or suffix in RUNNABLE_EXTENSIONS:
        return WOULD_RUN
    if handler is not None and handler.bundle_id in RUNNER_IDS:
        return WOULD_RUN
    return None

