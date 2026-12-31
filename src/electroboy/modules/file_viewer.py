"""Project file reads shared by the document editor and media pane."""

import hashlib
from http import HTTPStatus
from threading import Lock
from pathlib import Path

from electroboy.artifact_types import document_type_from_text
from electroboy.service.http import StreamResponse, TextResponse
from electroboy.state_store import StateError

_save_lock = Lock()
TEXT_LIMIT = 8 * 1024 * 1024
MEDIA = {
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".avif": "image/avif", ".mp4": "video/mp4", ".webm": "video/webm",
    ".ogv": "video/ogg", ".ogg": "video/ogg",
}


def project_file(root, path):
    root = Path(root).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise StateError(f"{target.name} is not an accessible project file")
    return target


def literal_file(root, path):
    if Path(path).suffix.lower() in {".md", ".markdown", ".mdown", ".mkd"}:
        return False
    target = project_file(root, path)
    with target.open("rb") as source:
        header = source.read(4096).decode("utf-8", errors="ignore")
    return document_type_from_text(header) != "markdown"


def read_text_file(root, path):
    target = project_file(root, path)
    with target.open("rb") as source:
        data = source.read(TEXT_LIMIT + 1)
    if len(data) > TEXT_LIMIT:
        raise StateError(f"{target.name} exceeds the 8 MiB text limit")
    if b"\0" in data or target.suffix.lower() in MEDIA:
        raise StateError(f"{target.name} is not a text file")
    try:
        return data.decode("utf-8"), hashlib.sha256(data).hexdigest()
    except UnicodeDecodeError as error:
        raise StateError(f"{target.name} is not UTF-8 text") from error


def save_text_file(root, path, text, revision):
    with _save_lock:
        target = project_file(root, path)
        original, current = read_text_file(root, target)
        if revision != current:
            raise StateError("File changed on disk. Reload before saving.")
        if "\r\n" in original and "\n" not in original.replace("\r\n", ""):
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        data = text.encode("utf-8")
        if len(data) > TEXT_LIMIT or b"\0" in data:
            raise StateError("Save requires text up to 8 MiB without NUL bytes")
        target.write_bytes(data)
        return hashlib.sha256(data).hexdigest()


def media(request):
    try:
        root = request.services.contexts.active_project_root(request.context_id)
        target = project_file(root, request.params.get("path", [""])[0])
        mime = MEDIA.get(target.suffix.lower())
        if not mime:
            return TextResponse("Unsupported media", status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        source = target.open("rb")
    except (OSError, StateError, ValueError) as error:
        return TextResponse(str(error), status=HTTPStatus.NOT_FOUND)

    return StreamResponse(lambda: request.transport.stream_file(source, mime))
