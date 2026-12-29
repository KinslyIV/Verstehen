"""A measurement-only route that keeps the server's interpreter busy for about one second."""

import time

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

BURN_SECONDS = 1.0


def python_loop() -> None:
    """Pure Python: the interpreter offers the GIL to other threads every 5 ms."""
    end = time.monotonic() + BURN_SECONDS
    total = 0
    while time.monotonic() < end:
        total += 1


def one_c_call() -> None:
    """One builtin call that holds the GIL throughout, as some native libraries do."""
    start = time.monotonic()
    sum(range(5_000_000))
    elapsed = time.monotonic() - start
    sum(range(int(5_000_000 * BURN_SECONDS / elapsed)))


BURNS = {"loop": python_loop, "c-call": one_c_call, "idle": None}


async def burn(request: Request) -> JSONResponse:
    start = time.monotonic()
    work = BURNS[request.path_params["kind"]]
    if work is None:
        return JSONResponse({"start": start, "end": start + BURN_SECONDS})
    work()
    return JSONResponse({"start": start, "end": time.monotonic()})


def with_burn_route(uvicorn_config):
    """Wrap `uvicorn_config` so the app it builds also serves the burn route."""

    def configure(*arguments):
        config = uvicorn_config(*arguments)
        route = Route("/api/probe/burn/{kind}", burn, methods=["POST"])
        config.app.router.routes.insert(0, route)
        return config

    return configure
