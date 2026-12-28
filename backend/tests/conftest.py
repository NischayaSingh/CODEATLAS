"""What holds for every test."""

import pytest


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    """No test asks a real language model, though a key for one may be in .env."""
    monkeypatch.delenv("CODEATLAS_MODEL", raising=False)
    monkeypatch.delenv("CODEATLAS_API_BASE", raising=False)
