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
