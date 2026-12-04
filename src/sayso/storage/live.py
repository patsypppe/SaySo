"""The settings in use right now, so a change applies without a restart.

Everything that reads settings holds this and reads it at the moment of use.
Saving swaps `current` in one step.
"""

from typing import Any

from sayso.storage.config import Config


class LiveConfig:
    __slots__ = ("current",)

    def __init__(self, config: Config) -> None:
        self.current = config

    def __getattr__(self, name: str) -> Any:
        return getattr(self.current, name)
