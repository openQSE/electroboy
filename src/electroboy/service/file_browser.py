"""Core filesystem browsing primitives used by file-picker modules."""

from __future__ import annotations

from pathlib import Path

from electroboy.artifact_types import DOCUMENT_TYPE_MARKDOWN, document_type_from_path
from electroboy.state_store import StateError

MAX_BROWSER_ENTRIES = 300
MAX_BROWSER_DIRECTORY_NAVIGATION_ENTRIES = 240


def create_directory(parent: Path | str, name: str) -> dict[str, str]:
    """Create one child directory beneath an existing browser directory."""

    if isinstance(parent, str) and not parent.strip():
        raise StateError("parent directory is required")
    directory = _readable_directory(parent)
    folder_name = name.strip()
    if not folder_name:
        raise StateError("folder name is required")
    if folder_name in {".", ".."} or "/" in folder_name or "\\" in folder_name:
        raise StateError("folder name must be a single path component")
    child = directory / folder_name
    try:
        child.mkdir()
    except FileExistsError as error:
        raise StateError(f"path already exists: {child}") from error
    except OSError as error:
        raise StateError(f"could not create directory: {error}") from error
    return {"name": child.name, "path": str(child), "type": "directory"}


def browse_directories(
    path: Path | str,
    *,
    show_hidden: bool = False,
) -> dict[str, object]:
    """Return visible child directories for a directory picker."""

    directory = _readable_directory(path)
    try:
        children = sorted(
            [
                child
                for child in directory.iterdir()
                if child.is_dir() and _browser_entry_visible(child, show_hidden)
            ],
            key=lambda child: (child.name.lower(), child.name),
        )
    except OSError as error:
        raise StateError(f"could not read directory: {error}") from error
    return {
        "path": str(directory),
        "parent": str(directory.parent) if directory.parent != directory else None,
        "entries": [
            {"name": child.name, "path": str(child)} for child in children[:200]
        ],
    }


def browse_files(
    path: Path | str,
    *,
    show_hidden: bool = False,
    offset: int = 0,
) -> dict[str, object]:
    """Return a page of visible child directories and files."""

    return _browse_matching_files(path, show_hidden=show_hidden, offset=offset)


def browse_markdown_files(
    path: Path | str,
    *,
    offset: int = 0,
    show_hidden: bool = False,
) -> dict[str, object]:
    """Return child directories and Markdown files for a document picker."""

    return _browse_matching_files(
        path,
        show_hidden=show_hidden,
        document_type=DOCUMENT_TYPE_MARKDOWN,
        offset=offset,
    )


def _browse_matching_files(
    path: Path | str,
    *,
    show_hidden: bool,
    suffix: str | None = None,
    document_type: str | None = None,
    offset: int = 0,
) -> dict[str, object]:
    directory = _readable_directory(path)
    try:
        visible_children = [
            child
            for child in directory.iterdir()
            if _browser_entry_visible(child, show_hidden)
        ]
        directories = sorted(
            [
                child
                for child in visible_children
                if child.is_dir()
            ],
            key=lambda child: (child.name.lower(), child.name),
        )
        files = sorted(
            [
                child
                for child in visible_children
                if child.is_file() and _browser_file_matches(
                    child,
                    suffix=suffix,
                    document_type=document_type,
                )
            ],
            key=lambda child: (child.name.lower(), child.name),
        )
    except OSError as error:
        raise StateError(f"could not read directory: {error}") from error
    if document_type and files:
        limit = MAX_BROWSER_DIRECTORY_NAVIGATION_ENTRIES
        children = directories[:limit] + files + directories[limit:]
    else:
        children = directories + files
    offset = max(0, offset)
    page = children[offset:offset + MAX_BROWSER_ENTRIES]
    next_offset = offset + len(page)
    return {
        "path": str(directory),
        "parent": str(directory.parent) if directory.parent != directory else None,
        "entries": [
            {
                "name": child.name,
                "path": str(child),
                "type": "directory" if child.is_dir() else "file",
            }
            for child in page
        ],
        "next_offset": next_offset if next_offset < len(children) else None,
    }



def _browser_file_matches(
    path: Path,
    *,
    suffix: str | None,
    document_type: str | None,
) -> bool:
    if suffix is not None and path.suffix.lower() != suffix:
        return False
    if document_type is not None and document_type_from_path(path) != document_type:
        return False
    return True


def _readable_directory(path: Path | str) -> Path:
    directory = Path(path).expanduser().resolve()
    if not directory.exists():
        raise StateError(f"directory does not exist: {directory}")
    if not directory.is_dir():
        raise StateError(f"path is not a directory: {directory}")
    return directory


def _browser_entry_visible(path: Path, show_hidden: bool) -> bool:
    return show_hidden or not path.name.startswith(".")
