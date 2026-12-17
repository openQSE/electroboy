"""Tests for the LaTeX project filesystem boundary."""

import pytest

from electroboy.modules.latex_project import LatexProject


def test_project_files_and_main_candidates(tmp_path):
    project = LatexProject(tmp_path)
    project.create("sections", directory=True)
    project.create("main.tex")
    (tmp_path / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    project.create("sections/intro.tex")
    assert project.main_candidates() == ["main.tex"]
    assert [entry["name"] for entry in project.list_entries()] == ["main.tex", "sections"]
    project.rename("sections/intro.tex", "sections/chapter.tex")
    with pytest.raises(FileExistsError):
        project.rename("sections/chapter.tex", "main.tex")
    project.delete("sections")
    assert not (tmp_path / "sections").exists()


def test_project_rejects_escape_and_symlinks(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    project = LatexProject(root)
    for path in ("../outside/file", str(outside), "link/file", ""):
        with pytest.raises(ValueError):
            project.create(path)
    assert not (outside / "file").exists()
