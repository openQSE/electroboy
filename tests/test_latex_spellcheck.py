"""LaTeX prose filtering and Aspell integration."""

from types import SimpleNamespace

import pytest

from electroboy.modules import latex_spellcheck


def test_prose_words_skip_latex_syntax_and_preserve_visible_arguments():
    text = ("\\documentclass{article}\n\\usepackage[utf8]{inputenc}\n"
            "\\section{A mispelled heading}\n"
            "Text \\textbf{wrng words} \\citep[see][page 2]{somekey} "
            "\\href{https://example.com/file}{visible link}.\n"
            "Math $x_{wroong}$ and \\(alpha + badmath\\). % commment\n"
            "\\begin{equation}\nx=misspelledmath\n\\end{equation}\n"
            "\\begin{verbatim}\nnotprosee \\foo\n\\end{verbatim}\n"
            "\\verb|untouchedcode| final prose.")
    words = [word for word, _, _ in latex_spellcheck.prose_words(text)]
    assert words == ["A", "mispelled", "heading", "Text", "wrng", "words", "visible", "link",
                     "Math", "and", "final", "prose"]


def test_spellcheck_returns_utf16_ranges_and_never_invokes_shell(monkeypatch):
    monkeypatch.setattr(latex_spellcheck.shutil, "which", lambda name: "/usr/bin/aspell")
    def run(command, **kwargs):
        assert command == ["/usr/bin/aspell", "-a", "--lang=en", "--encoding=utf-8"]
        assert "mispelled" in kwargs["input"] and "somekey" not in kwargs["input"]
        assert not kwargs.get("shell")
        return SimpleNamespace(returncode=0, stdout="@(#) Aspell\n*\n\n& mispelled 2 1: misspelled, dispelled\n\n", stderr="")
    monkeypatch.setattr(latex_spellcheck.subprocess, "run", run)
    result = latex_spellcheck.check_prose("😀 A mispelled \\cite{somekey}")
    assert result == [{"word": "mispelled", "start": 5, "end": 14,
                       "suggestions": ["misspelled", "dispelled"]}]


def test_missing_aspell_and_dictionary_errors_are_reported(monkeypatch):
    monkeypatch.setattr(latex_spellcheck.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="requires Aspell"):
        latex_spellcheck.check_prose("some prose")
    monkeypatch.setattr(latex_spellcheck.shutil, "which", lambda name: "/usr/bin/aspell")
    monkeypatch.setattr(latex_spellcheck.subprocess, "run", lambda *a, **k:
                        SimpleNamespace(returncode=1, stdout="", stderr="dictionary unavailable"))
    with pytest.raises(RuntimeError, match="dictionary unavailable"):
        latex_spellcheck.check_prose("some prose")


def test_real_aspell_detects_prose_misspelling():
    if not latex_spellcheck.shutil.which("aspell"):
        pytest.skip("Aspell is unavailable")
    result = latex_spellcheck.check_prose("A mispelled phrase \\cite{nonsensecitation} $nonsensemath$.")
    assert [item["word"] for item in result] == ["mispelled"]
    assert "misspelled" in result[0]["suggestions"]
