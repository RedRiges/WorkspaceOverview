"""libwnck adapter contract checks without requiring a display on macOS."""

from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from workspace_overview.backends.x11 import X11Backend
from workspace_overview.core.backend import BackendError
from workspace_overview.core.models import Preview
from workspace_overview.core.overview import Overview
from workspace_overview.previews.cache import PreviewSampler, RamPreviewCache
from workspace_overview.ui.gtk import build_application


@dataclass(eq=False)
class Space:
    screen: object
    number: int

    def get_name(self):
        return f"Desktop {self.number}"

    def get_number(self):
        return self.number

    def activate(self, timestamp):
        assert timestamp == 123
        self.screen.active_space = self


class NativeWindow:
    def __init__(self, screen, xid, space, *, kind="NORMAL", pinned=False):
        self.screen, self.xid, self.space = screen, xid, space
        self.kind, self.pinned = kind, pinned
        self.minimized, self.fullscreen, self.ignore = False, False, False
        self.maximized = False
        self.transient = None

    def get_transient(self):
        return self.transient

    def get_xid(self):
        return self.xid

    def get_window_type(self):
        return self.kind

    def get_workspace(self):
        return self.space

    def is_pinned(self):
        return self.pinned

    def is_minimized(self):
        return self.minimized

    def is_fullscreen(self):
        return self.fullscreen

    def is_maximized(self):
        return self.maximized

    def get_name(self):
        return "Window"

    def unminimize(self, timestamp):
        assert timestamp == 123
        if not self.ignore:
            self.minimized = False

    def activate(self, timestamp):
        assert timestamp == 123
        if not self.ignore:
            self.screen.active_window = self

    def move_to_workspace(self, space):
        if not self.ignore:
            self.space = space


class Screen:
    def __init__(self):
        self.spaces = [Space(self, i) for i in range(3)]
        self.active_space = self.spaces[0]
        self.windows = [NativeWindow(self, 1, self.spaces[0])]
        self.active_window = self.windows[0]
        self.handlers = {}

    def connect(self, signal, callback):
        self.handlers[len(self.handlers) + 1] = (signal, callback)
        return len(self.handlers)

    def disconnect(self, handler):
        del self.handlers[handler]

    def close_window(self, window):
        self.windows.remove(window)
        if self.active_window is window:
            self.active_window = None
        for signal, callback in self.handlers.values():
            if signal == "window-closed":
                callback(self, window)

    def force_update(self):
        pass

    def get_workspaces(self):
        return self.spaces

    def get_windows(self):
        return self.windows

    def get_active_workspace(self):
        return self.active_space

    def get_active_window(self):
        return self.active_window


@pytest.fixture
def adapter():
    screen = Screen()
    clock = [0.0]

    def sleep(seconds):
        clock[0] += seconds

    backend = X11Backend(
        screen,
        window_types={"NORMAL", "DIALOG"},
        pump=lambda: None,
        timestamp=lambda: 123,
        timeout=0.03,
        clock=lambda: clock[0],
        sleep=sleep,
    )
    return screen, backend


def test_discovery_keeps_hidden_windows_and_filters_panels_and_self(adapter):
    screen, backend = adapter
    screen.windows[0].minimized = True
    screen.windows += [
        NativeWindow(screen, 2, screen.spaces[0], kind="DOCK"),
        NativeWindow(screen, 3, screen.spaces[0]),
        NativeWindow(screen, 4, screen.spaces[1], kind="DIALOG"),
    ]
    screen.windows[-1].fullscreen = True
    backend.excluded_xids.add(3)
    snapshot = backend.snapshot()
    assert [w.id for w in snapshot.windows] == [1, 4]
    assert snapshot.window(1).minimized
    assert snapshot.window(4).fullscreen
    assert snapshot.active_window_id is None


def test_workspace_ids_survive_desktop_number_changes(adapter):
    screen, backend = adapter
    before = backend.snapshot()
    target = screen.spaces[2]
    screen.spaces.pop(1)
    target.number = 1
    after = backend.snapshot()
    assert after.workspaces[-1].id == before.workspaces[-1].id
    with pytest.raises(BackendError, match="destination"):
        backend.move_window(1, before.workspaces[1].id)


def test_move_does_not_request_desktop_activation(adapter):
    screen, backend = adapter
    target = backend.snapshot().workspaces[-1].id
    backend.move_window(1, target)
    assert screen.windows[0].space is screen.spaces[-1]
    assert screen.active_space is screen.spaces[0]


@pytest.mark.parametrize("key", ["KEY_Return", "KEY_KP_Enter"])
def test_enter_after_cancelled_move_waits_for_selection_without_hiding(adapter, key):
    screen, backend = adapter
    screen.windows.append(NativeWindow(screen, 2, screen.spaces[0]))
    native = Mock()
    native.Gtk.Application = SimpleNamespace
    native.Gtk.get_current_event_time.return_value = 123
    app = build_application(native)
    app.window = Mock()
    app._render = Mock()
    app.sampler = Mock()
    app.overview = Overview(backend, previews={})
    assert app.overview.open()
    assert app.overview.begin_move()
    assert app.overview.select_destination(1)
    screen.close_window(screen.windows[0])
    assert app._poll()
    event = SimpleNamespace(keyval=getattr(native.Gdk, key))
    assert app._key(app.window, event)
    app.window.hide.assert_not_called()
    assert screen.active_window is None
    assert screen.active_space is screen.spaces[0]

    assert app.overview.select_workspace(1)
    assert app._key(app.window, event)
    assert screen.active_space is screen.spaces[1]
    assert screen.active_window is None
    app.window.hide.assert_called_once_with()
    app.window.destroy.assert_called_once_with()
    app.window.show_all.assert_not_called()


@pytest.mark.parametrize("external_workspace", [1, 2])
def test_move_cancelled_when_source_changes_during_adapter_dispatch(
    adapter, monkeypatch, external_workspace
):
    screen, backend = adapter
    window = screen.windows[0]
    overview = Overview(backend, previews={})
    assert overview.open()
    assert overview.begin_move()
    assert overview.select_destination(overview.state.snapshot.workspaces[1].id)

    def external_move():
        window.space = screen.spaces[external_workspace]
        screen.active_window = None

    # confirm_move refreshes, then move_window dispatches pending X11 events.
    def during_confirmation_refresh():
        monkeypatch.setattr(backend, "_pump", external_move)

    monkeypatch.setattr(backend, "_pump", during_confirmation_refresh)
    monkeypatch.setattr(
        window, "move_to_workspace", lambda _: pytest.fail("stale move")
    )
    assert not overview.confirm_move()
    assert "moved externally" in overview.state.error
    assert overview.state.move is None
    assert window.space is screen.spaces[external_workspace]


def test_activation_waits_for_desktop_and_restores_minimized_window(adapter):
    screen, backend = adapter
    screen.windows[0].space = screen.spaces[2]
    screen.windows[0].minimized = True
    backend.activate_window(1)
    assert screen.active_space is screen.spaces[2]
    assert not screen.windows[0].minimized
    assert backend.snapshot().active_window_id == 1


@pytest.mark.parametrize("action", ["activate", "move"])
def test_refused_requests_time_out_instead_of_reporting_success(adapter, action):
    screen, backend = adapter
    target = backend.snapshot().workspaces[-1].id
    screen.windows[0].ignore = True
    screen.active_window = None
    with pytest.raises(BackendError, match="refused"):
        if action == "activate":
            backend.activate_window(1)
        else:
            backend.move_window(1, target)


def test_pinned_window_is_visible_but_is_not_silently_unpinned(adapter):
    screen, backend = adapter
    screen.windows[0].space = None
    screen.windows[0].pinned = True
    snapshot = backend.snapshot()
    assert snapshot.window(1).pinned
    assert snapshot.window(1).workspace_id == snapshot.active_workspace_id
    with pytest.raises(BackendError, match="Unpin"):
        backend.move_window(1, snapshot.workspaces[1].id)


def test_missing_timestamp_never_sends_activation(adapter):
    screen, backend = adapter
    backend._timestamp = lambda: 0
    screen.active_window = None
    with pytest.raises(BackendError, match="timestamp"):
        backend.activate_window(1)
    assert screen.active_window is None


def test_native_workspace_order_follows_desktop_numbers_not_enumeration(adapter):
    screen, backend = adapter
    screen.spaces.reverse()
    first = backend.snapshot()
    assert [w.name for w in first.workspaces] == ["Desktop 0", "Desktop 1", "Desktop 2"]
    screen.spaces.reverse()
    assert backend.snapshot().workspaces == first.workspaces


def test_preview_identity_uses_tokens_without_retaining_native_windows(adapter):
    import gc
    import weakref

    screen, backend = adapter
    old_window = weakref.ref(screen.windows[0])
    first = backend.preview_identity(1)
    assert backend.preview_identity(1) is first
    assert type(first) is object
    screen.close_window(screen.windows[0])
    gc.collect()
    assert old_window() is None
    with pytest.raises(BackendError):
        backend.preview_identity(1)
    screen.windows.append(NativeWindow(screen, 1, screen.spaces[0]))
    assert backend.preview_identity(1) is not first
    backend.close()
    assert not screen.handlers
    assert not backend._window_lifetimes


def test_preview_reconciliation_needs_only_the_snapshot(adapter, monkeypatch):
    screen, backend = adapter
    screen.windows.extend(
        NativeWindow(screen, i, screen.spaces[0]) for i in range(2, 101)
    )
    snapshot = backend.snapshot()
    monkeypatch.setattr(screen, "get_windows", lambda: pytest.fail("extra Wnck scan"))
    cache = RamPreviewCache()
    cache.put(1, snapshot.window(1).lifetime, Preview(1, 1, b"RGB"))
    sampler = PreviewSampler(cache, lambda: True, worker=None)
    assert sampler.reconcile(snapshot) == {w.id: w.lifetime for w in snapshot.windows}
    assert 1 in cache.images


@pytest.mark.parametrize("action", ["activate", "move"])
@pytest.mark.parametrize("reuse_on_pump", [1, 2])
def test_actions_recheck_lifetime_after_event_dispatch(adapter, action, reuse_on_pump):
    screen, backend = adapter
    original = screen.windows[0]
    original.space = screen.spaces[2]
    before = backend.snapshot()
    lifetime = before.window(1).lifetime
    replacement = NativeWindow(screen, 1, screen.spaces[0])
    calls = []
    replacement.activate = lambda timestamp: calls.append("activate")
    replacement.move_to_workspace = lambda workspace: calls.append("move")
    pumps = 0

    def pump():
        nonlocal pumps
        pumps += 1
        if pumps == reuse_on_pump:
            screen.close_window(original)
            screen.windows.append(replacement)

    backend._pump = pump
    with pytest.raises(BackendError, match="replaced"):
        if action == "activate":
            backend.activate_window(1, expected_lifetime=lifetime)
        else:
            backend.move_window(1, before.workspaces[1].id, expected_lifetime=lifetime)
    assert not calls
    assert replacement.space is screen.spaces[0]


@pytest.mark.parametrize("related", [True, False])
def test_adapter_accepts_focus_redirected_to_related_dialog(adapter, related):
    screen, backend = adapter
    parent = screen.windows[0]
    dialog = NativeWindow(screen, 2, screen.spaces[0], kind="DIALOG")
    dialog.transient = parent if related else None
    screen.windows.append(dialog)
    parent.activate = lambda timestamp: setattr(screen, "active_window", dialog)
    if related:
        backend.activate_window(1)
        snapshot = backend.snapshot()
        assert snapshot.active_window_id == 2
        assert snapshot.window(2).transient_for == 1
        assert snapshot.activation_matches(1, snapshot.window(1).lifetime)
    else:
        with pytest.raises(BackendError, match="refused"):
            backend.activate_window(1)


@pytest.mark.parametrize("ancestor", ["parent", "unrelated", "missing", "cycle"])
def test_modal_activation_through_filtered_utility_windows(adapter, ancestor):
    screen, backend = adapter
    parent = screen.windows[0]
    space = screen.spaces[0]
    unrelated = NativeWindow(screen, 2, space)
    utility = NativeWindow(screen, 3, space, kind="UTILITY")
    nested = NativeWindow(screen, 4, space, kind="UTILITY")
    dialog = NativeWindow(screen, 5, space, kind="DIALOG")
    dialog.transient = nested
    nested.transient = utility
    utility.transient = {
        "parent": parent,
        "unrelated": unrelated,
        "missing": None,
        "cycle": nested,
    }[ancestor]
    screen.windows.extend([unrelated, utility, nested, dialog])
    screen.active_window = unrelated
    parent.activate = lambda _: setattr(screen, "active_window", dialog)
    overview = Overview(backend, previews={})
    assert overview.open()
    assert [w.id for w in overview.state.snapshot.windows] == [1, 2, 5]
    assert overview.state.snapshot.active_window_id == unrelated.xid
    assert overview.select_window(parent.xid)
    assert overview.activate_selected() == (ancestor == "parent")
    assert overview.state.is_open == (ancestor != "parent")
    assert overview.state.snapshot.active_window_id == dialog.xid
