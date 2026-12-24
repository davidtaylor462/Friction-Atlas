import httpx
import pytest

from app import storage


def answers(monkeypatch, status, body):
    def request(method, url, **kwargs):
        return httpx.Response(status, json=body, request=httpx.Request(method, url))

    monkeypatch.setattr(storage.httpx, "request", request)


def test_a_file_that_is_already_gone_counts_as_deleted(monkeypatch):
    answers(monkeypatch, 400, {"statusCode": "404", "error": "not_found"})
    storage.delete("a/b/c.csv")


@pytest.mark.parametrize(
    "status, body",
    [
        (400, {"statusCode": "404", "error": "Bucket not found"}),  # what a wrong key gets
        (503, {"message": "unavailable"}),
    ],
)
def test_a_failed_delete_is_never_taken_for_a_missing_file(monkeypatch, status, body):
    answers(monkeypatch, status, body)
    with pytest.raises(storage.StorageError):
        storage.delete("a/b/11400111.csv")  # the address itself contains 400
