"""Shared pytest fixtures."""

from __future__ import annotations

import socket
import pytest


@pytest.fixture
def free_tcp_port() -> int:
    """Return an available localhost TCP port for isolated broker integration tests."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
