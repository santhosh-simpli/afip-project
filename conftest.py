"""Offline guard (NFR-003): any test that tries to open a network socket fails."""
import socket

import pytest


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise RuntimeError("network access is not allowed in offline tests")

    monkeypatch.setattr(socket.socket, "connect", blocked, raising=True)
    monkeypatch.setattr(socket, "create_connection", blocked, raising=True)
