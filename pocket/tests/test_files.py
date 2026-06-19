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
