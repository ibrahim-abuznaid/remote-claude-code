import sqlite3

import pytest
from starlette.testclient import TestClient

from server import app as appmod, auth, config, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)
    c.cookies.set(config.COOKIE_NAME, auth.issue_cookie())
    yield c
    store._conn = None


# ---------- schema / migration ----------

def test_fresh_init_has_model_column(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    cols = {r[1] for r in store._connect().execute(
        "PRAGMA table_info(conversations)").fetchall()}
    store._conn = None
    assert "model" in cols


def test_migration_adds_model_column_keeps_old_rows(tmp_path, monkeypatch):
    db = tmp_path / "legacy.db"
    # Build a LEGACY conversations table with NO model column + a row.
    raw = sqlite3.connect(db)
    raw.execute(
        """
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_path TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT 'New chat',
            claude_session_id TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    raw.execute(
        "INSERT INTO conversations(project_path,title,created_at,updated_at) VALUES(?,?,?,?)",
        ("/tmp/p", "old chat", 1.0, 1.0),
    )
    raw.commit()
    raw.close()

    monkeypatch.setattr(config, "DB_PATH", db)
    store._conn = None
    store.init()
    cols = {r[1] for r in store._connect().execute(
        "PRAGMA table_info(conversations)").fetchall()}
    assert "model" in cols
    row = store.get_conversation(1)
    store._conn = None
    assert row is not None
    assert row["title"] == "old chat"
    assert row["model"] is None


# ---------- store.set_model ----------

def test_set_model_persists_and_clears(client):
    cid = store.create_conversation("/tmp/p", "t")
    assert store.get_conversation(cid)["model"] is None
    store.set_model(cid, "opus")
    assert store.get_conversation(cid)["model"] == "opus"
    store.set_model(cid, None)
    assert store.get_conversation(cid)["model"] is None


# ---------- endpoint ----------

def test_model_endpoint_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    cid = store.create_conversation("/tmp/p", "t")
    c = TestClient(appmod.app)  # no cookie
    r = c.post(f"/api/conversations/{cid}/model", json={"model": "opus"})
    store._conn = None
    assert r.status_code == 401


def test_model_endpoint_sets_valid_model(client):
    cid = store.create_conversation("/tmp/p", "t")
    r = client.post(f"/api/conversations/{cid}/model", json={"model": "sonnet"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "model": "sonnet"}
    assert store.get_conversation(cid)["model"] == "sonnet"


def test_model_endpoint_rejects_invalid_model(client):
    cid = store.create_conversation("/tmp/p", "t")
    r = client.post(f"/api/conversations/{cid}/model", json={"model": "gpt-4"})
    assert r.status_code == 400
    assert store.get_conversation(cid)["model"] is None


def test_model_endpoint_clears_with_null(client):
    cid = store.create_conversation("/tmp/p", "t")
    store.set_model(cid, "haiku")
    r = client.post(f"/api/conversations/{cid}/model", json={"model": None})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "model": None}
    assert store.get_conversation(cid)["model"] is None


def test_model_endpoint_unknown_conv_is_404(client):
    r = client.post("/api/conversations/9999/model", json={"model": "opus"})
    assert r.status_code == 404
