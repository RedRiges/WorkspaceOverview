"""The mock must obey the same action contract as a real adapter."""

from dataclasses import replace

import pytest

from workspace_overview.backends.mock import Action, MockBackend
from workspace_overview.core.backend import BackendError
from workspace_overview.core.models import Window


def test_move_active_window_keeps_desktop_and_clears_focus():
    backend = MockBackend.demo()
    before = backend.snapshot()
    backend.move_window(101, 30)
    after = backend.snapshot()
    assert after.active_workspace_id == 10
    assert after.active_window_id is None
    assert after.window(101).workspace_id == 30
    assert before.window(101).workspace_id == 10
    assert backend.actions == [Action("move", 101, 30)]


def test_activation_switches_workspace_and_restores_minimized_window():
    backend = MockBackend.demo()
    backend.activate_window(202)
    assert backend.snapshot().active_workspace_id == 20
    assert backend.snapshot().active_window_id == 202
    assert not backend.snapshot().window(202).minimized


@pytest.mark.parametrize("activate_window", [False, True])
def test_pinned_windows_follow_active_workspace_and_keep_lifetime(activate_window):
    backend = MockBackend.demo()
    pinned = Window(301, 10, "Pinned", pinned=True)
    backend.add_window(pinned)
    if activate_window:
        backend.activate_window(202)
    else:
        backend.activate_workspace(20)
    assert backend.snapshot().window(301) == replace(pinned, workspace_id=20)
    assert backend.snapshot().window(101).workspace_id == 10
    backend.activate_window(301, expected_lifetime=pinned.lifetime)
    assert backend.snapshot().active_window_id == 301
    assert backend.snapshot().active_workspace_id == 20
    assert backend.actions[-1] == Action("activate", 301)


def test_pinned_windows_follow_simulated_external_workspace_changes():
    backend = MockBackend.demo()
    pinned = Window(301, 20, "Pinned", pinned=True)
    backend.add_window(pinned)
    assert backend.snapshot().window(301).workspace_id == 10
    snapshot = replace(
        backend.snapshot(), active_workspace_id=30, active_window_id=None
    )
    backend.set_snapshot(snapshot)
    assert backend.snapshot().window(301).workspace_id == 30
    assert MockBackend(snapshot).snapshot().window(301).workspace_id == 30
    assert not backend.actions


@pytest.mark.parametrize("window,workspace", [(999, 20), (101, 999)])
def test_invalid_move_cannot_partially_change_state(window, workspace):
    backend = MockBackend.demo()
    before = backend.snapshot()
    with pytest.raises(BackendError):
        backend.move_window(window, workspace)
    assert backend.snapshot() == before
    assert not backend.actions


def test_failure_is_one_shot_and_does_not_change_state():
    backend = MockBackend.demo()
    before = backend.snapshot()
    backend.fail_next("activate", "Activation denied")
    with pytest.raises(BackendError, match="Activation denied"):
        backend.activate_window(102)
    assert backend.snapshot() == before
    backend.activate_window(102)
    assert backend.snapshot().active_window_id == 102


def test_synthetic_images_and_missing_preview():
    backend = MockBackend.demo()
    preview = backend.capture_preview(101)
    assert len(preview.pixels) == preview.width * preview.height * 3
    assert preview == backend.capture_preview(101)
    assert preview != backend.capture_preview(102)
    assert backend.capture_preview(202) is None
    backend.remove_window(101)
    with pytest.raises(BackendError):
        backend.capture_preview(101)
