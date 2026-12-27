"""Origin checks and security headers around every HTTP and WebSocket request."""

import sys

from starlette.responses import Response


class LocalPerimeter:
    """Trusted local Python: this limits who can call the server, not what code does."""

    def __init__(self, app, origin):
        self.app, self.origin = app, origin.encode()
        ws = origin.replace("http://", "ws://", 1)
        self.headers = [
            (b"referrer-policy", b"no-referrer"),
            (b"x-dns-prefetch-control", b"off"),
            (
                b"content-security-policy",
                (
                    "default-src 'none'; base-uri 'self'; form-action 'none'; "
                    "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob: data:; "
                    "style-src 'self' 'unsafe-inline' blob: data:; "
                    "font-src 'self' data:; img-src 'self' data: blob:; "
                    "media-src 'self' data: blob:; "
                    "frame-src 'self' blob: data:; worker-src 'self' blob:; "
                    f"manifest-src 'self'; connect-src 'self' {ws} data: blob:"
                ).encode(),
            ),
        ]

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        # Decide against the original path, before a mounted app can rewrite its scope.
        asset = scope.get("path", "").startswith("/lh-assets/")

        async def safe_send(msg):
            if msg.get("type") == "http.response.start":
                headers = [
                    h
                    for h in msg.get("headers", ())
                    if h[0].lower()
                    not in (b"referrer-policy", b"x-dns-prefetch-control")
                ]
                if not (
                    asset
                    and msg["status"] in (200, 206, 304)
                    and any(
                        {b"public", b"immutable"}
                        <= {part.strip() for part in value.lower().split(b",")}
                        for key, value in headers
                        if key.lower() == b"cache-control"
                    )
                ):
                    headers = [h for h in headers if h[0].lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store"))
                msg = dict(msg, headers=headers + self.headers)
            await send(msg)

        origins = [v for k, v in scope["headers"] if k == b"origin"]
        if (origins and origins != [self.origin]) or (
            kind == "websocket" and not origins
        ):
            # Never echo request-controlled bytes (including path, query or Origin).
            origin = (
                "missing"
                if not origins
                else "same-origin"
                if origins == [self.origin]
                else "mismatched"
            )
            route = "/r/<cap>" if scope.get("path", "").startswith("/r/") else "<other>"
            status = 1008 if kind == "websocket" else 403
            try:
                sys.stderr.write(
                    f"[lh-marimo] denied {kind} {status} route={route} "
                    f"origin={origin}\n"
                )
            except (OSError, ValueError):
                pass
            if kind == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await Response(status_code=403)(scope, receive, safe_send)
        return await self.app(scope, receive, safe_send)
