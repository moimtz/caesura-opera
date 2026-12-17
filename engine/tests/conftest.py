import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test asks the network."""
    monkeypatch.setenv("CAESURA_OFFLINE", "1")
