import json

import pytest
from starlette.testclient import TestClient

from server import app as appmod, auth, config, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DEBUG_DUMP_DIR", tmp_path / "dumps")
    (tmp_path / "dumps").mkdir()
    store._conn = None
    store.init()
    c = TestClient(appmod.app)
    c.cookies.set(config.COOKIE_NAME, auth.issue_cookie())
    yield c
    store._conn = None


def test_snapshot_endpoint_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)  # no cookie
    r = c.post("/api/debug/snapshot", json={"conv_id": 1, "client": {}})
    assert r.status_code == 401


def test_snapshot_endpoint_creates_bundle(client):
    cid = store.create_conversation("/tmp/p", "t")
    r = client.post("/api/debug/snapshot",
                    json={"conv_id": cid, "client": {"dom": "<div>x</div>", "env": {}}})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    folder = config.DEBUG_DUMP_DIR / body["folder"]
    assert folder.is_dir()
    assert (folder / "snapshot.json").exists()


def test_snapshot_endpoint_rejects_missing_conv_id(client):
    r = client.post("/api/debug/snapshot", json={"client": {}})
    assert r.status_code == 400
