"""Keeps a replaced virtual file readable until the browser has fetched it."""

import sys
import threading
import time

# Reactive reruns can retire a virtual file before the browser finishes fetching it.
try:
    from marimo._runtime.virtual_file.storage import (
        InMemoryStorage as _LHVirtualStorage,
    )

    _orig_vf_store = _LHVirtualStorage.store
    _orig_vf_remove = _LHVirtualStorage.remove
    MAX_PENDING_MEDIA = 32
    MAX_PENDING_MEDIA_BYTES = 16 * 1024 * 1024
    _vf_media_extensions = (
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".svg",
        ".wav",
        ".mp3",
        ".ogg",
    )
    _vf_pending = {}
    _vf_media = {}
    _vf_changed = threading.Condition(threading.Lock())

    def _vf_queue(key):
        return _vf_media if key.endswith(_vf_media_extensions) else _vf_pending

    def _evict_oldest(queue):
        token = next(iter(queue))
        _, storage, buf = queue.pop(token)
        if storage._storage.get(token[1]) is buf:
            _orig_vf_remove(storage, token[1])
        return len(buf)

    def _evict_files():
        with _vf_changed:
            while True:
                if not _vf_pending and not _vf_media:
                    _vf_changed.wait()
                    continue
                # Each TTL has its own deadline-ordered queue; compare both heads.
                queue = min(
                    (q for q in (_vf_pending, _vf_media) if q),
                    key=lambda q: next(iter(q.values()))[0],
                )
                remaining = next(iter(queue.values()))[0] - time.monotonic()
                if remaining > 0:
                    _vf_changed.wait(remaining)
                else:
                    _evict_oldest(queue)

    def _lh_vf_store(self, key, buffer):
        with _vf_changed:
            _vf_queue(key).pop((id(self), key), None)
            return _orig_vf_store(self, key, buffer)

    def _lh_deferred_vf_remove(self, key):
        with _vf_changed:
            queue = _vf_queue(key)
            if key not in self._storage or (
                queue is _vf_pending and not key.endswith((".js", ".css"))
            ):
                return _orig_vf_remove(self, key)
            token = (id(self), key)
            queue.pop(token, None)
            ttl = 5 if queue is _vf_media else 15
            queue[token] = (time.monotonic() + ttl, self, self._storage[key])
            if queue is _vf_media:
                total = sum(len(entry[2]) for entry in queue.values())
                while len(queue) > MAX_PENDING_MEDIA or total > MAX_PENDING_MEDIA_BYTES:
                    total -= _evict_oldest(queue)
            if len(queue) == 1:
                _vf_changed.notify()

    def _lh_vf_shutdown(self, keys=None):
        with _vf_changed:
            for key in list(self._storage if keys is None else keys):
                _vf_queue(key).pop((id(self), key), None)
                _orig_vf_remove(self, key)
            _vf_changed.notify()

    threading.Thread(target=_evict_files, daemon=True).start()
    _LHVirtualStorage.store = _lh_vf_store
    _LHVirtualStorage.remove = _lh_deferred_vf_remove
    _LHVirtualStorage.shutdown = _lh_vf_shutdown
except Exception as _vf_err:
    sys.stderr.write(f"[lh-marimo] virtual-file grace patch skipped: {_vf_err}\n")
