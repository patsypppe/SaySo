"""Reading, requesting and opening the real macOS permissions (macOS only)."""

from collections.abc import Callable

import AppKit
import ApplicationServices as AS
import AVFoundation
import Foundation
import Speech
from PyObjCTools import AppHelper

from sayso.ui.permissions import Permission, PermissionState
from sayso.voice.audio import microphone_status
from sayso.voice.hotkey_tap import input_monitoring_allowed, request_input_monitoring

AUTHORIZED = 3
NOT_DETERMINED = 0
SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?"
SETTINGS_PANE = {
    Permission.MICROPHONE: "Privacy_Microphone",
    Permission.SPEECH: "Privacy_SpeechRecognition",
    Permission.INPUT_MONITORING: "Privacy_ListenEvent",
    Permission.ACCESSIBILITY: "Privacy_Accessibility",
}


def state_from_status(status: int) -> PermissionState:
    """Microphone and Speech Recognition use 0 not asked and 3 allowed; 1 and 2 mean no."""
    if status == AUTHORIZED:
        return PermissionState.GRANTED
    return PermissionState.NOT_ASKED if status == NOT_DETERMINED else PermissionState.DENIED


class MacPermissions:
    def __init__(self) -> None:
        self._asked_input_monitoring = False
        self._asked_accessibility = False

    def _accessibility(self) -> PermissionState:
        if AS.AXIsProcessTrusted():
            return PermissionState.GRANTED
        return PermissionState.DENIED if self._asked_accessibility else PermissionState.NOT_ASKED

    def current_states(self) -> dict[Permission, PermissionState]:
        if input_monitoring_allowed():
            monitoring = PermissionState.GRANTED
        elif self._asked_input_monitoring:
            monitoring = PermissionState.DENIED
        else:
            monitoring = PermissionState.NOT_ASKED
        return {
            Permission.MICROPHONE: state_from_status(microphone_status()),
            Permission.SPEECH: state_from_status(
                int(Speech.SFSpeechRecognizer.authorizationStatus())
            ),
            Permission.INPUT_MONITORING: monitoring,
            Permission.ACCESSIBILITY: self._accessibility(),
        }

    def request(self, permission: Permission, done: Callable[[], None]) -> None:
        """Ask macOS. `done` runs on the main thread when the answer is in."""

        def finished(*_args: object) -> None:
            AppHelper.callAfter(done)

        if permission is Permission.MICROPHONE:
            AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVFoundation.AVMediaTypeAudio, finished
            )
        elif permission is Permission.SPEECH:
            Speech.SFSpeechRecognizer.requestAuthorization_(finished)
        elif permission is Permission.INPUT_MONITORING:
            self._asked_input_monitoring = True
            # macOS refuses at once with no pop-up, so take the owner to the switch.
            if not request_input_monitoring():
                self.open_settings(permission)
            finished()
        else:
            self._asked_accessibility = True
            AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True})
            finished()

    def open_settings(self, permission: Permission) -> None:
        url = Foundation.NSURL.URLWithString_(SETTINGS_URL + SETTINGS_PANE[permission])
        AppKit.NSWorkspace.sharedWorkspace().openURL_(url)
