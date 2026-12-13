"""Contract implemented by in-memory and X11 adapters."""

from typing import Protocol

from workspace_overview.core.models import Preview, Snapshot


class BackendError(RuntimeError):
    """An expected adapter failure that the overview can present to the user."""


class Backend(Protocol):
    """Synchronous boundary; all operations are called on the owning thread.

    Mutating methods return once the adapter can provide a refreshed snapshot.
    The X11 adapter settles requests with a bounded timeout before returning.
    Expected failures raise BackendError; they never imply confirmed success.
    Pass the selected snapshot window's lifetime to mutating operations; adapters
    must revalidate it after processing events and before sending requests.
    """

    def snapshot(self) -> Snapshot: ...

    def activate_workspace(self, workspace_id: int) -> None:
        """Switch to a workspace, including an empty one."""
        ...

    def activate_window(
        self, window_id: int, *, expected_lifetime: object | None = None
    ) -> None:
        """Activate/unminimize a window, switching workspace if necessary."""
        ...

    def move_window(
        self,
        window_id: int,
        workspace_id: int,
        *,
        expected_lifetime: object | None = None,
        expected_source_workspace_id: int | None = None,
    ) -> None:
        """Move without switching the active workspace or activating a window.

        If supplied, check the source workspace after dispatching pending events.
        """
        ...

    def capture_preview(self, window_id: int) -> Preview | None:
        """Capture once; None or BackendError means use the icon/title fallback."""
        ...
