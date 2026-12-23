"""API tests. Run with: python -m pytest tests"""
from datetime import datetime, timezone

import pytest

from backend.app import create_app

TODAY = datetime.now(timezone.utc).date().isoformat()


@pytest.fixture
def app(tmp_path):
    return create_app({"DATABASE_PATH": str(tmp_path / "test.db"), "TESTING": True, "LICHESS_TOKEN": ""})


@pytest.fixture
def client(app):
    return app.test_client()


def attempt(client, item, correct):
    return client.post("/api/attempts", json={"itemId": item, "correct": correct, "day": TODAY})


def progress(client):
    return client.get(f"/api/progress?today={TODAY}").get_json()


def test_catalog_and_lessons(client):
    catalog = client.get("/api/catalog").get_json()
    assert len(catalog["lessons"]) >= 30 and len(catalog["puzzles"]) >= 40
    for lesson in catalog["lessons"]:
        assert client.get(f"/api/lessons/{lesson['id']}").status_code == 200
    assert client.get("/api/lessons/nope").status_code == 404


def test_new_user_has_no_statistics(client):
    stats = progress(client)
    assert stats["attempts"] == 0 and stats["accuracy"] is None and stats["streak"] == 0


def test_attempts_update_statistics_and_complete_lessons(client):
    assert attempt(client, "back-rank:0", True).status_code == 204
    assert "back-rank" not in progress(client)["completed"]
    attempt(client, "back-rank:1", True)
    attempt(client, "forks:0", False)
    stats = progress(client)
    assert "back-rank" in stats["completed"]
    assert stats["accuracy"] == 67 and stats["streak"] == 1
    assert "forks:0" in stats["incorrect"] and "forks:0" in stats["due"] and "back-rank:0" not in stats["due"]


def test_input_validation(client):
    assert attempt(client, "bogus:9", True).status_code == 400
    assert client.post("/api/attempts", data="x").status_code == 400
    assert client.post("/api/time", json={"seconds": 99999, "day": TODAY}).status_code == 400
    assert client.post("/api/time", json={"seconds": 10, "day": "1999-01-01"}).status_code == 400
    assert client.put("/api/me", json={"level": "wizard"}).status_code == 400


def test_bookmarks_and_notes(client):
    client.put("/api/lessons/lucena/state", json={"bookmarked": True, "note": "'; DROP TABLE notes;--"})
    state = client.get("/api/lessons/lucena/state").get_json()
    assert state["bookmarked"] and state["note"].startswith("';")


def test_accounts_keep_guest_progress(app, client):
    attempt(client, "forks:0", True)
    credentials = {"username": "tester", "password": "correct horse"}
    assert client.post("/api/register", json=credentials).status_code == 201
    client.post("/api/logout", json={})
    assert progress(client)["attempts"] == 0
    other = app.test_client()
    assert other.post("/api/login", json=credentials | {"password": "wrong password"}).status_code == 401
    assert other.post("/api/login", json=credentials).status_code == 200
    assert progress(other)["attempts"] == 1


def test_explorer_without_token_and_bad_fen(client):
    assert client.get("/api/explorer?fen=junk").status_code == 400
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    response = client.get("/api/explorer", query_string={"fen": start})
    assert response.status_code == 503 and "LICHESS_TOKEN" in response.get_json()["error"]


def test_static_files(client):
    assert client.get("/").status_code == 200
    assert client.get("/js/app.js").mimetype == "text/javascript"
    assert client.get("/vendor/stockfish/stockfish-19-lite-single.wasm").mimetype == "application/wasm"
    assert client.get("/../backend/config.py").status_code == 404
    assert client.get("/%2e%2e/backend/config.py").status_code == 404
