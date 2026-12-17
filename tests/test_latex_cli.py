"""CLI coverage for the service-side LaTeX capability."""

from electroboy.modules.latex_cli import command_provider


def test_check_reports_missing_tools(monkeypatch, capsys):
    monkeypatch.setattr("electroboy.modules.latex_cli.check_tools", lambda: {
        "pdflatex": "/usr/bin/pdflatex", "latexmk": None, "synctex": None,
    })
    assert command_provider().run(["--root", "/tmp", "latex", "check"]) == 1
    assert '"latexmk": null' in capsys.readouterr().out


def test_compile_returns_failure_and_prints_diagnostics(monkeypatch, capsys):
    monkeypatch.setattr("electroboy.modules.latex_cli.compile_project", lambda root, main: {
        "ok": False, "diagnostics": [{"path": main, "line": 7, "message": "bad"}],
    })
    assert command_provider().run(["latex", "compile", "/tmp/project", "main.tex"]) == 1
    output = capsys.readouterr().out
    assert '"line": 7' in output
    assert '"path": "main.tex"' in output
