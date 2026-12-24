"""Refuse oversized requests before they are buffered, with or without a login."""

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from app.ingestion import MAX_FILE_BYTES

MAX_BODY_BYTES = MAX_FILE_BYTES + 256 * 1024  # room for the multipart envelope


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > MAX_BODY_BYTES:
            refusal = JSONResponse({"detail": "file_too_large"}, status_code=413)
            return await refusal(scope, receive, send)
        seen = 0

        async def limited():  # a chunked request declares no length
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > MAX_BODY_BYTES:
                raise HTTPException(413, "file_too_large")
            return message

        await self.app(scope, limited, send)
