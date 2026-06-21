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


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    yield store
    store._conn = None


# ---------- store-level ----------

def test_blank_query_returns_empty(db):
    assert db.search_messages("") == []
    assert db.search_messages("   ") == []
    assert db.search_messages("\t\n") == []


def test_search_finds_match_with_metadata(db):
    c1 = db.create_conversation("/tmp/proj-a", "First chat")
    c2 = db.create_conversation("/tmp/proj-b", "Second chat")
    db.add_message(c1, "user", "tell me about pelicans please")
    db.add_message(c2, "assistant", "nothing relevant here")

    res = db.search_messages("pelican")
    assert len(res) == 1
    r = res[0]
    assert r["conversation_id"] == c1
    assert r["title"] == "First chat"
    assert r["project_path"] == "/tmp/proj-a"
    assert r["role"] == "user"
    assert "pelican" in r["snippet"].lower()
    assert "created_at" in r and "message_id" in r


def test_search_is_case_insensitive(db):
    c1 = db.create_conversation("/tmp/p", "t")
    db.add_message(c1, "user", "hello world")
    res = db.search_messages("HELLO")
    assert len(res) == 1
    assert "hello" in res[0]["snippet"].lower()


def test_results_have_snippet_not_content(db):
    c1 = db.create_conversation("/tmp/p", "t")
    db.add_message(c1, "user", "the quick brown fox jumps")
    res = db.search_messages("fox")
    assert len(res) == 1
    assert "snippet" in res[0]
    assert "content" not in res[0]


def test_ordering_most_recent_first(db):
    c1 = db.create_conversation("/tmp/p", "t")
    older = db.add_message(c1, "user", "match number one")
    newer = db.add_message(c1, "assistant", "match number two")
    res = db.search_messages("match")
    assert len(res) == 2
    assert res[0]["message_id"] == newer
    assert res[1]["message_id"] == older


def test_snippet_truncates_long_content_around_match(db):
    pre = "a" * 400
    post = "b" * 400
    content = pre + "NEEDLE" + post
    snip = store._snippet(content, "needle")
    assert "NEEDLE" in snip
    assert len(snip) < len(content)
    assert "…" in snip


def test_snippet_short_content_returned_whole(db):
    snip = store._snippet("short needle text", "needle")
    assert snip == "short needle text"
    assert "…" not in snip


def test_like_wildcards_are_literal(db):
    c1 = db.create_conversation("/tmp/p", "t")
    db.add_message(c1, "user", "battery at 100% now")
    db.add_message(c1, "assistant", "unrelated text without the symbol")
    # '%' must match the literal percent sign, not act as a wildcard that
    # would otherwise match every message.
    res = db.search_messages("100%")
    assert len(res) == 1
    assert res[0]["conversation_id"] == c1
    # a lone '_' likewise matches literally (no rows contain it)
    assert db.search_messages("_") == []


# ---------- endpoint ----------

def test_search_endpoint_requires_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    store._conn = None
    store.init()
    c = TestClient(appmod.app)  # no cookie
    assert c.get("/api/search?q=anything").status_code == 401


def test_search_endpoint_returns_results(client):
    cid = store.create_conversation("/tmp/p", "Findable")
    store.add_message(cid, "user", "search for sphinx of black quartz")
    r = client.get("/api/search?q=sphinx")
    assert r.status_code == 200
    body = r.json()
    assert "results" in body
    assert len(body["results"]) == 1
    assert body["results"][0]["conversation_id"] == cid
    assert "sphinx" in body["results"][0]["snippet"].lower()
