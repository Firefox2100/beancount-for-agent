"""Refuse an over-large request body before the framework spools it.

FastAPI parses an `UploadFile` before the route runs, and Starlette's multipart parser writes the parts to temporary
files as it reads, so a cap checked inside a handler is checked after the bytes have already landed on disk. A body
that declares more than the cap is refused here with `413`; a chunked body is refused as soon as the counter crosses
the line, which stops the read at the cap (FastAPI reports that read error as its own `400`, but no byte past the cap
is ever read).
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MULTIPART_OVERHEAD = 1_048_576  # room for the boundary lines and the form fields around the file


class _TooLarge(Exception):
    pass


def body_cap(import_bytes: int, receipt_bytes: int) -> int:
    """One cap for every request: the largest upload the service accepts, plus room for the form around it."""
    return max(import_bytes, receipt_bytes) + MULTIPART_OVERHEAD


class BodyLimitMiddleware:
    """An ASGI middleware: no request may carry more than `limit` bytes."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.limit:
            await self._refuse(send)
            return
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    raise _TooLarge
            return message

        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except _TooLarge:
            if started:  # the handler already answered; its response is what the client asked for
                raise
            await self._refuse(send)

    async def _refuse(self, send: Send) -> None:
        detail = f"the request is larger than {self.limit:,} bytes; send one file at a time"
        body = ('{"detail":"' + detail + '","code":"body_too_large"}').encode()
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                        (b"connection", b"close")],
        })
        await send({"type": "http.response.body", "body": body})
