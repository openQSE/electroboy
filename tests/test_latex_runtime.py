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
    assert latex_runtime.install_runtime(tmp_path)["status"] == "installed"
    assert len(commands) == 1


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
