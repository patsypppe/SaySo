import json
from pathlib import Path

import pytest

from sayso.model_setup import SetupError, build_model, build_services, import_env
from sayso.storage.config import Config, load_config, save_config
from sayso.storage.keys import ACCOUNT, SERVICE, KeyStore, KeyStoreError

KEY = "sk-secret-key"
GOOD = f"# note\nAPI_KEY={KEY}\nexport MODEL = 'glm-5.3-flash'\nAPI_BASE_URL=\"https://x.org/v1\"\n"


class FakeKeychain:
    def __init__(self, error: Exception | None = None) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.error = error

    def set_password(self, service: str, account: str, value: str) -> None:
        if self.error:
            raise self.error
        self.items[(service, account)] = value

    def get_password(self, service: str, account: str) -> str | None:
        if self.error:
            raise self.error
        return self.items.get((service, account))


def env(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def test_import_puts_the_key_in_the_keychain_and_the_rest_in_config(tmp_path: Path) -> None:
    keychain, config_path = FakeKeychain(), tmp_path / "config.json"
    save_config(Config(scroll_pixels=99), config_path)
    import_env(env(tmp_path, GOOD), config_path, KeyStore(keychain))
    assert keychain.items == {(SERVICE, ACCOUNT): KEY}
    config = load_config(config_path).config
    assert (config.agent_model, config.agent_base_url) == ("glm-5.3-flash", "https://x.org/v1")
    assert config.scroll_pixels == 99
    assert KEY not in config_path.read_text(encoding="utf-8")


@pytest.mark.parametrize("missing", ["API_KEY", "API_BASE_URL", "MODEL"])
def test_import_names_what_is_missing_and_saves_nothing(tmp_path: Path, missing: str) -> None:
    text = "\n".join(line for line in GOOD.splitlines() if missing not in line)
    keychain = FakeKeychain()
    with pytest.raises(SetupError, match=missing):
        import_env(env(tmp_path, text), tmp_path / "config.json", KeyStore(keychain))
    assert keychain.items == {}


def test_import_refuses_a_plain_http_address(tmp_path: Path) -> None:
    keychain = FakeKeychain()
    path = env(tmp_path, GOOD.replace("https://", "http://"))
    with pytest.raises(SetupError, match="https"):
        import_env(path, tmp_path / "config.json", KeyStore(keychain))
    assert keychain.items == {}


def test_import_never_overwrites_a_damaged_config(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("{ broken", encoding="utf-8")
    keychain = FakeKeychain()
    with pytest.raises(SetupError, match="config.json"):
        import_env(env(tmp_path, GOOD), config_path, KeyStore(keychain))
    assert config_path.read_text(encoding="utf-8") == "{ broken" and keychain.items == {}


def test_import_errors_never_contain_the_key(tmp_path: Path) -> None:
    keychain = FakeKeychain(RuntimeError(KEY))
    with pytest.raises(SetupError) as caught:
        import_env(env(tmp_path, GOOD), tmp_path / "config.json", KeyStore(keychain))
    assert KEY not in str(caught.value) and caught.value.__suppress_context__


def test_missing_env_file(tmp_path: Path) -> None:
    with pytest.raises(SetupError, match="could not read"):
        import_env(tmp_path / "nope", tmp_path / "config.json", KeyStore(FakeKeychain()))


def test_key_store_wraps_errors() -> None:
    with pytest.raises(KeyStoreError):
        KeyStore(FakeKeychain(RuntimeError("x"))).load()


def test_no_base_url_means_no_model() -> None:
    assert build_model(Config(), KeyStore(FakeKeychain(RuntimeError("not read")))) is None


def test_model_is_built_from_config_and_keychain() -> None:
    keychain = FakeKeychain()
    config = Config(agent_base_url="https://x.org/v1", agent_model="m")
    with pytest.raises(SetupError, match="key"):
        build_model(config, KeyStore(keychain))
    keychain.set_password(SERVICE, ACCOUNT, KEY)
    assert build_model(config, KeyStore(keychain)) is not None


@pytest.mark.parametrize("url", ["http://x.org", "nonsense", 5])
def test_config_rejects_unsafe_model_addresses(tmp_path: Path, url: object) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"agent_base_url": url}), encoding="utf-8")
    result = load_config(path)
    assert result.warning is not None and result.config.agent_base_url == ""


def test_the_model_gets_the_configured_effort() -> None:
    keychain = FakeKeychain()
    keychain.set_password(SERVICE, ACCOUNT, KEY)
    config = Config(agent_base_url="https://x.org/v1", agent_model="m", agent_effort="high")
    model = build_model(config, KeyStore(keychain))
    assert model is not None and model.effort == "high"


def test_whisper_uses_the_same_address_and_key_read_once() -> None:
    keychain = FakeKeychain()
    keychain.set_password(SERVICE, ACCOUNT, KEY)
    reads: list[int] = []
    store = KeyStore(keychain)
    original = store.load
    store.load = lambda: reads.append(1) or original()  # type: ignore[method-assign]
    model, whisper = build_services(Config(agent_base_url="https://x.org/v1", agent_model="m"), store)
    assert model is not None and whisper is not None and len(reads) == 1


def test_no_model_service_means_no_whisper() -> None:
    assert build_services(Config(), KeyStore(FakeKeychain(RuntimeError("not read")))) == (None, None)
