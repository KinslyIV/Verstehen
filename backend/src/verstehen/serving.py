"""The uvicorn server around the app, for the headless server and the desktop's server process."""

import json
import logging
import socket

import uvicorn

from verstehen.config import Settings
from verstehen.jobs.workers.headless import DemoRunner
from verstehen.listener import bind_listener
from verstehen.terminal.folder_picker import FilePicker, FolderPicker, NotePicker


class VerstehenServer(uvicorn.Server):
    """Close long-lived streams, demo link holds and terminals before uvicorn waits for connections.
    Once listening, it tells terminals and Antigravity the port their agents call back on.
    """

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        terminal_service = getattr(
            getattr(self.config.app, "state", None), "terminal_service", None
        )
        antigravity_service = getattr(
            getattr(self.config.app, "state", None), "antigravity_service", None
        )
        if self.started and sockets:
            port = sockets[0].getsockname()[1]
            if terminal_service is not None:
                terminal_service.set_api_port(port)
            if antigravity_service is not None:
                antigravity_service.set_api_port(port, self.config.host)

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        app = self.config.app
        state = getattr(app, "state", None)
        notifications = getattr(state, "notifications", None)
        if notifications is not None:
            notifications.close()
        code_demo_service = getattr(state, "code_demo_service", None)
        if code_demo_service is not None:
            await code_demo_service.close()
        terminal_service = getattr(state, "terminal_service", None)
        if terminal_service is not None:
            await terminal_service.close_all()
        await super().shutdown(sockets=sockets)


class SidecarServer(VerstehenServer):
    """An API server that announces its listening port on stdout."""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        """Start listening, then emit the one-line JSON port handshake."""
        await super().startup(sockets=sockets)
        if self.started and sockets:
            port = sockets[0].getsockname()[1]
            logging.getLogger(__name__).info(
                "Listening on %s:%s", self.config.host, port
            )
            print(json.dumps({"port": port}), flush=True)


GRACEFUL_SHUTDOWN_SECONDS = 5


def uvicorn_config(
    settings: Settings,
    demo_runner: DemoRunner | None = None,
    folder_picker: FolderPicker | None = None,
    file_picker: FilePicker | None = None,
    note_picker: NotePicker | None = None,
) -> uvicorn.Config:
    """Configure uvicorn for the application; the caller supplies the listening socket."""
    from verstehen.app import create_app

    return uvicorn.Config(
        create_app(settings, demo_runner, folder_picker, file_picker, note_picker),
        host=settings.host,
        port=settings.port,
        log_config=None,
        proxy_headers=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


async def serve(settings: Settings) -> None:
    """Run the API server until it is told to exit."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        bind_listener(listener, settings.host, settings.port)
        server = SidecarServer(uvicorn_config(settings))
        await server.serve(sockets=[listener])
        if not server.started:
            raise RuntimeError("The sidecar failed to start; see verstehen.log.")
