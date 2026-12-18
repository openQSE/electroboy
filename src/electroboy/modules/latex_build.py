"""Compile LaTeX projects and map PDF positions back to source."""

from __future__ import annotations

import os
import hashlib
import math
from pathlib import Path
import re
import signal
import shutil
import subprocess
import tempfile
import uuid

try:
    import fcntl
except ImportError:  # Windows uses byte-range file locking.
    fcntl = None
    import msvcrt

from .latex_project import LatexProject

BUILD_DIRECTORY = ".electroboy-latex-build"
TOOLS = ("pdflatex", "latexmk", "synctex", "biber")


def project_signature(project: LatexProject) -> str:
    digest = hashlib.sha256()
    for root, directories, files in os.walk(project.root, followlinks=False):
        directories[:] = sorted(name for name in directories
                                if name not in {BUILD_DIRECTORY, ".git", ".electroboy"}
                                and not (Path(root) / name).is_symlink())
        for name in sorted(files):
            path = Path(root) / name
            if path.is_symlink():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            digest.update(f"{path.relative_to(project.root)}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def check_tools(tool_dir: str | Path | None = None) -> dict[str, str | None]:
    search_path = os.environ.get("PATH", "")
    if tool_dir is not None:
        search_path = str(tool_dir) + os.pathsep + search_path
    return {name: shutil.which(name, path=search_path) for name in TOOLS}


def compile_project(root: str | Path, main: str, timeout: int = 120,
                    tool_dir: str | Path | None = None) -> dict:
    project = LatexProject(root)
    source = project.path(main)
    if source.suffix.lower() != ".tex" or not source.is_file():
        raise ValueError("main file must be an existing .tex file")
    tools = check_tools(tool_dir)
    missing = [name for name, path in tools.items() if not path]
    if missing:
        raise RuntimeError("missing LaTeX tools: " + ", ".join(missing))
    build_root = project.path(BUILD_DIRECTORY)
    build_root.mkdir(exist_ok=True)
    lock = build_root / "build.lock"
    if lock.is_symlink():
        raise ValueError("build lock cannot be a symlink")
    descriptor = os.open(lock, os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            if fcntl is not None:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("a build is already running for this project") from error
        with tempfile.TemporaryDirectory(prefix="build-", dir=build_root) as directory:
            signature = project_signature(project)
            command = [tools["latexmk"], "-norc", "-pdf", "-interaction=nonstopmode",
                       "-file-line-error", "-synctex=1",
                       "-pdflatex=pdflatex -no-shell-escape %O %S",
                       f"-outdir={directory}", str(source)]
            env = os.environ.copy()
            if tool_dir is not None:
                env["PATH"] = str(tool_dir) + os.pathsep + env.get("PATH", "")
            process = subprocess.Popen(command, cwd=project.root, text=True, env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       start_new_session=os.name != "nt")
            try:
                log, _ = process.communicate(timeout=timeout)
                success = process.returncode == 0
            except subprocess.TimeoutExpired:
                try:
                    if os.name == "nt":
                        process.kill()
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                log, _ = process.communicate()
                log += "\nBuild timed out."
                success = False
            diagnostics = parse_diagnostics(project, log)
            pdf = Path(directory) / (source.stem + ".pdf")
            sync = Path(directory) / (source.stem + ".synctex.gz")
            if success and pdf.is_file() and sync.is_file():
                build_id = uuid.uuid4().hex
                destination = build_root / build_id
                destination.mkdir()
                shutil.copy2(pdf, destination / pdf.name)
                shutil.copy2(sync, destination / sync.name)
                (destination / "source-signature").write_text(signature, encoding="ascii")
                pointer = build_root / ("current-" + build_id)
                pointer.write_text(build_id + "\n" + pdf.name + "\n", encoding="utf-8")
                os.replace(pointer, build_root / "current")
                return {"ok": True, "build_id": build_id, "pdf": pdf.name,
                        "stale": signature != project_signature(project),
                        "log": log, "diagnostics": diagnostics}
            return {"ok": False, "log": log, "diagnostics": diagnostics}
    finally:
        os.close(descriptor)


def parse_diagnostics(project: LatexProject, log: str) -> list[dict]:
    diagnostics = []
    for line in log.splitlines():
        match = re.match(r"^(.+?\.tex):(\d+):\s*(.*)$", line)
        if not match:
            continue
        raw_path = Path(match.group(1))
        try:
            relative = raw_path.relative_to(project.root) if raw_path.is_absolute() else raw_path
            path = project.path(relative.as_posix())
            if not path.is_file():
                continue
        except ValueError:
            continue
        diagnostics.append({"path": relative.as_posix(), "line": int(match.group(2)),
                            "message": match.group(3)})
    return diagnostics


def current_pdf(root: str | Path) -> tuple[str, Path]:
    project = LatexProject(root)
    build_root = project.path(BUILD_DIRECTORY)
    lines = (build_root / "current").read_text(encoding="utf-8").splitlines()
    if len(lines) != 2 or not re.fullmatch(r"[0-9a-f]{32}", lines[0]):
        raise ValueError("invalid build metadata")
    if Path(lines[1]).name != lines[1] or not lines[1].endswith(".pdf"):
        raise ValueError("invalid build metadata")
    pdf = project.path(f"{BUILD_DIRECTORY}/{lines[0]}/{lines[1]}")
    if not pdf.is_file():
        raise FileNotFoundError("successful PDF is unavailable")
    return lines[0], pdf


def inverse_search(root: str | Path, build_id: str, page: int,
                   x: float, y: float, tool_dir: str | Path | None = None) -> dict:
    project = LatexProject(root)
    current_id, pdf = current_pdf(root)
    if current_id != build_id:
        raise ValueError("preview has changed; retry with the current build")
    if page < 1 or x < 0 or y < 0:
        raise ValueError("invalid PDF position")
    synctex = check_tools(tool_dir)["synctex"]
    if not synctex:
        raise RuntimeError("missing LaTeX tool: synctex")
    result = subprocess.run([synctex, "edit", "-o", f"{page}:{x}:{y}:{pdf}"],
                            cwd=project.root, text=True, capture_output=True,
                            timeout=15, check=False)
    source = re.search(r"^Input:(.+)$", result.stdout, re.MULTILINE)
    line = re.search(r"^Line:(\d+)$", result.stdout, re.MULTILINE)
    if result.returncode or not source or not line:
        raise ValueError("no source location for this PDF position")
    path = Path(source.group(1))
    if path.is_absolute():
        path = path.relative_to(project.root)
    resolved = project.path(path.as_posix())
    if not resolved.is_file():
        raise ValueError("mapped source file is unavailable")
    if current_pdf(root)[0] != build_id:
        raise ValueError("preview has changed; retry with the current build")
    signature_file = pdf.parent / "source-signature"
    stale = not signature_file.is_file() or signature_file.read_text(encoding="ascii") != project_signature(project)
    return {"path": path.as_posix(), "line": int(line.group(1)), "build_id": build_id,
            "stale": stale}


def forward_search(root: str | Path, build_id: str, path: str, line: int,
                   tool_dir: str | Path | None = None) -> dict:
    """Resolve a project source line in the current successful PDF build."""
    project = LatexProject(root)
    source = project.path(path)
    if not source.is_file() or source.suffix.lower() != ".tex" or line < 1:
        raise ValueError("invalid LaTeX source location")
    current_id, pdf = current_pdf(root)
    if current_id != build_id:
        raise ValueError("preview has changed; retry with the current build")
    synctex = check_tools(tool_dir)["synctex"]
    if not synctex:
        raise RuntimeError("missing LaTeX tool: synctex")
    result = subprocess.run([synctex, "view", "-i", f"{line}:0:{source}", "-o", str(pdf)],
                            cwd=project.root, text=True, capture_output=True,
                            timeout=15, check=False)
    fields = {}
    for key in ("Page", "x", "y", "W", "H"):
        match = re.search(rf"^{key}:([^\r\n]+)$", result.stdout, re.MULTILINE)
        if not match:
            raise ValueError("no PDF location for this source line")
        try:
            fields[key] = float(match.group(1))
        except ValueError as error:
            raise ValueError("invalid SyncTeX location") from error
    if result.returncode or not all(math.isfinite(value) for value in fields.values()):
        raise ValueError("no PDF location for this source line")
    page = fields["Page"]
    if page < 1 or not page.is_integer() or fields["x"] < 0 or fields["y"] < 0:
        raise ValueError("invalid SyncTeX location")
    if current_pdf(root)[0] != build_id:
        raise ValueError("preview has changed; retry with the current build")
    signature = pdf.parent / "source-signature"
    stale = not signature.is_file() or signature.read_text(encoding="ascii") != project_signature(project)
    return {"page": int(page), "x": fields["x"], "y": fields["y"],
            "width": max(0, fields["W"]), "height": max(0, fields["H"]),
            "build_id": build_id, "stale": stale}
