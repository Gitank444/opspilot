"""Rejects large request bodies before they are read into memory."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

MAX_BODY_BYTES = 16_384


class BodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            length = headers.get(b"content-length", b"0")
            # Without a declared length the size is unknown, so chunked bodies are refused too.
            chunked = b"transfer-encoding" in headers
            if chunked or not length.isdigit() or int(length) > MAX_BODY_BYTES:
                response = JSONResponse({"detail": "The request is too large."}, 413)
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)
