"""Install a pinned TeX Live runtime in the service state directory."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request


_RELEASE = "v2026.12.04"
_ARCHIVES = {
    "x86_64": ("x86_64", "13d4d59352f1a16c93bc982ac5c6d23f4b6b8f3c9b3f6399d7a75f28c0ead03f"),
    "aarch64": ("arm64", "ab5174fd70b58286c20861129026f9de0943fdc04705b6db9d18018e4e7e313a"),
}


def managed_bin(state_root: str | Path) -> Path:
    arch = {"aarch64": "aarch64-linux", "arm64": "aarch64-linux"}.get(
        platform.machine().lower(), "x86_64-linux"
    )
    return Path(state_root) / "latex" / "tinytex" / "bin" / arch


def install_runtime(state_root: str | Path) -> dict[str, object]:
    """Download and verify a private TinyTeX distribution without sudo."""
    if platform.system() != "Linux":
        raise RuntimeError("GUI tool installation currently supports Linux only")
    arch = platform.machine().lower()
    if arch == "arm64":
        arch = "aarch64"
    if arch not in _ARCHIVES:
        raise RuntimeError(f"unsupported Linux architecture: {arch}")
    if not shutil.which("perl"):
        raise RuntimeError("Perl is required to install and run the TeX toolchain")
    name_arch, expected = _ARCHIVES[arch]
    filename = f"TinyTeX-1-linux-{name_arch}-{_RELEASE}.tar.xz"
    url = f"https://github.com/rstudio/tinytex-releases/releases/download/{_RELEASE}/{filename}"
    parent = Path(state_root) / "latex"
    with _install_lock(parent):
        return _install(parent, arch, url, expected)


@contextmanager
def _install_lock(parent: Path):
    import fcntl
    parent.mkdir(parents=True, exist_ok=True)
    lock = os.open(parent / "install.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("LaTeX tool installation is already running") from error
        yield
    finally:
        os.close(lock)


def _tlmgr(bin_dir: Path, *args: str) -> tuple[int, str]:
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    try:
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", errors="replace") as output:
            result = subprocess.run([str(bin_dir / "tlmgr"), *args], env=env,
                                    stdout=output, stderr=subprocess.STDOUT,
                                    text=True, timeout=600, check=False)
            output.seek(0, os.SEEK_END)
            size = output.tell()
            output.seek(max(0, size - 4000))
            return result.returncode, output.read()
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("TeX package operation timed out") from error


def install_package(state_root: str | Path, name: str) -> dict[str, str]:
    """Install one named package into the managed TeX runtime."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}", name):
        raise ValueError("Enter a valid TeX Live package name")
    if platform.system() != "Linux":
        raise RuntimeError("Managed LaTeX package installation currently supports Linux only")
    parent = Path(state_root) / "latex"
    with _install_lock(parent):
        target = parent / "tinytex"
        bin_dir = managed_bin(state_root).absolute()
        if target.is_symlink() or not (bin_dir / "tlmgr").is_file():
            raise RuntimeError("Install the managed LaTeX tools first")
        code, output = _tlmgr(bin_dir, "info", "--only-installed", "--data", "name", name)
        if code == 0 and name in output.splitlines():
            return {"status": "already_installed", "package": name}
        if code == 0 or f"package {name} not locally!" not in output:
            raise RuntimeError("Could not check installed TeX packages: " + output.strip())
        code, output = _tlmgr(bin_dir, "info", "--data", "name", name)
        if code:
            if f"package {name} not found neither locally nor remote!" in output:
                return {"status": "not_found", "package": name}
            raise RuntimeError("Could not check the TeX package repository: " + output.strip())
        if name not in output.splitlines():
            raise RuntimeError("Could not confirm the requested package in the TeX repository")
        code, output = _tlmgr(bin_dir, "install", name)
        if code:
            raise RuntimeError("TeX package installation failed: " + output.strip())
        code, output = _tlmgr(bin_dir, "info", "--only-installed", "--data", "name", name)
        if code or name not in output.splitlines():
            raise RuntimeError("TeX package installation could not be verified: " + output.strip())
        return {"status": "installed", "package": name}


def _install(parent: Path, arch: str, url: str, expected: str) -> dict[str, object]:
    target = parent / "tinytex"
    bin_name = "aarch64-linux" if arch == "aarch64" else "x86_64-linux"
    if target.is_symlink():
        raise RuntimeError("managed TeX runtime cannot be a symbolic link")
    if all((target / "bin" / bin_name / name).is_file() for name in ("pdflatex", "latexmk", "synctex", "biber")):
        return {"status": "installed"}
    with tempfile.TemporaryDirectory(prefix="install-", dir=parent) as temporary:
        work = Path(temporary)
        archive = work / "runtime.tar.xz"
        digest = hashlib.sha256()
        size = 0
        with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    raise RuntimeError("TeX runtime download exceeded the expected size")
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError("downloaded TeX runtime failed its checksum")
        with tarfile.open(archive, "r:xz") as package:
            for member in package.getmembers():
                destination = (work / member.name).resolve()
                if not destination.is_relative_to(work.resolve()):
                    raise RuntimeError("unsafe path in TeX runtime archive")
                if member.issym() or member.islnk():
                    link_base = destination.parent if member.issym() else work
                    if not (link_base / member.linkname).resolve().is_relative_to(work.resolve()):
                        raise RuntimeError("unsafe link in TeX runtime archive")
                if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
                    raise RuntimeError("unsupported entry in TeX runtime archive")
            package.extractall(work)
        staged = work / ".TinyTeX"
        bin_dir = staged / "bin" / bin_name
        env = os.environ.copy()
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
        result = subprocess.run([str(bin_dir / "tlmgr"), "install", "synctex", "biber",
                                 "collection-latexrecommended", "collection-latexextra",
                                 "collection-fontsrecommended", "collection-bibtexextra", "ieeetran"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=600, check=False)
        if result.returncode:
            raise RuntimeError("TeX package installation failed: " + result.stdout[-4000:])
        if not all((bin_dir / name).is_file() for name in ("pdflatex", "latexmk", "synctex", "biber")):
            raise RuntimeError("installed TeX runtime is missing required tools")
        previous = work / "previous-runtime"
        had_previous = target.exists()
        if had_previous:
            os.rename(target, previous)
        try:
            os.rename(staged, target)
        except OSError:
            if had_previous:
                os.rename(previous, target)
            raise
    return {"status": "installed"}
