"""Integration tests for the shared LaTeX compiler and SyncTeX mapping."""

import shutil

import pytest

from electroboy.modules.latex_build import compile_project, current_pdf, inverse_search


pytestmark = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("latexmk", "pdflatex", "synctex")),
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
    source.write_text("\\documentclass{article}\n\\begin{document}\n\\badcommand\n\\end{document}\n")
    failed = compile_project(tmp_path, "main.tex")
    assert not failed["ok"]
    assert failed["diagnostics"][0]["line"] == 3
    assert current_pdf(tmp_path)[0] == build_id
    with pytest.raises(ValueError, match="preview has changed"):
        inverse_search(tmp_path, "old", 1, 150, 130)
