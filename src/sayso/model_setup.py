"""Reading the owner's .env once, and building the model from the saved settings."""

from dataclasses import replace
from pathlib import Path

from sayso.brain.model_client import ModelClient
from sayso.safety import is_safe_base_url
from sayso.storage.config import Config, load_config, save_config
from sayso.storage.keys import KeyStore, KeyStoreError
from sayso.voice.stt_cloud import TIMEOUT_S as WHISPER_TIMEOUT_S
from sayso.voice.stt_cloud import Transcriber

NAMES = ("API_KEY", "API_BASE_URL", "MODEL")
MAX_ENV_BYTES = 64_000


class SetupError(Exception):
    """Safe to show. Never holds a value from the file or the Keychain."""


def read_env(path: Path) -> dict[str, str]:
    try:
        with path.open("rb") as file:
            text = file.read(MAX_ENV_BYTES).decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise SetupError("could not read the settings file") from None
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip().removeprefix("export ")
        if line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip().strip("'\"")
    return values


def import_env(env_path: Path, config_path: Path, keys: KeyStore) -> None:
    """The key goes to the Keychain; the address and model name to config.json."""
    values = read_env(env_path)
    missing = [name for name in NAMES if not values.get(name)]
    if missing:
        raise SetupError(f"missing in the settings file: {', '.join(missing)}")
    if not is_safe_base_url(values["API_BASE_URL"]):
        raise SetupError("API_BASE_URL must be an https address")
    loaded = load_config(config_path)
    if loaded.warning:
        raise SetupError(f"fix config.json first. {loaded.warning}")
    config = replace(
        loaded.config, agent_base_url=values["API_BASE_URL"], agent_model=values["MODEL"]
    )
    try:
        keys.save(values["API_KEY"])
        save_config(config, config_path)
    except KeyStoreError as error:
        raise SetupError(str(error)) from None
    except (OSError, ValueError):
        raise SetupError("could not save config.json") from None


def _load_key(config: Config, keys: KeyStore) -> str | None:
    """None when no model is set up. SetupError when it is set up but has no key."""
    if not config.agent_base_url:
        return None
    try:
        key = keys.load()
    except KeyStoreError as error:
        raise SetupError(str(error)) from None
    if not key:
        raise SetupError("no model key is saved in the Keychain")
    return key


def _client(config: Config, key: str) -> ModelClient:
    return ModelClient(
        config.agent_base_url,
        config.agent_model,
        key,
        timeout_s=config.agent_request_timeout_s,
        effort=config.agent_effort,
    )


def build_model(config: Config, keys: KeyStore) -> ModelClient | None:
    """None when no model is set up. SetupError when it is set up but cannot be used."""
    key = _load_key(config, keys)
    return None if key is None else _client(config, key)


def build_services(config: Config, keys: KeyStore) -> tuple[ModelClient | None, Transcriber | None]:
    """The assistant and whisper, from one Keychain read: same address, same key."""
    key = _load_key(config, keys)
    if key is None:
        return None, None
    whisper = Transcriber(config.agent_base_url, key, language=config.language, timeout_s=WHISPER_TIMEOUT_S)
    return _client(config, key), whisper
