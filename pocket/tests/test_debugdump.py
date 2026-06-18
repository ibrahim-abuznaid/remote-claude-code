import json

import pytest

from server import config, debugdump, store


def test_scrub_journal_redacts_secret_lines():
    raw = "starting up\nAUTHORIZATION: Bearer abc123\nready on 7682\napi_key=zzz"
    out = debugdump._scrub_journal(raw)
    assert "abc123" not in out
    assert "zzz" not in out
    assert "starting up" in out
    assert "ready on 7682" in out
    assert out.count("«scrubbed»") == 2


def test_standalone_html_inlines_css_and_locks_viewport():
    dom = "<main id='chat'><div class='msg'>hi</div></main>"
    html = debugdump._standalone_html(dom, {"viewportW": 390, "viewportH": 844}, {"commit": "deadbeef"})
    assert "id='chat'" in html
    assert "width:390px" in html          # viewport-locked frame
    assert "@font-face" in html           # styles.css was inlined
    assert 'url("file://' in html         # font URLs rewritten to file://
    assert "/fonts/inter-400.woff2" in html


def test_standalone_html_degrades_without_css(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "WEB_DIR", tmp_path / "noweb")  # no styles.css here
    html = debugdump._standalone_html("<div>x</div>", {}, {"error": "no git"})
    assert "styles.css unavailable" in html
    assert "<div>x</div>" in html


@pytest.fixture
def temp_env(tmp_path, monkeypatch):
    """Point store + dumps at a temp dir and reset the cached connection."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "DEBUG_DUMP_DIR", tmp_path / "dumps")
    (tmp_path / "dumps").mkdir()
    store._conn = None
    store.init()
    yield tmp_path
    store._conn = None


def _seed():
    cid = store.create_conversation("/tmp/proj", "Broken render")
    store.add_message(cid, "user", "do a thing")
    store.add_message(cid, "assistant", "ok", meta={
        "events": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]
    })
    store.add_audit(cid, "Bash", {"command": "ls"}, "allow", "")
    return cid


def test_build_snapshot_writes_full_bundle(temp_env):
    cid = _seed()
    client = {
        "dom": "<main id='chat'><div class='msg'>hi</div></main>",
        "log": [{"t": 1, "level": "error", "kind": "ws", "msg": "closed 1006"}],
        "env": {"viewportW": 390, "viewportH": 844, "devicePixelRatio": 3, "userAgent": "iPhone"},
        "state": {"convId": cid, "running": False},
        "note": "tool card looks wrong", "auto": False,
    }
    res = debugdump.build_snapshot(cid, client)

    folder = config.DEBUG_DUMP_DIR / res["folder"]
    assert folder.is_dir()
    assert set(res["files"]) == {"snapshot.json", "snapshot.html"}
    assert res["bytes"] > 0

    data = json.loads((folder / "snapshot.json").read_text())
    assert data["client"]["note"] == "tool card looks wrong"
    assert len(data["server"]["messages"]) == 2
    assert data["server"]["audit"][0]["tool_name"] == "Bash"
    assert data["server"]["conversation"]["title"] == "Broken render"
    assert data["server"]["run_active"] is False

    html = (folder / "snapshot.html").read_text()
    assert "id='chat'" in html
    assert "width:390px" in html


def test_build_snapshot_degrades_on_subprocess_and_css_failure(temp_env, tmp_path, monkeypatch):
    cid = _seed()

    def boom(*a, **k):
        raise FileNotFoundError("journalctl: not found")

    monkeypatch.setattr(debugdump.subprocess, "run", boom)
    monkeypatch.setattr(config, "WEB_DIR", tmp_path / "noweb")  # styles.css unreadable

    res = debugdump.build_snapshot(cid, {"dom": "<div>x</div>", "env": {}})
    folder = config.DEBUG_DUMP_DIR / res["folder"]
    assert folder.is_dir()  # bundle still written

    data = json.loads((folder / "snapshot.json").read_text())
    assert "error" in data["server"]["journal"]
    assert "error" in data["server"]["git"]
    assert "styles.css unavailable" in (folder / "snapshot.html").read_text()


def test_build_snapshot_handles_missing_conversation(temp_env):
    res = debugdump.build_snapshot(999999, {"dom": "<div></div>", "env": {}})
    data = json.loads((config.DEBUG_DUMP_DIR / res["folder"] / "snapshot.json").read_text())
    assert data["server"]["conversation"] is None
    assert data["server"]["messages"] == []
    assert data["server"]["audit"] == []


def test_build_snapshot_store_error_still_writes_bundle(temp_env, monkeypatch):
    """FIX 1: if a store read raises mid-capture the bundle is still written."""
    _seed()  # seed so get_conversation would succeed first
    cid = store.create_conversation("/tmp/proj2", "Another conv")

    def boom(*a, **k):
        raise RuntimeError("simulated corrupt meta")

    monkeypatch.setattr(debugdump.store, "get_messages", boom)
    res = debugdump.build_snapshot(cid, {"dom": "<div>x</div>", "env": {}})

    folder = config.DEBUG_DUMP_DIR / res["folder"]
    assert folder.is_dir()  # bundle always written
    data = json.loads((folder / "snapshot.json").read_text())
    assert "store_error" in data["server"]
    assert "RuntimeError" in data["server"]["store_error"]
