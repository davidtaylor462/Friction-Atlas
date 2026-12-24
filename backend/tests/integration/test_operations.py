import redis


def test_responses_are_not_cached_or_sniffed(client):
    headers = client.get("/me").headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"


def test_readiness_reports_the_database_and_the_queue(client, monkeypatch):
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    r = client.get("/health/ready")
    assert (r.status_code, r.json()) == (200, {"database": "ok", "queue": "ok"})

    def down(self):
        raise redis.ConnectionError("refused")

    monkeypatch.setattr(redis.Redis, "ping", down)
    r = client.get("/health/ready")
    assert (r.status_code, r.json()) == (503, {"database": "ok", "queue": "unavailable"})
