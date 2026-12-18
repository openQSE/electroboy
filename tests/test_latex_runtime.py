"""Tests for managed GUI installation of the TeX toolchain."""

import hashlib
import io
import tarfile
from types import SimpleNamespace

import pytest

from electroboy.modules import latex_runtime


def archive_bytes():
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:xz") as archive:
        for name in ("tlmgr", "pdflatex", "latexmk", "synctex", "biber"):
            content = b"test binary"
            entry = tarfile.TarInfo(f".TinyTeX/bin/x86_64-linux/{name}")
            entry.mode = 0o755
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return output.getvalue()


def test_installs_verified_runtime_in_service_state(tmp_path, monkeypatch):
    data = archive_bytes()
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(latex_runtime.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(latex_runtime.shutil, "which", lambda name: "/usr/bin/perl")
    monkeypatch.setitem(latex_runtime._ARCHIVES, "x86_64", ("x86_64", hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(latex_runtime.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(data))
    commands = []
    monkeypatch.setattr(latex_runtime.subprocess, "run", lambda args, **kwargs: commands.append(args) or SimpleNamespace(returncode=0, stdout=""))
    assert latex_runtime.install_runtime(tmp_path)["status"] == "installed"
    assert (latex_runtime.managed_bin(tmp_path) / "synctex").is_file()
    assert "collection-latexextra" in commands[0]
    assert "ieeetran" in commands[0]
    assert latex_runtime.install_runtime(tmp_path)["status"] == "installed"
    assert len(commands) == 1


def managed_tlmgr(tmp_path, monkeypatch):
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(latex_runtime.platform, "machine", lambda: "x86_64")
    executable = latex_runtime.managed_bin(tmp_path) / "tlmgr"
    executable.parent.mkdir(parents=True)
    executable.touch()


def test_install_package_checks_repository_installs_and_verifies(tmp_path, monkeypatch):
    managed_tlmgr(tmp_path, monkeypatch)
    commands = []
    results = iter([(1, "tlmgr: package ieeetran not locally!"),
                    (0, "ieeetran\n"), (0, "installed"), (0, "ieeetran\n")])
    def run(bin_dir, *args):
        commands.append((bin_dir, args))
        return next(results)
    monkeypatch.setattr(latex_runtime, "_tlmgr", run)
    assert latex_runtime.install_package(tmp_path, "ieeetran")["status"] == "installed"
    assert commands[2][1] == ("install", "ieeetran")
    assert all(command[0] == latex_runtime.managed_bin(tmp_path) for command in commands)


def test_install_package_already_installed_and_unknown(tmp_path, monkeypatch):
    managed_tlmgr(tmp_path, monkeypatch)
    monkeypatch.setattr(latex_runtime, "_tlmgr", lambda *args: (0, "ieeetran\n"))
    assert latex_runtime.install_package(tmp_path, "ieeetran")["status"] == "already_installed"
    results = iter([(1, "tlmgr: package absent not locally!"),
                    (1, "tlmgr: package absent not found neither locally nor remote!")])
    monkeypatch.setattr(latex_runtime, "_tlmgr", lambda *args: next(results))
    assert latex_runtime.install_package(tmp_path, "absent")["status"] == "not_found"


def test_install_package_reports_repository_and_install_failures(tmp_path, monkeypatch):
    managed_tlmgr(tmp_path, monkeypatch)
    for results in (
        [(1, "tlmgr: package ieeetran not locally!"), (1, "repository unavailable")],
        [(1, "tlmgr: package ieeetran not locally!"), (0, "ieeetran\n"), (1, "download failed")],
        [(1, "tlmgr: package ieeetran not locally!"), (0, "ieeetran\n"), (0, ""), (1, "missing")],
    ):
        responses = iter(results)
        monkeypatch.setattr(latex_runtime, "_tlmgr", lambda *args: next(responses))
        with pytest.raises(RuntimeError):
            latex_runtime.install_package(tmp_path, "ieeetran")


@pytest.mark.parametrize("name", ["", "-repository", "../escape", "foo bar", "x;whoami"])
def test_install_package_rejects_invalid_names(tmp_path, name):
    with pytest.raises(ValueError, match="package name"):
        latex_runtime.install_package(tmp_path, name)


def test_install_package_requires_managed_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    with pytest.raises(RuntimeError, match="managed LaTeX tools first"):
        latex_runtime.install_package(tmp_path, "ieeetran")


def test_install_package_uses_installation_lock(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    managed_tlmgr(tmp_path, monkeypatch)
    with (tmp_path / "latex" / "install.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="already running"):
            latex_runtime.install_package(tmp_path, "ieeetran")


def test_tlmgr_invoked_without_shell(tmp_path, monkeypatch):
    def run(args, **kwargs):
        assert args == [str(tmp_path / "tlmgr"), "install", "ieeetran"]
        assert not kwargs.get("shell")
        kwargs["stdout"].write("ok")
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(latex_runtime.subprocess, "run", run)
    assert latex_runtime._tlmgr(tmp_path, "install", "ieeetran") == (0, "ok")


def test_rejects_wrong_checksum_without_publishing(tmp_path, monkeypatch):
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(latex_runtime.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(latex_runtime.shutil, "which", lambda name: "/usr/bin/perl")
    monkeypatch.setattr(latex_runtime.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b"bad data"))
    with pytest.raises(RuntimeError, match="checksum"):
        latex_runtime.install_runtime(tmp_path)
    assert not (tmp_path / "latex" / "tinytex").exists()


def test_rejects_simultaneous_installation(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(latex_runtime.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(latex_runtime.shutil, "which", lambda name: "/usr/bin/perl")
    parent = tmp_path / "latex"
    parent.mkdir()
    with (parent / "install.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match="already running"):
            latex_runtime.install_runtime(tmp_path)


def test_rejects_archive_path_escape(tmp_path, monkeypatch):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:xz") as archive:
        entry = tarfile.TarInfo("../escape")
        entry.size = 1
        archive.addfile(entry, io.BytesIO(b"x"))
    data = output.getvalue()
    monkeypatch.setattr(latex_runtime.platform, "system", lambda: "Linux")
    monkeypatch.setattr(latex_runtime.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(latex_runtime.shutil, "which", lambda name: "/usr/bin/perl")
    monkeypatch.setitem(latex_runtime._ARCHIVES, "x86_64", ("x86_64", hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(latex_runtime.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(data))
    with pytest.raises(RuntimeError, match="unsafe path"):
        latex_runtime.install_runtime(tmp_path)
    assert not (tmp_path / "escape").exists()
