"""CLI coverage for the service-side LaTeX capability."""

from electroboy.modules.latex_cli import command_provider
from types import SimpleNamespace


def test_check_reports_missing_tools(monkeypatch, capsys):
    monkeypatch.setattr("electroboy.modules.latex_cli.check_tools", lambda *args: {
        "pdflatex": "/usr/bin/pdflatex", "latexmk": None, "synctex": None,
    })
    assert command_provider().run(["--root", "/tmp", "latex", "check"]) == 1
    assert '"latexmk": null' in capsys.readouterr().out


def test_compile_returns_failure_and_prints_diagnostics(monkeypatch, capsys):
    monkeypatch.setattr("electroboy.modules.latex_cli.compile_project", lambda root, main, **kwargs: {
        "ok": False, "diagnostics": [{"path": main, "line": 7, "message": "bad"}],
    })
    assert command_provider().run(["latex", "compile", "/tmp/project", "main.tex"]) == 1
    output = capsys.readouterr().out
    assert '"line": 7' in output
    assert '"path": "main.tex"' in output


def test_inverse_search_returns_shared_mapping(monkeypatch, capsys):
    expected = {"path": "sections/intro.tex", "line": 3, "build_id": "abc"}
    monkeypatch.setattr("electroboy.modules.latex_cli.inverse_search",
                        lambda *arguments, **kwargs: expected)
    assert command_provider().run(["latex", "inverse-search", "/tmp/project",
                                   "abc", "1", "150", "130"]) == 0
    assert '"path": "sections/intro.tex"' in capsys.readouterr().out


def test_install_invokes_apt_and_checks_tools(monkeypatch):
    commands = []
    monkeypatch.setattr("electroboy.modules.latex_cli.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr("electroboy.modules.latex_cli.os.geteuid", lambda: 0)
    monkeypatch.setattr("electroboy.modules.latex_cli.subprocess.run",
                        lambda command, check: commands.append(command) or SimpleNamespace(returncode=0))
    monkeypatch.setattr("electroboy.modules.latex_cli.check_tools", lambda: {"pdflatex": "/usr/bin/pdflatex"})
    assert command_provider().run(["latex", "install"]) == 0
    assert commands[0][:3] == ["apt-get", "install", "-y"]
    assert "latexmk" in commands[0] and "biber" in commands[0]


def test_check_uses_configured_service_runtime(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr("electroboy.modules.latex_cli.check_tools", lambda path: seen.append(path) or {"pdflatex": "/managed/pdflatex"})
    assert command_provider().run(["latex", "--state-root", str(tmp_path), "check"]) == 0
    assert str(seen[0]).startswith(str(tmp_path / "latex" / "tinytex"))
