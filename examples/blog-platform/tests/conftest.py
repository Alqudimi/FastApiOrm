"""Shared fixtures for the Blog Platform example tests."""
from __future__ import annotations

import asyncio
import sys

import pytest

# Make the example package importable when running tests from the repo root.
sys.path.insert(0, ".")

from fastapi.testclient import TestClient

from main import app  # noqa: E402
from models import db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _prepare_database() -> None:
    """Ensure the schema exists before any test client starts."""
    import os
    if os.path.exists("blog.db"):
        os.remove("blog.db")
    asyncio.run(db.create_tables())
    yield


@pytest.fixture()
def client() -> TestClient:
    """A fresh test client; the lifespan keeps the connection pool healthy."""
    return TestClient(app)


@pytest.fixture()
def authed_client(client: TestClient) -> tuple[TestClient, str]:
    """Register a user and return (client, token).

    Reuses the same credentials on every call: if the user already exists
    (a previous test registered them against the shared database), we log
    in instead of registering again.
    """
    payload = {"username": "pytestuser", "email": "pytest@example.com", "password": "verys3cret!"}
    response = client.post("/register", json=payload)
    if response.status_code == 409:
        response = client.post("/login", json=payload)
    assert response.status_code == 200, response.text
    return client, response.json()["access_token"]
