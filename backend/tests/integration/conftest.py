import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    # One per run: the connection pool cannot be reopened once the app shuts it down.
    with TestClient(app) as c:
        yield c
