"""The split backend with one extra route: a demo check that never finishes."""

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from verstehen.desktop.split import backend

NEVER_ENDS = "new Promise(() => {})"
original_config = backend.uvicorn_config


def with_a_hanging_demo_check(settings, demo_runner, *pickers):
    config = original_config(settings, demo_runner, *pickers)

    async def check(_request: Request) -> JSONResponse:
        result = await demo_runner("<p>wait</p>", NEVER_ENDS)
        return JSONResponse(result.model_dump())

    route = Route("/api/probe/demo", check, methods=["POST"])
    assert isinstance(config.app, Starlette)
    config.app.router.routes.insert(0, route)
    return config


setattr(backend, "uvicorn_config", with_a_hanging_demo_check)
raise SystemExit(backend.main())
