from fastapi.testclient import TestClient

from codeatlas.api import app


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ready"}
