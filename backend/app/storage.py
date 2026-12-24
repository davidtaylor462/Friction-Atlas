"""Original uploads in a private Supabase Storage bucket, reached only from the server."""

import httpx

from app.core.config import settings

BUCKET = "sources"


class StorageError(Exception):
    pass


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{BUCKET}/{path}",
            headers={"apikey": settings.supabase_secret_key, **kwargs.pop("headers", {})},
            timeout=30,
            **kwargs,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise StorageError(str(exc)) from exc
    return response


def put(path: str, data: bytes) -> None:
    headers = {"Content-Type": "application/octet-stream", "x-upsert": "true"}
    _request("POST", path, content=data, headers=headers)


def get(path: str) -> bytes:
    return _request("GET", path).content
