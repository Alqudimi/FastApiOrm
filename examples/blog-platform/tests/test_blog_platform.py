"""Tests for the Blog Platform example application.

These tests drive the FastAPI app through starlette's TestClient and
cover authentication, CRUD, search, pagination, soft delete / restore
and authorisation checks.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


def test_register_and_login(authed_client):
    client, token = authed_client
    assert token
    # Duplicate username is rejected
    dup = client.post(
        "/register",
        json={"username": "pytestuser", "email": "other@example.com", "password": "verys3cret!"},
    )
    assert dup.status_code == 409
    # Login with the same credentials succeeds
    login = client.post("/login", json={"username": "pytestuser", "password": "verys3cret!"})
    assert login.status_code == 200
    assert "access_token" in login.json()
    # Wrong password is rejected
    bad = client.post("/login", json={"username": "pytestuser", "password": "wrong"})
    assert bad.status_code == 401


def test_unauthenticated_access_is_rejected(client: TestClient):
    res = client.post("/posts", json={"title": "x", "content": "y"})
    assert res.status_code == 401


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------


def test_create_tag(authed_client):
    client, token = authed_client
    res = client.post("/tags", json={"name": "testing"}, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 201
    assert res.json()["id"]

    # Listing tags works for everyone
    res = client.get("/tags")
    assert res.status_code == 200
    assert any(item["name"] == "testing" for item in res.json())


# ---------------------------------------------------------------------------
# Posts — CRUD
# ---------------------------------------------------------------------------


_POST_COUNTER = 0


def _create_post(client: TestClient, token: str, **extra) -> dict:
    """Create a post with a globally unique title/slug so tests never collide
    on the UNIQUE slug constraint (tests share one database file)."""
    global _POST_COUNTER
    _POST_COUNTER += 1
    payload = {
        "title": f"A Post About Tests {_POST_COUNTER:04d}",
        "content": "The body of the post",
        "published": True,
    }
    payload.update(extra)
    res = client.post("/posts", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 201, res.text
    return res.json()


def test_create_and_get_post(authed_client):
    client, token = authed_client
    created = _create_post(client, token)

    res = client.get(f"/posts/{created['id']}")
    assert res.status_code == 200
    assert "post about tests" in res.json()["title"].lower()


def test_unpublished_post_is_hidden(authed_client):
    client, token = authed_client
    post_id = _create_post(client, token, published=False)["id"]

    # Unpublished posts stay invisible to the public endpoint
    assert client.get(f"/posts/{post_id}").status_code == 404
    # But the owner can still update them (authorisation uses the full set)
    res = client.patch(
        f"/posts/{post_id}",
        json={"published": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200, res.text
    assert client.get(f"/posts/{post_id}").status_code == 200


def test_update_post(authed_client):
    client, token = authed_client
    _create_post(client, token, title="Original Title")

    res = client.patch(
        "/posts/3",
        json={"title": "New Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    assert res.json()["slug"] == "new-title"
    assert res.json()["title"] == "New Title"


def test_other_users_cannot_modify_posts(authed_client):
    client, token = authed_client
    _create_post(client, token)

    # A second user registers
    second = client.post(
        "/register",
        json={"username": "bob", "email": "bob@example.com", "password": "verys3cret!"},
    )
    assert second.status_code == 200
    second_token = second.json()["access_token"]
    headers = {"Authorization": f"Bearer {second_token}"}

    post_id = _create_post(client, token)["id"]
    assert client.patch(f"/posts/{post_id}", json={"title": "hacked"}, headers=headers).status_code == 404
    assert client.delete(f"/posts/{post_id}", headers=headers).status_code == 404


# ---------------------------------------------------------------------------
# Search and listing
# ---------------------------------------------------------------------------


def test_search_posts(authed_client):
    client, token = authed_client
    _create_post(client, token, title="FastAPI Is Great")
    _create_post(client, token, title="SQLAlchemy Deep Dive")

    res = client.get("/posts", params={"search": "fastapi"})
    assert res.status_code == 200
    titles = [item["title"] for item in res.json()]
    assert "FastAPI Is Great" in titles
    assert "SQLAlchemy Deep Dive" not in titles


def test_list_posts_excludes_unpublished(authed_client):
    client, token = authed_client
    _create_post(client, token, title="Public Post")
    _create_post(client, token, title="Draft Post", published=False)

    res = client.get("/posts")
    titles = [item["title"] for item in res.json()]
    assert "Public Post" in titles
    assert "Draft Post" not in titles


# ---------------------------------------------------------------------------
# Soft delete and restore
# ---------------------------------------------------------------------------


def test_soft_delete_and_restore(authed_client):
    client, token = authed_client
    post_id = _create_post(client, token)["id"]

    headers = {"Authorization": f"Bearer {token}"}
    assert client.delete(f"/posts/{post_id}", headers=headers).status_code == 204
    # The post disappears from public reads
    assert client.get(f"/posts/{post_id}").status_code == 404
    # And it can be restored by its owner
    res = client.post(f"/posts/{post_id}/restore", headers=headers)
    assert res.status_code == 200
    assert client.get(f"/posts/{post_id}").status_code == 200


def test_double_delete_is_rejected(authed_client):
    client, token = authed_client
    post_id = _create_post(client, token)["id"]

    headers = {"Authorization": f"Bearer {token}"}
    assert client.delete(f"/posts/{post_id}", headers=headers).status_code == 204
    assert client.delete(f"/posts/{post_id}", headers=headers).status_code == 404


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------


def test_create_and_list_comments(authed_client):
    client, token = authed_client
    post_id = _create_post(client, token)["id"]

    res = client.post(
        f"/posts/{post_id}/comments",
        json={"body": "Very helpful, thanks!"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 201
    comment_id = res.json()["id"]

    res = client.get(f"/posts/{post_id}/comments")
    assert res.status_code == 200
    assert any(item["body"] == "Very helpful, thanks!" for item in res.json())

    # Soft-deleting a comment removes it from the list
    assert client.delete(f"/comments/{comment_id}", headers={"Authorization": f"Bearer {token}"}).status_code == 204
    assert client.get(f"/posts/{post_id}/comments").json() == []
