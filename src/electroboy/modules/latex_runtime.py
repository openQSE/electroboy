"""Install a pinned TeX Live runtime in the service state directory."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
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
    import fcntl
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
    parent.mkdir(parents=True, exist_ok=True)
    lock = os.open(parent / "install.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("LaTeX tool installation is already running") from error
        return _install(parent, arch, url, expected)
    finally:
        os.close(lock)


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
                                 "collection-fontsrecommended", "collection-bibtexextra"],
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
