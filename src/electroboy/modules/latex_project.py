"""Filesystem operations for a local LaTeX project."""

from __future__ import annotations

from pathlib import Path
import re
import shutil


class LatexProject:
    """Manage project entries without allowing paths outside the project."""

    def __init__(self, root: str | Path):
        if not str(root).strip():
            raise ValueError("project root is required")
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("project root must be a directory")

    def path(self, relative: str, *, allow_root: bool = False) -> Path:
        name = Path(relative)
        if name.is_absolute() or ".." in name.parts:
            raise ValueError("path must be relative to the project")
        target = self.root.joinpath(name)
        # Refuse symlinks even when their current target happens to be inside.
        current = self.root
        for part in name.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("project paths cannot contain symlinks")
        if not target.resolve().is_relative_to(self.root):
            raise ValueError("path escapes the project")
        if target == self.root and not allow_root:
            raise ValueError("operation cannot target the project root")
        return target

    def list_entries(self, relative: str = "") -> list[dict[str, object]]:
        directory = self.path(relative, allow_root=True)
        return [
            {"name": entry.name, "path": entry.relative_to(self.root).as_posix(),
             "directory": entry.is_dir(), "symlink": entry.is_symlink()}
            for entry in sorted(directory.iterdir(), key=lambda item: item.name.casefold())
            if entry.name != ".electroboy-latex-build"
        ]

    def main_candidates(self) -> list[str]:
        candidates = []
        for entry in self.root.rglob("*.tex"):
            try:
                if ".electroboy-latex-build" in entry.relative_to(self.root).parts:
                    continue
                path = self.path(entry.relative_to(self.root).as_posix())
                if re.search(r"(?m)^\s*\\documentclass(?:\[.*?\])?\s*\{", path.read_text(encoding="utf-8")):
                    candidates.append(path.relative_to(self.root).as_posix())
            except (OSError, UnicodeError, ValueError):
                continue
        return sorted(candidates)

    def create(self, relative: str, *, directory: bool = False) -> None:
        target = self.path(relative)
        if directory:
            target.mkdir()
        else:
            target.touch(exist_ok=False)

    def rename(self, source: str, destination: str) -> None:
        old, new = self.path(source), self.path(destination)
        if new.exists():
            raise FileExistsError(str(new))
        old.rename(new)

    def delete(self, relative: str) -> None:
        target = self.path(relative)
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
