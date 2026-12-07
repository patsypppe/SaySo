"""The model key, kept in the macOS Keychain and nowhere else."""

from typing import Protocol

SERVICE = "SaySo"
ACCOUNT = "model_api_key"


class KeyStoreError(Exception):
    """The Keychain could not be used. Carries no details: they might hold the key."""


class Keychain(Protocol):
    def set_password(self, service: str, username: str, password: str) -> None: ...

    def get_password(self, service: str, username: str) -> str | None: ...


class KeyStore:
    def __init__(self, keychain: Keychain) -> None:
        self._keychain = keychain

    def save(self, key: str) -> None:
        try:
            self._keychain.set_password(SERVICE, ACCOUNT, key)
        except Exception:  # noqa: BLE001
            raise KeyStoreError("could not save to the Keychain") from None

    def load(self) -> str | None:
        try:
            return self._keychain.get_password(SERVICE, ACCOUNT)
        except Exception:  # noqa: BLE001
            raise KeyStoreError("could not read the Keychain") from None


def default_key_store() -> KeyStore:
    # The macOS backend by name: keyring must never fall back to a plain-text file.
    from keyring.backends.macOS import Keyring

    return KeyStore(Keyring())
