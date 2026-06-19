from pathlib import Path

from server import files


def test_classify_name_by_extension():
    assert files.classify_name("photo.PNG") == "image"
    assert files.classify_name("archive.zip") == "binary"
    assert files.classify_name("notes.md") == "text"
    assert files.classify_name("Makefile") == "text"      # no extension → text
    assert files.classify_name(".env") == "text"          # dotfile, no ext → text


def test_looks_binary():
    assert files._looks_binary(b"hello world") is False
    assert files._looks_binary("héllo".encode("utf-8")) is False
    assert files._looks_binary(b"PK\x03\x04\x00\x00") is True       # NUL byte
    assert files._looks_binary(b"\xff\xfe\xfa\xfb") is True         # invalid UTF-8


def test_list_dir_orders_dirs_first_and_lists_files(tmp_path):
    (tmp_path / "zeta").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / "node_modules").mkdir()          # noise dir -> skipped
    (tmp_path / "readme.md").write_text("hi")
    (tmp_path / ".env").write_text("SECRET=1")   # dotfile -> listed
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / ".git").mkdir()

    res = files.list_dir(str(tmp_path))

    assert res["path"] == str(tmp_path.resolve())
    assert res["parent"] == str(tmp_path.resolve().parent)
    names = [e["name"] for e in res["entries"]]
    assert "node_modules" not in names
    # dirs first (alpha), then files (alpha)
    assert names == ["alpha", "repo", "zeta", ".env", "readme.md"]
    by_name = {e["name"]: e for e in res["entries"]}
    assert by_name["alpha"]["is_dir"] is True and by_name["alpha"]["kind"] == "dir"
    assert by_name["repo"]["is_git"] is True
    assert by_name["readme.md"]["is_dir"] is False
    assert by_name["readme.md"]["size"] == 2
    assert by_name["readme.md"]["kind"] == "text"


def test_list_dir_bad_path_falls_back_to_home(tmp_path):
    res = files.list_dir(str(tmp_path / "does-not-exist"))
    assert res["path"] == str(Path.home().resolve())
