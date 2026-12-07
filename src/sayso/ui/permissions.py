"""What each permission is for, and what to turn off when one is missing.

Pure logic with no macOS imports. Reading and requesting the real statuses is
in permissions_mac.py.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class Permission(StrEnum):
    MICROPHONE = "microphone"
    SPEECH = "speech"
    INPUT_MONITORING = "input_monitoring"
    ACCESSIBILITY = "accessibility"


class PermissionState(StrEnum):
    GRANTED = "granted"
    NOT_ASKED = "not_asked"
    DENIED = "denied"


class Feature(StrEnum):
    VOICE = "voice"  # recording and recognising speech
    HOTKEY = "hotkey"  # noticing the key press
    CONTROL = "control"  # pressing keys, scrolling and typing


@dataclass(frozen=True)
class PermissionRow:
    permission: Permission
    title: str
    why: str
    state: PermissionState
    action: str | None
    note: str | None


_TITLES = {
    Permission.MICROPHONE: "Microphone",
    Permission.SPEECH: "Speech Recognition",
    Permission.INPUT_MONITORING: "Input Monitoring",
    Permission.ACCESSIBILITY: "Accessibility",
}
_WHY = {
    Permission.MICROPHONE: "So SaySo can hear you while you hold the hotkey.",
    Permission.SPEECH: "So your speech can be turned into text. This happens on your Mac.",
    Permission.INPUT_MONITORING: "So SaySo can notice when you press and release the hotkey.",
    Permission.ACCESSIBILITY: "So SaySo can press keys, scroll and type for you.",
}
_FEATURE = {
    Permission.MICROPHONE: Feature.VOICE,
    Permission.SPEECH: Feature.VOICE,
    Permission.INPUT_MONITORING: Feature.HOTKEY,
    Permission.ACCESSIBILITY: Feature.CONTROL,
}
_RELAUNCH_NOTE = "After you allow it in System Settings, quit and reopen SaySo."
ACTION_ALLOW = "Allow"
ACTION_OPEN_SETTINGS = "Open System Settings"


def _state(states: Mapping[Permission, PermissionState], permission: Permission) -> PermissionState:
    return states.get(permission, PermissionState.NOT_ASKED)


def _action(state: PermissionState) -> str | None:
    if state is PermissionState.GRANTED:
        return None
    return ACTION_ALLOW if state is PermissionState.NOT_ASKED else ACTION_OPEN_SETTINGS


def describe_permissions(states: Mapping[Permission, PermissionState]) -> list[PermissionRow]:
    rows = []
    for permission in Permission:
        state = _state(states, permission)
        needs_relaunch = permission is Permission.INPUT_MONITORING and (
            state is not PermissionState.GRANTED
        )
        rows.append(
            PermissionRow(
                permission,
                _TITLES[permission],
                _WHY[permission],
                state,
                _action(state),
                _RELAUNCH_NOTE if needs_relaunch else None,
            )
        )
    return rows


def disabled_features(states: Mapping[Permission, PermissionState]) -> dict[Feature, str]:
    """Features that cannot work yet, each with a reason that names the missing permission."""
    disabled: dict[Feature, str] = {}
    for permission in Permission:
        if _state(states, permission) is PermissionState.GRANTED:
            continue
        feature = _FEATURE[permission]
        if feature not in disabled:
            disabled[feature] = f"{_TITLES[permission]} is not allowed yet."
    return disabled
