import json
import signal
import sys
import threading
from pathlib import Path

from verstehen.desktop.server import DesktopServer

done = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: done.set())
server = DesktopServer(done.set)
try:
    server.start()
    server.wait_until_healthy()
    Path(sys.argv[1]).write_text(
        json.dumps({"port": server.port, "token": server.token})
    )
    done.wait()
finally:
    server.stop()
