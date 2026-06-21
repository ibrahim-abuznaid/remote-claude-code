import pytest
from starlette.testclient import TestClient

from server import app as appmod, auth, config, export, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)
    c.cookies.set(config.COOKIE_NAME, auth.issue_cookie())
    yield c
    store._conn = None


@pytest.fixture
def db(tmp_path, monkeypatch):
    """A bare initialized DB (no HTTP client) for renderer/store-level tests."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    yield store
    store._conn = None


def _seed_conv():
    cid = store.create_conversation("/home/ibrahim/projects/demo", "Hello World Chat")
    store.add_message(cid, "user", "please list files and fix the bug")
    store.add_message(
        cid, "assistant", "Done — I listed the files and patched it.",
        meta={"events": [
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls -la"}},
            {"type": "tool_use", "id": "t2", "name": "Edit", "input": {"file_path": "/x/y.py"}},
            {"type": "tool_result", "tool_use_id": "t1", "content": "SECRET RAW OUTPUT BODY", "is_error": False},
            {"type": "compact"},
        ]},
    )
    return cid


# ---------- _slug ----------

def test_slug_safe():
    s = export._slug("Hello, World! 2026")
    assert s == "hello-world-2026"
    assert " " not in s and "," not in s and "!" not in s


def test_slug_collapses_and_strips():
    assert export._slug("  a   b  ") == "a-b"
    assert export._slug("foo///bar") == "foo-bar"


def test_slug_fallback_for_empty_or_garbage():
    assert export._slug("") == "chat"
    assert export._slug("   ") == "chat"
    assert export._slug("@#$%^&*") == "chat"
    assert export._slug(None) == "chat"  # type: ignore[arg-type]


def test_slug_caps_length():
    s = export._slug("x" * 200)
    assert len(s) <= 40


# ---------- _tool_line ----------

def test_tool_line_bash_and_edit():
    assert export._tool_line({"type": "tool_use", "name": "Bash", "input": {"command": "ls -la"}}) \
        == "- **Bash** `ls -la`"
    assert export._tool_line({"type": "tool_use", "name": "Edit", "input": {"file_path": "/x/y.py"}}) \
        == "- **Edit** `/x/y.py`"


def test_tool_line_single_line_and_truncated():
    line = export._tool_line({"type": "tool_use", "name": "Bash",
                              "input": {"command": "a\nb\nc " + "z" * 500}})
    assert "\n" not in line
    assert len(line) < 260  # ~200 char summary cap + markdown wrapper


# ---------- conversation_markdown ----------

def test_conversation_markdown_renders_turns(db):
    cid = _seed_conv()
    res = export.conversation_markdown(cid)
    assert res is not None
    filename, text = res

    assert filename.endswith(f"-{cid}.md")
    assert filename == f"hello-world-chat-{cid}.md"

    assert "# Hello World Chat" in text
    assert "/home/ibrahim/projects/demo" in text
    assert "🧑 You" in text
    assert "🤖 Claude" in text
    assert "please list files and fix the bug" in text
    assert "Done — I listed the files and patched it." in text

    # tool summaries surface, raw tool_result body does NOT
    assert "ls -la" in text
    assert "/x/y.py" in text
    assert "SECRET RAW OUTPUT BODY" not in text

    # compact event renders a note
    assert "compact" in text.lower()


def test_conversation_markdown_user_images(db):
    cid = store.create_conversation("/p", "imgs")
    store.add_message(cid, "user", "look", meta={"images": ["/a.png", "/b.png"]})
    _, text = export.conversation_markdown(cid)
    assert "2 image" in text


def test_conversation_markdown_missing_returns_none(db):
    assert export.conversation_markdown(99999) is None


def test_conversation_markdown_skips_empty_content(db):
    cid = store.create_conversation("/p", "empty bits")
    store.add_message(cid, "user", "")
    store.add_message(cid, "assistant", "real reply")
    _, text = export.conversation_markdown(cid)
    assert "real reply" in text  # no crash on empty user content


# ---------- endpoint ----------

def test_export_endpoint_ok(client):
    cid = _seed_conv()
    r = client.get(f"/api/conversations/{cid}/export")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    cd = r.headers["content-disposition"]
    assert "attachment" in cd
    assert f"hello-world-chat-{cid}.md" in cd
    assert "# Hello World Chat" in r.text


def test_export_endpoint_missing_is_404(client):
    assert client.get("/api/conversations/99999/export").status_code == 404


def test_export_endpoint_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    cid = store.create_conversation("/p", "t")
    c = TestClient(appmod.app)  # no cookie
    assert c.get(f"/api/conversations/{cid}/export").status_code == 401
    store._conn = None
