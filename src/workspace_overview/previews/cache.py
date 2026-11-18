"""Bounded RGB thumbnails in process memory; no files or window mutations."""

import time
from collections import OrderedDict
from dataclasses import dataclass
from types import MappingProxyType

from workspace_overview.core.models import Preview


class RamPreviewCache:
    def __init__(self, max_bytes: int = 16 * 1024 * 1024):
        if max_bytes < 1:
            raise ValueError("Cache size must be positive")
        self.max_bytes = max_bytes
        self.bytes_used = 0
        self.revision = 0
        self.epoch = 0
        self._images: OrderedDict[int, Preview] = OrderedDict()
        self._identities: dict[int, object] = {}
        self.images = MappingProxyType(self._images)

    def remove(self, window_id: int):
        image = self._images.pop(window_id, None)
        self._identities.pop(window_id, None)
        if image is not None:
            self.bytes_used -= len(image.pixels)
            self.revision += 1

    def reconcile(self, identities: dict[int, object]):
        for window_id, identity in tuple(self._identities.items()):
            if identities.get(window_id) is not identity:
                self.remove(window_id)

    def put(self, window_id: int, identity: object, image: Preview):
        size = len(image.pixels)
        if size > self.max_bytes:
            return
        if self._identities.get(window_id) is identity:
            if self._images.get(window_id) == image:
                self._images.move_to_end(window_id)
                return
        self.remove(window_id)
        while self.bytes_used + size > self.max_bytes:
            self.remove(next(iter(self._images)))
        self._images[window_id] = image
        self._identities[window_id] = identity
        self.bytes_used += size
        self.revision += 1

    def clear(self):
        self._images.clear()
        self._identities.clear()
        self.bytes_used = 0
        self.revision += 1
        self.epoch += 1  # Invalidate any capture interrupted by a clear/lock request.


@dataclass(frozen=True, slots=True)
class _CaptureSchedule:
    lifetime: object | None = None
    due: float = 0.0
    interval: float = 1.5
    # A missing thumbnail that would evict an image shown by the open overview.
    deferred_bytes: int = 0


_UNSEEN = _CaptureSchedule()


class PreviewSampler:
    """Schedule one capture in a separate process, with bounded per-window backoff."""

    def __init__(self, cache, permitted, *, worker, clock=time.monotonic):
        self.cache = cache
        self.permitted = permitted
        self.worker = worker
        self.clock = clock
        self._pending = None
        self._schedule = {}
        self.capture_ms = 0.0
        self.capture_max_ms = 0.0
        self.captures = 0

    def reconcile(self, snapshot):
        identities = {window.id: window.lifetime for window in snapshot.windows}
        self.cache.reconcile(identities)
        for window_id, schedule in tuple(self._schedule.items()):
            if identities.get(window_id) is not schedule.lifetime:
                del self._schedule[window_id]
        return identities

    def cancel(self):
        self.worker.cancel()
        self._pending = None
        self._schedule.clear()

    def close(self):
        self.cancel()
        self.worker.close()

    def _collect(self, identities, only_missing):
        if self._pending is None:
            return
        result = self.worker.poll()
        if result is None:
            return
        window_id, identity, epoch = self._pending
        self._pending = None
        image, duration = result
        self.capture_ms = duration
        self.capture_max_ms = max(self.capture_max_ms, duration)
        self.captures += 1
        if (
            not self.permitted()
            or self.cache.epoch != epoch
            or identities.get(window_id) is not identity
        ):
            return
        previous = self.cache.images.get(window_id)
        interval = self._schedule.get(window_id, _UNSEEN).interval
        if image is None or image == previous:
            interval = min(12.0, interval * 2)
        else:
            interval = 1.5
        deferred_bytes = 0
        if image is not None and (not only_missing or previous is None):
            size = len(image.pixels)
            if only_missing and size > self.cache.max_bytes - self.cache.bytes_used:
                deferred_bytes = size
            else:
                self.cache.put(window_id, identity, image)
        self._schedule[window_id] = _CaptureSchedule(
            identity, self.clock() + interval, interval, deferred_bytes
        )

    def sample(self, snapshot, *, only_missing=False):
        identities = self.reconcile(snapshot)
        if not self.permitted():
            self.cancel()
            return
        self._collect(identities, only_missing)
        if self._pending is not None:
            return
        now = self.clock()
        available_bytes = self.cache.max_bytes - self.cache.bytes_used
        if only_missing and available_bytes < 3:  # Even one RGB pixel cannot fit.
            return
        candidates = []
        for window in snapshot.windows_on(snapshot.active_workspace_id):
            schedule = self._schedule.get(window.id, _UNSEEN)
            if window.minimized or schedule.due > now:
                continue
            if only_missing and (
                window.id in self.cache.images
                or schedule.deferred_bytes > available_bytes
            ):
                continue
            candidates.append((schedule.due, window.id))
        if not candidates:
            return
        # Oldest due window first; unseen windows get a first image promptly.
        _, window_id = min(candidates, key=lambda candidate: candidate[0])
        if self.worker.submit(window_id):
            self._pending = (window_id, identities[window_id], self.cache.epoch)
