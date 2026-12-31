"""What the lesson server and the project server share: the loopback host, secrets and requests."""

import asyncio
import hashlib
import hmac
import json
import os
import re
from importlib.metadata import distributions

import marimo
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from .validation import MAX_SOURCE_BYTES

# A loopback address apart from the desktop's, whose cookie must not reach notebooks.
HOST = "127.0.0.2"
TOKEN = re.compile(r"[0-9a-f]{32,}")


def is_authorized(request, secret):
    sent = request.headers.get("x-lh-secret", "").encode()
    return hmac.compare_digest(sent, secret.encode())


def installed_packages():
    return sorted({name.lower() for d in distributions() if (name := d.name)})


def health_endpoint(secret, validators):
    """Tells who answered: the instance header proves the caller reached its own server."""
    packages = installed_packages()

    def health(request):
        nonlocal packages
        if request.query_params.get("refresh") == "1":
            packages = installed_packages()
        state = dict(
            ok=True,
            marimoVersion=marimo.__version__,
            packages=packages,
            pid=os.getpid(),
        )
        if is_authorized(request, secret):
            state.update(
                validatorCount=len(validators.active),
                standbyPid=validators.standby_pid(),
            )
        instance = hashlib.sha256(secret.encode()).hexdigest()
        return JSONResponse(state, headers={"X-LH-Instance": instance})

    return health


async def limited_json(request):
    limit = MAX_SOURCE_BYTES * 6 + 4096

    async def read():
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise HTTPException(413, "Validation body too large")
            body.extend(chunk)
        data = json.loads(body)
        code = data.get("code") if isinstance(data, dict) else None
        if not isinstance(code, str):
            raise ValueError("Expected notebook source")
        if len(code.encode()) > MAX_SOURCE_BYTES:
            raise HTTPException(413, "Notebook too large")
        return data

    try:
        return await asyncio.wait_for(read(), timeout=10)
    except asyncio.TimeoutError:
        raise HTTPException(408, "Validation body timed out")
