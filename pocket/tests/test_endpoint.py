import pytest
from pathlib import Path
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


def test_files_list_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)  # no cookie
    assert c.get("/api/files/list").status_code == 401


def test_files_read_and_save_roundtrip_with_audit(client, tmp_path):
    f = tmp_path / "hello.txt"
    f.write_text("before")

    r = client.get(f"/api/files/read?path={f}")
    assert r.status_code == 200
    assert r.json()["content"] == "before" and r.json()["editable"] is True

    r = client.post("/api/files/save", json={"path": str(f), "content": "after"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["bytes"] == len(b"after")
    assert f.read_text() == "after"
    assert Path(body["backup"]).read_text() == "before"

    audit = store.list_audit()
    assert any(a["tool_name"] == "pocket.file_save" for a in audit)


def test_files_read_missing_is_404(client, tmp_path):
    assert client.get(f"/api/files/read?path={tmp_path/'nope'}").status_code == 404


def test_files_save_missing_is_404_no_create(client, tmp_path):
    target = tmp_path / "new.txt"
    assert client.post("/api/files/save", json={"path": str(target), "content": "x"}).status_code == 404
    assert not target.exists()


def test_files_raw_serves_bytes(client, tmp_path):
    f = tmp_path / "pic.bin"
    f.write_bytes(b"\x00\x01rawbytes")
    r = client.get(f"/api/files/raw?path={f}")
    assert r.status_code == 200
    assert r.content == b"\x00\x01rawbytes"
