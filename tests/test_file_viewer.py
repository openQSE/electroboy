from http import HTTPStatus

import pytest

from electroboy.modules.document_service import (
    _artifact_edit_payload, document_target_html, save_artifact_edit,
)
from electroboy.modules.file_viewer import TEXT_LIMIT, read_text_file
from electroboy.service.file_browser import browse_files
from electroboy.state_store import StateError


def test_all_files_reachable_after_directories(tmp_path):
    for n in range(310):
        (tmp_path / str(n)).mkdir()
    for name in ("A", "a", "b", ".hidden"):
        (tmp_path / name).touch()
    first = browse_files(tmp_path)
    second = browse_files(tmp_path, offset=first["next_offset"])
    entries = first["entries"] + second["entries"]
    assert len({item["path"] for item in entries}) == 313
    assert [item["name"] for item in entries[-3:]] == ["A", "a", "b"]
    assert second["next_offset"] is None
    assert ".hidden" in {item["name"] for item in browse_files(
        tmp_path, offset=300, show_hidden=True)["entries"]}


@pytest.mark.parametrize("name", ["sample.html", "data.json", "LICENSE", "a.txt"])
def test_literal_preview_and_conflicts(tmp_path, name):
    target = tmp_path / name
    target.write_bytes(b"<script>bad()</script>\r\n")
    page, status = document_target_html(tmp_path, name, create_missing=True)
    assert status == HTTPStatus.OK and "&lt;script&gt;bad()" in page
    payload = _artifact_edit_payload(tmp_path, "document", name, rich_editor=True)
    assert not payload["rich_editor"]
    payload["markdown"] = "changed\n"
    saved = save_artifact_edit(tmp_path, "document", name, payload)
    assert target.read_bytes() == b"changed\r\n"
    payload["revision"] = saved["revision"]
    target.write_text("external")
    with pytest.raises(StateError, match="changed on disk"):
        save_artifact_edit(tmp_path, "document", name, payload)
    assert target.read_text() == "external"


def test_text_limits_and_empty_file(tmp_path):
    target = tmp_path / "empty"
    target.touch()
    document_target_html(tmp_path, "empty", create_missing=True)
    assert target.read_bytes() == b""
    for data in (b"abc\x00", b"\xff", b"x" * (TEXT_LIMIT + 1)):
        target.write_bytes(data)
        with pytest.raises(StateError):
            read_text_file(tmp_path, target)


@pytest.mark.parametrize("header,status,expected", [
    ("", 200, b"abcdef"), ("bytes=1-3", 206, b"bcd"),
    ("bytes=-2", 206, b"ef"), ("bytes=2-", 206, b"cdef"),
    ("bytes=9-", 416, b""), ("bytes=4-1", 416, b""),
])
def test_media_ranges(tmp_path, header, status, expected):
    (tmp_path / "video.MP4").write_bytes(b"abcdef")
    from electroboy.service.http import byte_range

    if status == 416:
        with pytest.raises(ValueError):
            byte_range(header, 6)
    else:
        start, end = byte_range(header, 6)
        assert b"abcdef"[start:end + 1] == expected


def test_external_text_preview_and_save(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    target = tmp_path / "external notes.txt"
    target.write_text("outside")
    page, status = document_target_html(root, str(target))
    assert status == HTTPStatus.OK and "outside" in page
    payload = _artifact_edit_payload(root, "document", str(target))
    assert payload["markdown"] == "outside"
    payload["markdown"] = "updated"
    save_artifact_edit(root, "document", str(target), payload)
    assert target.read_text() == "updated"
    assert not (root / target.name).exists()


def test_media_endpoint(tmp_path):
    from http.client import HTTPConnection
    from threading import Thread

    from electroboy.service import create_server
    from electroboy.state_store import StateStore

    root = tmp_path / "project"
    root.mkdir()
    StateStore(root).init_run(run_id="viewer")
    (root / "example.svg").write_bytes(b"<svg/>")
    (tmp_path / "clip.webm").write_bytes(b"abcdef")
    (tmp_path / "outside.svg").write_bytes(b"<svg/>")
    (root / "escape.svg").symlink_to(tmp_path / "outside.svg")
    with create_server(root, port=0, state_root=tmp_path / "state") as server:
        context = server.service_state.create_context()["context_id"]
        server.service_state.open_project(context, str(root))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def fetch(name, headers=None):
            connection = HTTPConnection(*server.server_address[:2], timeout=4)
            try:
                path = f"/api/files/media?context_id={context}&path={name}"
                connection.request("GET", path, headers=headers or {})
                response = connection.getresponse()
                return response.status, response.headers, response.read()
            finally:
                connection.close()

        try:
            status, headers, data = fetch("example.svg")
            assert status == 200 and data == b"<svg/>"
            assert headers["Content-Type"] == "image/svg+xml"
            status, headers, data = fetch("../clip.webm", {"Range": "bytes=1-3"})
            assert status == 206 and data == b"bcd"
            assert headers["Content-Range"] == "bytes 1-3/6"
            assert headers["Content-Length"] == "3"
            assert fetch("../clip.webm", {"Range": "bytes=6-"})[0] == 416
            for name in [str(tmp_path / "outside.svg"), "../outside.svg", "escape.svg"]:
                status, headers, data = fetch(name)
                assert status == 200 and data == b"<svg/>"
            assert fetch("missing.svg")[0] == 404
            assert fetch("..")[0] == 404
        finally:
            server.shutdown()
            thread.join(timeout=3)
