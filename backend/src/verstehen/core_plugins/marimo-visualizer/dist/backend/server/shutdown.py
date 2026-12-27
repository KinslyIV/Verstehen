"""Stops the server when its owner says so, or disappears."""

import os
import sys
import threading
import time


def serve_owned(server, validators, control):
    """Only the plugin holds the write end of `control`; EOF after its crash stops too."""
    requested = threading.Event()

    def listen():
        if control.read(1) == b"Q":
            requested.set()
        server.should_exit = True

        # Bound waiting on open WebSockets so graceful shutdown completes cleanly.
        def force():
            time.sleep(1.5)
            server.force_exit = True

        threading.Thread(target=force, daemon=True).start()

    threading.Thread(target=listen, daemon=True).start()
    server.run()
    validators.shutdown()
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    if not requested.is_set():
        os._exit(1)
    # A dedicated status is the receipt of verified validator cleanup. Exit at once,
    # so marimo/AnyIO worker threads cannot stall past the shutdown window.
    os._exit(73)
