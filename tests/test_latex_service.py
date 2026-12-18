"""Service contract tests for LaTeX source operations."""

import base64
from types import SimpleNamespace
from unittest.mock import patch

from electroboy.modules.latex import _action
from electroboy.modules.latex_runtime import managed_bin


def call(root, action, **values):
    payload = {"root": str(root), "action": action, **values}
    return _action(SimpleNamespace(body=lambda: payload, config=SimpleNamespace(state_root=root)))


def test_source_revision_and_image_import(tmp_path):
    source = tmp_path / "main.tex"
    source.write_text("first", encoding="utf-8")
    read = call(tmp_path, "read", path="main.tex")
    assert read.payload["text"] == "first"
    source.write_text("external", encoding="utf-8")
    conflict = call(tmp_path, "save", path="main.tex", text="local",
                    revision=read.payload["revision"])
    assert conflict.status == 409
    assert source.read_text() == "external"
    encoded = base64.b64encode(b"image bytes").decode()
    assert call(tmp_path, "import", path="fig.png", data=encoded).payload["ok"]
    assert (tmp_path / "fig.png").read_bytes() == b"image bytes"
    assert call(tmp_path, "import", path="fig.png", data=encoded).status == 409
    assert call(tmp_path, "import", path="../escape.png", data=encoded).status == 409


def test_image_viewer_errors_are_reported(tmp_path):
    (tmp_path / "figure.png").write_bytes(b"image")
    with patch("electroboy.modules.latex.subprocess.Popen", side_effect=FileNotFoundError("no viewer")):
        response = call(tmp_path, "view-image", path="figure.png")
    assert response.status == 409
    assert "no viewer" in response.payload["error"]


def test_image_viewer_uses_service_file_path(tmp_path):
    (tmp_path / "figure.png").write_bytes(b"image")
    process = SimpleNamespace(returncode=0, communicate=lambda timeout: (None, b""))
    with patch("electroboy.modules.latex.subprocess.Popen", return_value=process) as launch:
        response = call(tmp_path, "view-image", path="figure.png")
    assert response.payload["ok"]
    assert launch.call_args.args[0][-1] == str(tmp_path / "figure.png")


def test_text_encoding_and_line_endings_are_preserved(tmp_path):
    source = tmp_path / "main.tex"
    source.write_bytes("café\r\nnext\r\n".encode("latin-1"))
    data = call(tmp_path, "read", path="main.tex").payload
    assert data["text"] == "café\nnext\n"
    assert data["encoding"] == "latin-1"
    result = call(tmp_path, "save", path="main.tex", revision=data["revision"],
                  text=data["text"] + "end\n", encoding=data["encoding"],
                  line_ending=data["line_ending"])
    assert result.status == 200
    assert source.read_bytes() == "café\r\nnext\r\nend\r\n".encode("latin-1")


def test_binary_content_is_not_opened_as_text(tmp_path):
    (tmp_path / "figure.pdf").write_bytes(b"%PDF\x00binary")
    result = call(tmp_path, "read", path="figure.pdf")
    assert result.status == 409
    assert "binary" in result.payload["error"]


def test_gui_install_and_check_use_service_state_directory(tmp_path):
    with patch("electroboy.modules.latex.install_runtime", return_value={"status": "installed"}) as install, \
         patch("electroboy.modules.latex.check_tools", side_effect=[{"pdflatex": None}, {"pdflatex": "/managed/pdflatex"}]) as check:
        result = call(tmp_path, "install")
    install.assert_called_once_with(tmp_path)
    assert str(check.call_args.args[0]).startswith(str(tmp_path / "latex" / "tinytex"))
    assert result.payload["tools"]["pdflatex"] == "/managed/pdflatex"


def test_gui_install_reports_failure(tmp_path):
    with patch("electroboy.modules.latex.check_tools", return_value={"pdflatex": None}), \
         patch("electroboy.modules.latex.install_runtime", side_effect=RuntimeError("download failed")):
        result = call(tmp_path, "install")
    assert result.status == 409
    assert result.payload["error"] == "download failed"


def test_package_install_does_not_require_project(tmp_path):
    with patch("electroboy.modules.latex.install_package", return_value={"status": "installed", "package": "ieeetran"}) as install:
        result = call(tmp_path / "missing-project", "install-package", package="ieeetran")
    install.assert_called_once_with(tmp_path / "missing-project", "ieeetran")
    assert result.payload["status"] == "installed"


def test_gui_can_install_managed_runtime_when_system_tools_exist(tmp_path):
    with patch("electroboy.modules.latex.check_tools", return_value={"pdflatex": "/usr/bin/pdflatex"}), \
         patch("electroboy.modules.latex.install_runtime", return_value={"status": "installed"}) as install:
        result = call(tmp_path, "install", managed=True)
    assert result.status == 200
    install.assert_called_once_with(tmp_path)


def test_forward_search_service_passes_project_source_and_build(tmp_path):
    with patch("electroboy.modules.latex.forward_search", return_value={"page": 1}) as search:
        result = call(tmp_path, "forward-search", path="main.tex", line=3, build_id="build")
    assert result.payload["page"] == 1
    assert search.call_args.args == (tmp_path.resolve(), "build", "main.tex", 3)
    assert search.call_args.kwargs["tool_dir"] == managed_bin(tmp_path)


def test_spellcheck_uses_editor_buffer_without_project(tmp_path):
    with patch("electroboy.modules.latex.check_prose", return_value=[{"word": "wrng", "start": 0, "end": 4}]) as check:
        response = call(tmp_path / "not-a-project", "spellcheck", text="wrng")
    check.assert_called_once_with("wrng")
    assert response.payload["misspellings"][0]["word"] == "wrng"
