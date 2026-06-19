from pathlib import Path

import pytest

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


def test_read_file_text_is_editable(tmp_path):
    f = tmp_path / "hello.py"
    f.write_text("print('hi')\n")
    res = files.read_file(str(f))
    assert res["kind"] == "text"
    assert res["editable"] is True
    assert res["content"] == "print('hi')\n"
    assert res["reason"] is None
    assert res["size"] == f.stat().st_size


def test_read_file_too_large_is_read_only(tmp_path):
    f = tmp_path / "big.txt"
    f.write_bytes(b"a" * (files.MAX_EDIT_BYTES + 1))
    res = files.read_file(str(f))
    assert res["editable"] is False
    assert res["content"] is None
    assert res["reason"] == "too_large"


def test_read_file_binary_is_read_only(tmp_path):
    f = tmp_path / "blob.dat"
    f.write_bytes(b"\x00\x01\x02ELF")
    res = files.read_file(str(f))
    assert res["kind"] == "binary"
    assert res["editable"] is False
    assert res["reason"] == "binary"


def test_read_file_image_is_read_only(tmp_path):
    f = tmp_path / "pic.png"
    f.write_bytes(b"\x89PNG\r\n\x1a\n")
    res = files.read_file(str(f))
    assert res["kind"] == "image"
    assert res["editable"] is False
    assert res["reason"] == "image"


def test_read_file_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        files.read_file(str(tmp_path / "nope.txt"))
    with pytest.raises(FileNotFoundError):
        files.read_file(str(tmp_path))   # a directory is not a regular file


def test_raw_path_returns_existing_file(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"data")
    assert files.raw_path(str(f)) == f.resolve()
    with pytest.raises(FileNotFoundError):
        files.raw_path(str(tmp_path / "missing"))


def test_write_file_backs_up_then_overwrites(tmp_path):
    f = tmp_path / "conf.txt"
    f.write_text("old contents")
    res = files.write_file(str(f), "new contents")

    assert res["ok"] is True
    assert res["bytes"] == len(b"new contents")
    assert f.read_text() == "new contents"

    backup = Path(res["backup"])
    assert backup.exists()
    assert backup.parent == f.parent
    assert backup.name.startswith("conf.txt.") and backup.name.endswith(".bak")
    assert backup.read_text() == "old contents"   # backup holds the PRIOR contents


def test_write_file_missing_target_raises_no_create(tmp_path):
    with pytest.raises(FileNotFoundError):
        files.write_file(str(tmp_path / "new.txt"), "x")
    assert not (tmp_path / "new.txt").exists()      # nothing created


def test_write_file_backup_failure_aborts_overwrite(tmp_path, monkeypatch):
    f = tmp_path / "conf.txt"
    f.write_text("original")

    real_write_bytes = Path.write_bytes

    def selective(self, data):
        # Fail only the .bak write; let any real overwrite through, so that a
        # wrong (overwrite-first) ordering would visibly corrupt the file and
        # this test would catch it.
        if self.name.endswith(".bak"):
            raise OSError("read-only filesystem")
        return real_write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", selective)
    with pytest.raises(OSError):
        files.write_file(str(f), "should not land")
    assert f.read_text() == "original"   # backup-first ordering preserved the original
