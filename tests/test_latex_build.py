"""Integration tests for the shared LaTeX compiler and SyncTeX mapping."""

import shutil
import subprocess
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from electroboy.modules.latex_build import (compile_project, current_pdf, forward_search,
                                            inverse_search, parse_diagnostics)
from electroboy.modules.latex_project import LatexProject


pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("latexmk", "pdflatex", "synctex", "biber")),
    reason="LaTeX toolchain is unavailable",
)


def test_compile_inverse_search_and_keep_last_success(tmp_path):
    source = tmp_path / "main.tex"
    source.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "Hello world.\n\\end{document}\n",
        encoding="utf-8",
    )
    result = compile_project(tmp_path, "main.tex")
    assert result["ok"], result["log"]
    build_id, pdf = current_pdf(tmp_path)
    assert pdf.read_bytes().startswith(b"%PDF")
    assert build_id == result["build_id"]
    location = inverse_search(tmp_path, build_id, 1, 150, 130)
    assert location["path"] == "main.tex"
    assert location["line"] == 3
    forward = forward_search(tmp_path, build_id, "main.tex", 3)
    assert forward["page"] == 1
    assert forward["x"] > 0 and forward["y"] > 0
    assert not forward["stale"]
    source.write_text("\\documentclass{article}\n\\begin{document}\n\\badcommand\n\\end{document}\n")
    assert inverse_search(tmp_path, build_id, 1, 150, 130)["stale"]
    assert forward_search(tmp_path, build_id, "main.tex", 3)["stale"]
    failed = compile_project(tmp_path, "main.tex")
    assert not failed["ok"]
    assert failed["diagnostics"][0]["line"] == 3
    assert current_pdf(tmp_path)[0] == build_id
    with pytest.raises(ValueError, match="preview has changed"):
        inverse_search(tmp_path, "old", 1, 150, 130)


def test_extracted_multifile_source_project(tmp_path):
    archive = tmp_path / "project.zip"
    with ZipFile(archive, "w") as output:
        output.writestr("main.tex", "\\documentclass{article}\n\\begin{document}\n"
                        "\\input{sections/intro}\n\\bibliographystyle{plain}\n"
                        "\\bibliography{references}\n\\end{document}\n")
        output.writestr("sections/intro.tex", "A citation \\cite{example}.\n")
        output.writestr("references.bib", "@article{example,title={Example},"
                        "author={Smith, Alice},journal={Journal},year={2020}}\n")
    root = tmp_path / "project"
    root.mkdir()
    with ZipFile(archive) as source:
        source.extractall(root)
    result = compile_project(root, "main.tex")
    assert result["ok"], result["log"]
    assert current_pdf(root)[1].stat().st_size > 0
    (root / "sections" / "intro.tex").write_text("\\badcommand\n", encoding="utf-8")
    failed = compile_project(root, "main.tex")
    assert not failed["ok"]
    assert any(item["path"] == "sections/intro.tex" and item["line"] == 1
               for item in failed["diagnostics"])


def test_build_lock_rejects_concurrent_build(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    (tmp_path / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    build_dir = tmp_path / ".electroboy-latex-build"
    build_dir.mkdir()
    with (build_dir / "build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="already running"):
            compile_project(tmp_path, "main.tex")


def test_unmapped_and_outside_diagnostics_are_not_navigable(tmp_path):
    project = LatexProject(tmp_path)
    (tmp_path / "main.tex").write_text("x", encoding="utf-8")
    result = parse_diagnostics(project, "no location\n../outside.tex:2: error\nmain.tex:1: problem")
    assert result == [{"path": "main.tex", "line": 1, "message": "problem"}]


def test_multiple_errors_are_reported(tmp_path):
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\badcommand\n\\otherbadcommand\n\\end{document}\n", encoding="utf-8"
    )
    result = compile_project(tmp_path, "main.tex")
    assert not result["ok"]
    assert {item["line"] for item in result["diagnostics"]} >= {3, 4}


def test_compile_main_with_spaces(tmp_path):
    source = tmp_path / "main file.tex"
    source.write_text("\\documentclass{article}\n\\begin{document}Hello\\end{document}\n")
    result = compile_project(tmp_path, source.name)
    assert result["ok"], result["log"]


def test_timeout_kills_build_process_group_and_releases_lock(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    (tmp_path / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")

    class TimedOutProcess:
        pid = 12345

        def __init__(self):
            self.calls = 0

        def communicate(self, timeout=None):
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("latexmk", timeout)
            return "partial log", None

    with patch("electroboy.modules.latex_build.subprocess.Popen", return_value=TimedOutProcess()), \
         patch("electroboy.modules.latex_build.os.killpg") as kill:
        result = compile_project(tmp_path, "main.tex", timeout=1)
    assert not result["ok"]
    assert "timed out" in result["log"]
    kill.assert_called_once()
    with (tmp_path / ".electroboy-latex-build" / "build.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
