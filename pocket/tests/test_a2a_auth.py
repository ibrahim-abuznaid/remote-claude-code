"""Unit tests for the A2A bearer-token module (load/generate/verify)."""
import importlib
import stat

import pytest

from server import a2a_auth, config


@pytest.fixture(autouse=True)
def _isolated_token(tmp_path, monkeypatch):
    """Point the token file at a temp path and reset the module cache so each
    test loads/generates independently."""
    monkeypatch.setattr(config, "A2A_TOKEN_FILE", tmp_path / ".a2a-token")
    monkeypatch.setattr(a2a_auth, "_token", None)
    yield


def test_autogenerates_token_when_absent(tmp_path):
    assert not config.A2A_TOKEN_FILE.exists()
    token = a2a_auth.load_token()
    # File created, non-empty, and at least 32 chars of secret material.
    assert config.A2A_TOKEN_FILE.exists()
    assert len(token) >= 32
    assert token == config.A2A_TOKEN_FILE.read_text().strip()


def test_generated_token_file_is_mode_600(tmp_path):
    a2a_auth.load_token()
    mode = stat.S_IMODE(config.A2A_TOKEN_FILE.stat().st_mode)
    assert mode == 0o600


def test_existing_token_is_reused_not_regenerated(tmp_path):
    config.A2A_TOKEN_FILE.write_text("a-preexisting-token-value-1234567890")
    token = a2a_auth.load_token()
    assert token == "a-preexisting-token-value-1234567890"


def test_token_is_cached_after_first_load(tmp_path, monkeypatch):
    first = a2a_auth.load_token()
    # Even if the file changes underneath us, the cached value is returned.
    config.A2A_TOKEN_FILE.write_text("something-completely-different-value")
    assert a2a_auth.load_token() == first


def test_verify_accepts_live_token():
    token = a2a_auth.load_token()
    assert a2a_auth.verify(token) is True


def test_verify_rejects_wrong_token():
    a2a_auth.load_token()
    assert a2a_auth.verify("not-the-real-token") is False


def test_verify_rejects_none_and_empty():
    a2a_auth.load_token()
    assert a2a_auth.verify(None) is False
    assert a2a_auth.verify("") is False
