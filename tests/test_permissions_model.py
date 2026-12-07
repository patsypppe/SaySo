from sayso.ui.permissions import (
    Feature,
    Permission,
    PermissionState,
    describe_permissions,
    disabled_features,
)

ALL_GRANTED = {permission: PermissionState.GRANTED for permission in Permission}


def with_state(permission: Permission, state: PermissionState) -> dict[Permission, PermissionState]:
    return {**ALL_GRANTED, permission: state}


def test_each_permission_row_explains_why() -> None:
    rows = describe_permissions(ALL_GRANTED)
    assert [row.permission for row in rows] == list(Permission)
    assert all(row.title and row.why for row in rows)
    assert len({row.why for row in rows}) == len(rows)


def test_missing_status_counts_as_not_asked() -> None:
    rows = describe_permissions({})
    assert all(row.state is PermissionState.NOT_ASKED for row in rows)
    assert all(row.action == "Allow" for row in rows)


def test_action_depends_on_state() -> None:
    by_state = {
        state: describe_permissions(with_state(Permission.MICROPHONE, state))[0].action
        for state in PermissionState
    }
    assert by_state == {
        PermissionState.GRANTED: None,
        PermissionState.NOT_ASKED: "Allow",
        PermissionState.DENIED: "Open System Settings",
    }


def test_denied_permission_disables_only_its_feature() -> None:
    disabled = disabled_features(with_state(Permission.MICROPHONE, PermissionState.DENIED))
    assert list(disabled) == [Feature.VOICE]
    assert "Microphone" in disabled[Feature.VOICE]


def test_input_monitoring_disables_only_the_hotkey() -> None:
    disabled = disabled_features(with_state(Permission.INPUT_MONITORING, PermissionState.NOT_ASKED))
    assert list(disabled) == [Feature.HOTKEY]


def test_speech_not_asked_disables_voice_and_names_speech_recognition() -> None:
    disabled = disabled_features(with_state(Permission.SPEECH, PermissionState.NOT_ASKED))
    assert "Speech Recognition" in disabled[Feature.VOICE]


def test_all_granted_disables_nothing() -> None:
    assert disabled_features(ALL_GRANTED) == {}


def test_nothing_granted_disables_every_feature() -> None:
    assert set(disabled_features({})) == {Feature.VOICE, Feature.HOTKEY, Feature.CONTROL}


def test_accessibility_disables_only_control() -> None:
    disabled = disabled_features(with_state(Permission.ACCESSIBILITY, PermissionState.DENIED))
    assert list(disabled) == [Feature.CONTROL]
    assert "Accessibility" in disabled[Feature.CONTROL]


def test_relaunch_note_shown_for_input_monitoring_until_granted() -> None:
    rows = describe_permissions(with_state(Permission.INPUT_MONITORING, PermissionState.NOT_ASKED))
    note = next(row.note for row in rows if row.permission is Permission.INPUT_MONITORING)
    assert note is not None
    assert "reopen" in note.lower()
    granted = describe_permissions(ALL_GRANTED)
    assert all(row.note is None for row in granted)


def test_other_permissions_have_no_relaunch_note() -> None:
    rows = describe_permissions({})
    notes = {row.permission: row.note for row in rows}
    assert notes[Permission.MICROPHONE] is None
    assert notes[Permission.SPEECH] is None
