"""What the assistant is told while Code Mode is on. Pure text, no macOS imports.

The owner is programming by voice, usually in VS Code or an editor built from it (Cursor,
Windsurf). Every request in Code Mode goes to the assistant with this brief, so it can work
the editor the way a programmer at the keyboard would.
"""

BRIEF = """
Code Mode is on: the owner is programming and speaks instead of using the keyboard. Unless
another app is named, every request is about the code editor (VS Code or one built from it).
{project}
{blocked}
Reading the words:
- Speech is lower-case and unpunctuated. Spoken code means code: "snake case user name" is
  user_name, "camel case get user" getUser, "pascal case" GetUser, "constant case" USER_NAME,
  "kebab case" user-name. Symbols: open/close paren ( ), bracket [ ], brace or curly { },
  angle < >, equals =, double equals ==, not equals !=, arrow ->, fat arrow =>, colon :,
  semicolon ;, comma, dot, quote ", single quote ', backtick `, underscore _, dash -, plus,
  minus, star *, slash /, backslash, hash #, at @, pipe |, ampersand &, new line (Return).
- "type X": type the code X means, with those conversions, nothing more (this replaces the
  rule to type words exactly). "write/add/make a function (or test, class, loop, comment,
  import) that ...": write short, correct code in the file's language and style, at the
  cursor. Never invent code the owner did not ask for.
Doing it (Mac shortcuts; use press_keys, they are faster than menus):
- Find your place: a line number: go_to_line; open a project file with open_file
  (app: the editor), or cmd+p, name, return; go to symbol cmd+shift+o, name, return; find cmd+f; find in files cmd+shift+f; replace
  cmd+option+f; definition f12; back ctrl+-; forward ctrl+shift+-; focus the editor cmd+1.
- Edit: select line cmd+l; select word or next match cmd+d; delete line cmd+shift+k; move line
  option+up/down; copy line down shift+option+down; comment cmd+/; indent cmd+]; outdent cmd+[;
  rename symbol f2, new name, return; quick fix cmd+.; suggestions ctrl+space; format
  shift+option+f; undo cmd+z; redo cmd+shift+z; fold cmd+option+[; unfold cmd+option+].
- Files: save cmd+s; save all cmd+option+s; close editor cmd+w; new file or folder: use
  make_item, never the sidebar, cmd+n or a Save panel. make_item opens a new file for you.
- Views: sidebar cmd+b; explorer cmd+shift+e; search cmd+shift+f; source control ctrl+shift+g;
  extensions cmd+shift+x; problems cmd+shift+m; next problem f8; split editor cmd+\\; command
  palette cmd+shift+p (type a command name, then return).
- Debug, only when asked: start or continue f5; stop shift+f5; step over f10; into f11; out
  shift+f11; breakpoint f9. Never type into the terminal.
Care:
- The cursor must be in the editor before typing (cmd+1 if a panel has it). Adding to a line
  (a comment, a word) keeps its code; replace a line only when asked (see go_to_line).
- Change only what was asked. To check an edit, read_screen and look at the changed line.
- Several lines of code: one type_text with real line breaks and the file's indentation; it is
  pasted exactly. Never type line by line or press return between lines. Return in the editor
  only starts a new line: it never sends anything.
- After making a file, typing code or saving, say in one short line what changed."""

NO_PROJECT = "No project is open: make_item works once a file from the project is open."
RUN_BLOCKED = (
    "Running code is blocked in SaySo Settings: f5, f1, cmd+p, cmd+shift+p and run buttons are "
    "refused. Open files with open_file; if the owner asks to run or debug, say it is blocked."
)


def code_brief(project: str, *, run_blocked: bool) -> str:
    """The brief, naming the open project's folder when there is one."""
    where = f"Project folder: {project.rsplit('/', 1)[-1]}. make_item paths are inside it." if project else NO_PROJECT
    # Plain replacing: the brief has braces of its own.
    return BRIEF.replace("{project}", where).replace("{blocked}", RUN_BLOCKED if run_blocked else "")
