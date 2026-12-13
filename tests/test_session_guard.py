"""Screen saver ownership changes without a live D-Bus session."""

from unittest.mock import MagicMock, Mock

import pytest

from workspace_overview.previews.session import SessionGuard


def boolean_reply(active):
    value = Mock()
    value.get_type_string.return_value = "(b)"
    value.unpack.return_value = (active,)
    return value


def reply(proxy, active):
    finished = proxy.call.call_args.args[-1]
    finished(proxy, boolean_reply(active))


@pytest.mark.parametrize("locked", [True, False])
def test_missing_service_blocks_capture_despite_another_inactive_service(locked):
    native = MagicMock()
    first, second, absent = Mock(), Mock(), Mock()
    for proxy, owner in ((first, ":1.1"), (second, ":1.2"), (absent, None)):
        proxy.get_name_owner.return_value = owner
        proxy.call_finish.side_effect = lambda value: value
    native.Gio.DBusProxy.new_for_bus_sync.side_effect = [first, second, absent]
    changes = []
    guard = SessionGuard(native, changes.append)
    try:
        reply(second, False)
        assert guard.state == "unknown"
        reply(first, locked)
        assert guard.state == ("locked" if locked else "unlocked")
        absent.call.assert_not_called()

        first.get_name_owner.return_value = None
        guard._owner_changed(first)
        assert changes[-1] == "unknown"
        guard._signal(second, ":1.2", "ActiveChanged", boolean_reply(False))
        assert guard.state == "unknown"

        first.get_name_owner.return_value = ":1.3"
        guard._owner_changed(first)
        guard._signal(first, ":1.1", "ActiveChanged", boolean_reply(False))
        assert guard.state == "unknown"
        guard._signal(first, ":1.3", "ActiveChanged", boolean_reply(True))
        reply(first, False)  # GetActive predates the lock signal.
        assert guard.state == "locked"
        guard._signal(first, ":1.3", "ActiveChanged", boolean_reply(False))
        assert guard.state == "unlocked"
    finally:
        guard.close()
