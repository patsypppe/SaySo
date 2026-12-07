"""Opening a file by name: every rule, with a pretend Mac. Nothing is opened for real."""

from sayso.actions.backend_base import BackendError, FileFacts
from sayso.actions.executor import CancelToken, Executor
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config, Folder
from tests.fakes import FakeBackend, FakeClock

ROOT = "/Users/me/SaySo"
CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode", "/Applications/Visual Studio Code.app")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
SCRIPT = AppInfo("Script Editor", "com.apple.ScriptEditor2")
LAUNCHER = AppInfo("Python Launcher", "org.python.PythonLauncher")
TEXTEDIT = AppInfo("TextEdit", "com.apple.TextEdit")
FINDER = AppInfo("Finder", "com.apple.finder")


def run(
    path: str = f"{ROOT}/src/keys.py",
    *,
    app: AppInfo | None = CODE,
    folders: tuple[Folder, ...] = (Folder("SaySo", ROOT),),
    facts: dict[str, FileFacts] | None = None,
    defaults: dict[str, AppInfo] | None = None,
    token: CancelToken | None = None,
    errors: dict[str, Exception] | None = None,
):
    backend = FakeBackend(
        front=CODE, running=(CODE, FINDER), facts=facts, default_apps=defaults, errors=errors
    )
    executor = Executor(backend, FakeClock(), Config(folders=folders))
    args = {"name": path.rsplit("/", 1)[-1], "path": path, "folder": ROOT}
    if app is not None:
        args |= {"bundle_id": app.bundle_id, "app_name": app.name}
        if app.path:
            args["app_path"] = app.path
    return executor.run(Action(ActionName.OPEN_FILE, args), token or CancelToken()), backend


def test_open_file_in_named_app() -> None:
    result, backend = run()
    assert result.status == "sent_unconfirmed"
    assert backend.calls_to("open_file") == [(f"{ROOT}/src/keys.py", CODE)]
    assert backend.calls_to("press") == []  # never a key press


def test_open_file_outside_saved_folders_blocked() -> None:
    result, backend = run(f"/etc/passwd")
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_dot_dot_cannot_leave_the_folder() -> None:
    result, backend = run(f"{ROOT}/../secret.txt")
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_file_removed_folder_blocked() -> None:
    result, backend = run(folders=())
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_file_in_terminal_blocked() -> None:
    result, backend = run(app=TERMINAL)
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_file_in_script_editor_blocked() -> None:
    result, backend = run(app=SCRIPT)
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_key_file_blocked_even_in_vs_code() -> None:
    for name in (".env", "server.pem", "id_rsa"):
        result, backend = run(f"{ROOT}/{name}")
        assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_py_with_python_launcher_default_blocked() -> None:
    result, backend = run(app=None, defaults={"py": LAUNCHER})
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_text_with_the_usual_app() -> None:
    path = f"{ROOT}/notes.txt"
    result, backend = run(path, app=None, defaults={"txt": TEXTEDIT})
    assert result.status == "sent_unconfirmed"
    assert backend.calls_to("open_file") == [(path, TEXTEDIT)]


def test_executable_without_an_app_blocked() -> None:
    path = f"{ROOT}/tool"
    result, backend = run(
        path, app=None, defaults={}, facts={path: FileFacts(executable=True)}
    )
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_runnable_extension_in_an_editor_is_allowed() -> None:
    result, backend = run(f"{ROOT}/run.sh")
    assert result.status == "sent_unconfirmed"
    assert backend.calls_to("open_file")


def test_open_package_blocked() -> None:
    path = f"{ROOT}/Thing.app"
    result, backend = run(path, facts={path: FileFacts(package=True, regular=False)})
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_missing_file_blocked() -> None:
    path = f"{ROOT}/gone.py"
    result, backend = run(path, facts={path: FileFacts(exists=False, regular=False)})
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_open_file_respects_cancel_before_opening() -> None:
    token = CancelToken()
    token.cancel()
    result, backend = run(token=token)
    assert result.status == "cancelled" and backend.calls_to("open_file") == []


def test_blocked_by_the_owner_switch() -> None:
    backend = FakeBackend(front=CODE, running=(CODE,))
    config = Config(folders=(Folder("SaySo", ROOT),), blocked_apps=(CODE.bundle_id,))
    args = {"name": "keys.py", "path": f"{ROOT}/keys.py", "folder": ROOT,
            "bundle_id": CODE.bundle_id, "app_name": CODE.name}
    result = Executor(backend, FakeClock(), config).run(Action(ActionName.OPEN_FILE, args), CancelToken())
    assert result.status == "blocked" and backend.calls_to("open_file") == []


def test_backend_failure_is_reported_not_raised() -> None:
    result, _ = run(errors={"open_file": BackendError("the app was not found")})
    assert result.status == "failed"
