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


def delete(path: str) -> None:
    """A file that is already gone counts as deleted."""
    try:
        _request("DELETE", path)
    except StorageError as exc:
        if not _missing(exc.__cause__):
            raise


def _missing(error: BaseException | None) -> bool:
    """Only the service saying this object does not exist. A wrong key also gets "not found",
    for the bucket, and must not pass."""
    if not isinstance(error, httpx.HTTPStatusError):
        return False
    try:
        return error.response.json()["error"] == "not_found"
    except (ValueError, KeyError, TypeError):
        return False
