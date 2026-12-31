"""Document rendering, editing, and structured artifact operations."""

from __future__ import annotations

import html
import json
import re
import textwrap
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from electroboy.artifact_types import (
    markdown_document_header,
    strip_document_type_header,
)
from electroboy.document_export import resolve_markdown_image_path
from electroboy.feature_artifacts import (
    artifact_paths_for_run,
    resolve_artifact_path,
)
from electroboy.markdown_rendering import render_markdown
from electroboy.modules.file_viewer import literal_file, read_text_file, save_text_file
from electroboy.modules.html_previews import prepare_html_previews
from electroboy.service.sessions import AgentSessionError
from electroboy.state_store import StateError, StateStore
from electroboy.structured_artifacts import (
    ARTIFACT_DEFAULT_MARKDOWN_PATHS,
    ARTIFACT_TITLES,
    artifact_jsonl_path,
    artifact_markdown_path,
    import_artifact,
    read_artifact_records,
    render_artifact,
)

_STAGE_DOCUMENT_CONFIG = {
    "implementation-plan": {
        "artifact_path": "docs/implementation-plan.md",
        "artifact_title": "Implementation Plan",
    },
    "code": {
        "artifact_path": "docs/implementation-report.md",
        "artifact_title": "Implementation Report",
    },
    "implementation-log": {
        "artifact_path": "docs/implementation-log.md",
        "artifact_title": "Implementation Log",
    },
    "test-plan": {
        "artifact_path": "docs/test-plan.md",
        "artifact_title": "Test Plan",
    },
    "validate": {
        "artifact_path": "docs/validation-report.md",
        "artifact_title": "Validation Report",
    },
}

_DOCUMENT_IMAGE_SRC_RE = re.compile(
    r'(?P<prefix><img\b[^>]*?\bsrc\s*=\s*)(?P<quote>["\'])'
    r"(?P<src>.*?)(?P=quote)",
    re.IGNORECASE,
)

_RICH_MARKDOWN_WRAP_COLUMN = 80
_MARKDOWN_STRUCTURAL_LINE_RE = re.compile(
    r"^(?:#{1,6}\s|>|[-+*]\s|\d+[.)]\s|\||<|\[[^]]+\]:\s)"
)
_MARKDOWN_RULE_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,}|={3,})\s*$")
_MARKDOWN_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def _generic_stage_config(stage: str) -> dict[str, object]:
    try:
        return _STAGE_DOCUMENT_CONFIG[stage]
    except KeyError as error:
        raise AgentSessionError(f"unsupported workflow stage: {stage}") from error


def _markdown_wrap_column(value: object) -> int:
    try:
        column = int(value)
    except (TypeError, ValueError):
        return 0
    if column <= 0:
        return 0
    return max(40, min(column, 200))


def _wrap_markdown_prose(markdown: str, column: int) -> str:
    """Reflow plain Markdown paragraphs without altering structural blocks."""

    column = _markdown_wrap_column(column)
    if not markdown or not column:
        return markdown

    lines = markdown.splitlines()
    output: list[str] = []
    paragraph: list[str] = []
    fence_character = ""
    fence_length = 0
    in_front_matter = bool(lines and lines[0].strip() == "---")

    def flush_paragraph() -> None:
        if not paragraph:
            return
        prose = " ".join(line.strip() for line in paragraph)
        output.extend(
            textwrap.wrap(
                prose,
                width=column,
                break_long_words=False,
                break_on_hyphens=False,
            )
            or [""]
        )
        paragraph.clear()

    for index, line in enumerate(lines):
        stripped = line.strip()
        if in_front_matter:
            output.append(line)
            if index > 0 and stripped in {"---", "..."}:
                in_front_matter = False
            continue

        fence = _MARKDOWN_FENCE_RE.match(line)
        if fence_character:
            output.append(line)
            if (
                stripped.startswith(fence_character * fence_length)
                and not stripped.strip(fence_character).strip()
            ):
                fence_character = ""
                fence_length = 0
            continue
        if fence:
            flush_paragraph()
            marker = fence.group(1)
            fence_character = marker[0]
            fence_length = len(marker)
            output.append(line)
            continue

        structural = bool(
            line[:1].isspace()
            or _MARKDOWN_STRUCTURAL_LINE_RE.match(stripped)
            or _MARKDOWN_RULE_RE.match(stripped)
            or "|" in stripped
            or re.search(r"</?[A-Za-z][^>]*>", stripped)
            or line.endswith(("  ", "\\"))
        )
        if not stripped or structural:
            flush_paragraph()
            output.append(line)
            continue
        paragraph.append(line)

    flush_paragraph()
    wrapped = "\n".join(output)
    if markdown.endswith(("\n", "\r")):
        wrapped += "\n"
    return wrapped


ARTIFACT_EVENT_ROUTE_PATHS = {
    "/artifacts/requirements": "docs/requirements.md",
    "/artifacts/design": "docs/detailed-design.md",
    "/artifacts/design-review": "docs/design-review.md",
    "/artifacts/implementation-plan": "docs/implementation-plan.md",
    "/artifacts/implementation-log": "docs/implementation-log.md",
    "/artifacts/implementation-report": "docs/implementation-report.md",
    "/artifacts/test-plan": "docs/test-plan.md",
    "/artifacts/validation-report": "docs/validation-report.md",
}

STRUCTURED_ARTIFACT_BY_MARKDOWN_PATH = {
    path: artifact
    for artifact, path in ARTIFACT_DEFAULT_MARKDOWN_PATHS.items()
}

ARTIFACT_EDITOR_LIST_FIELDS = {
    "acceptance_criteria",
    "commit_tasks",
    "consequences",
    "dependencies",
    "design_sections",
    "expected_results",
    "exit_criteria",
    "implementation_units",
    "interfaces",
    "out_of_scope",
    "paths",
    "personas",
    "plan_tasks",
    "preconditions",
    "requirements",
    "scope",
    "steps",
    "verification",
}

ARTIFACT_EDITOR_JSON_FIELDS = {"automation", "schema"}


def requirements_document_html(
    project_root: Path | str,
    *,
    embedded: bool = False,
    zoom_percent: int = 100,
) -> tuple[str, HTTPStatus]:
    relative_path = _resolved_artifact_relative_path(
        project_root,
        "docs/requirements.md",
    )
    return markdown_document_html(
        project_root,
        relative_path,
        "Requirements",
        "Requirements document does not exist yet.",
        embedded=embedded,
        zoom_percent=zoom_percent,
    )


def design_document_html(project_root: Path | str) -> tuple[str, HTTPStatus]:
    relative_path = _resolved_artifact_relative_path(
        project_root,
        "docs/detailed-design.md",
    )
    return markdown_document_html(
        project_root,
        relative_path,
        "Design",
        "Design document does not exist yet.",
    )


def design_review_document_html(project_root: Path | str) -> tuple[str, HTTPStatus]:
    relative_path = _resolved_artifact_relative_path(
        project_root,
        "docs/design-review.md",
    )
    return markdown_document_html(
        project_root,
        relative_path,
        "Design Review",
        "Design review document does not exist yet.",
    )


def stage_document_html(
    project_root: Path | str,
    stage: str,
) -> tuple[str, HTTPStatus]:
    config = _generic_stage_config(stage)
    title = str(config["artifact_title"])
    relative_path = _resolved_artifact_relative_path(
        project_root,
        str(config["artifact_path"]),
    )
    return markdown_document_html(
        project_root,
        relative_path,
        title,
        f"{title} document does not exist yet.",
    )


def document_target_html(
    project_root: Path | str,
    relative_path: str,
    *,
    title: str | None = None,
    embedded: bool = False,
    create_missing: bool = False,
    zoom_percent: int = 100,
    asset_context: Mapping[str, str] | None = None,
) -> tuple[str, HTTPStatus]:
    normalized_path = (
        _ensure_document_target(project_root, relative_path)
        if create_missing
        else _document_target_path(project_root, relative_path)[0]
    )
    display_title = title or normalized_path
    return markdown_document_html(
        project_root,
        normalized_path,
        display_title,
        f"{normalized_path} document does not exist yet.",
        embedded=embedded,
        zoom_percent=zoom_percent,
        asset_context=asset_context,
    )


def artifact_editor_html(
    project_root: Path | str,
    artifact: str,
    requested_path: str = "",
    *,
    title: str | None = None,
    create_missing: bool = False,
    context_id: str = "",
    rich_editor: bool = False,
    editor_font_size: int | None = None,
) -> tuple[str, HTTPStatus]:
    """Return a live editor page for a Markdown or structured artifact."""

    project_root = Path(project_root).expanduser().resolve()
    edit_data = _artifact_edit_payload(
        project_root,
        artifact,
        requested_path,
        title=title,
        create_missing=create_missing,
        rich_editor=rich_editor,
        editor_font_size=editor_font_size,
    )
    edit_data["context_id"] = context_id
    page = _artifact_editor_page(edit_data)
    return page, HTTPStatus.OK


def markdown_document_html(
    project_root: Path | str,
    relative_path: str,
    title: str,
    missing_message: str,
    *,
    embedded: bool = False,
    zoom_percent: int = 100,
    asset_context: Mapping[str, str] | None = None,
) -> tuple[str, HTTPStatus]:
    project_root = Path(project_root).expanduser().resolve()
    document_path = project_root / relative_path
    if literal_file(project_root, relative_path):
        text, _ = read_text_file(project_root, relative_path)
        body = '<pre style="white-space:pre-wrap;overflow-wrap:anywhere">' + html.escape(text) + '</pre>'
        status = HTTPStatus.OK
    elif document_path.exists():
        text = document_path.read_text(encoding="utf-8")
        body = prepare_html_previews(render_markdown(text), project_root, document_path)
        body = _rewrite_document_image_sources(
            body,
            relative_path,
            asset_context,
        )
        status = HTTPStatus.OK
    else:
        body = f"<p>{html.escape(missing_message)}</p>"
        status = HTTPStatus.NOT_FOUND
    main_max_width = "none" if embedded else "880px"
    main_margin = "0" if embedded else "0 auto"
    main_padding = "16px" if embedded else "40px 24px 64px"
    article_padding = "18px" if embedded else "28px"
    article_radius = "0" if embedded else "8px"
    article_border = "0" if embedded else "1px solid var(--doc-border)"
    zoom_percent = _clamp_document_zoom(zoom_percent)
    document_font_size = 16 * (zoom_percent / 100)
    preview_script = (
        '<script defer src="/assets/service/js/modules/html-preview.js"></script>'
        if "data-html-preview=" in body else ""
    )
    mermaid_script = _mermaid_script(body)
    document_link_script = _document_link_script(relative_path)
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      color-scheme: var(--theme-color-scheme, dark);
      --doc-bg: var(--theme-bg, #10141f);
      --doc-surface: var(--theme-bg, #10141f);
      --doc-text: var(--theme-text, #e7edf7);
      --doc-heading: var(--theme-text, #ffffff);
      --doc-link: var(--theme-accent, #66d9e8);
      --doc-muted: var(--theme-muted, #aab8cf);
      --doc-border: var(--theme-border, #2a3142);
      --doc-code-bg: var(--theme-panel, #151b29);
      --doc-code-text: var(--theme-text, #e7edf7);
      --doc-table-head: var(--theme-raised, #151b29);
      --doc-accent: var(--theme-accent, #8bd8ca);
      --doc-font-size: {document_font_size:.2f}px;
    }}
    html {{
      background: var(--doc-bg);
    }}
    body {{
      margin: 0;
      background: var(--doc-bg);
      color: var(--doc-text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: var(--doc-font-size);
      line-height: 1.55;
    }}
    main {{
      max-width: {main_max_width};
      margin: {main_margin};
      padding: {main_padding};
    }}
    article {{
      background: var(--doc-surface);
      border: {article_border};
      border-radius: {article_radius};
      color: var(--doc-text);
      padding: {article_padding};
    }}
    article, article :where(p, li, td, dd, strong, em, summary, details, figcaption) {{
      color: var(--doc-text);
    }}
    h1, h2, h3, h4, h5, h6 {{
      color: var(--doc-heading);
      line-height: 1.2;
    }}
    a {{
      color: var(--doc-link);
    }}
    blockquote {{
      margin-left: 0;
      border-left: 4px solid var(--doc-accent);
      color: var(--doc-muted);
      padding-left: 14px;
    }}
    hr {{
      border: 0;
      border-top: 1px solid var(--doc-border);
    }}
    img {{
      max-width: 100%;
      height: auto;
    }}
    table {{
      border-collapse: collapse;
      width: 100%;
    }}
    th, td {{
      border: 1px solid var(--doc-border);
      padding: 8px 10px;
    }}
    th {{
      background: var(--doc-table-head);
      color: var(--doc-heading);
    }}
    pre, code {{
      font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
    }}
    code {{
      color: var(--doc-code-text);
      background: var(--doc-code-bg);
      border-radius: 4px;
      padding: 1px 4px;
    }}
    pre {{
      overflow: auto;
      padding: 12px;
      background: var(--doc-code-bg);
      color: var(--doc-code-text);
      border: 1px solid var(--doc-border);
      border-radius: 6px;
    }}
    pre code {{
      background: transparent;
      border-radius: 0;
      padding: 0;
    }}
    .mermaid {{
      display: flex;
      justify-content: center;
      overflow: auto;
      margin: 16px 0;
      padding: 14px;
      border: 1px solid var(--doc-border);
      border-radius: 6px;
      background: var(--doc-code-bg);
      cursor: zoom-in;
      transition: border-color 120ms ease, background 120ms ease;
    }}
    .mermaid:hover,
    .mermaid:focus-visible {{
      border-color: var(--doc-accent);
      outline: none;
    }}
    .mermaid svg {{
      max-width: 100%;
      height: auto;
    }}
  </style>
  {mermaid_script}
  {preview_script}
</head>
<body>
  <main>
    <article>
      {body}
    </article>
  </main>
  {document_link_script}
</body>
</html>
"""
    return page, status


def _clamp_document_zoom(value: int) -> int:
    stepped = int(((value + 5) // 10) * 10)
    return max(10, stepped)


def _document_zoom_from_params(params: dict[str, list[str]]) -> int:
    raw = params.get("zoom", ["100"])[0]
    try:
        return _clamp_document_zoom(int(raw))
    except (TypeError, ValueError):
        return 100


def _clamp_artifact_editor_font_size(value: object) -> int:
    try:
        requested = int(value) if value is not None else 16
    except (TypeError, ValueError):
        requested = 16
    return max(1, requested)


def _artifact_editor_font_size_from_params(params: dict[str, list[str]]) -> int:
    raw_font_size = (params.get("font_size") or [""])[0]
    if raw_font_size:
        return _clamp_artifact_editor_font_size(raw_font_size)
    raw_zoom = (params.get("document_zoom") or params.get("zoom") or [""])[0]
    try:
        zoom = _clamp_document_zoom(int(raw_zoom))
    except (TypeError, ValueError):
        zoom = 100
    return _clamp_artifact_editor_font_size(round(16 * (zoom / 100)))


def _normalize_document_target_path(target_path: str) -> str:
    raw = target_path.strip().replace("\\", "/")
    if not raw:
        raise StateError("document path is required")
    path = Path(raw).expanduser()
    return path.as_posix()


def _ensure_document_target(project_root: Path | str, relative_path: str) -> str:
    normalized_path, document_path = _document_target_path(project_root, relative_path)
    if document_path.exists() and literal_file(project_root, relative_path):
        return normalized_path
    if not document_path.exists():
        document_path.parent.mkdir(parents=True, exist_ok=True)
        document_path.write_text(
            _document_starter_markdown(normalized_path),
            encoding="utf-8",
        )
    if not document_path.is_file():
        raise StateError("document path must refer to a file")
    if not document_path.read_text(encoding="utf-8").strip():
        document_path.write_text(
            _document_starter_markdown(normalized_path),
            encoding="utf-8",
        )
    return normalized_path


def _document_starter_markdown(relative_path: str) -> str:
    title = _document_starter_title(relative_path)
    return f"{markdown_document_header()}# {title}\n\n## Overview\n\n## Notes\n"


def _document_starter_title(relative_path: str) -> str:
    stem = Path(relative_path).stem.strip()
    if not stem:
        return "Document"
    if stem.lower() == "readme":
        return "README"
    if stem.lower() == "api":
        return "API"
    return stem.replace("-", " ").replace("_", " ").title()


def _artifact_edit_payload(
    project_root: Path,
    artifact: str,
    requested_path: str,
    *,
    title: str | None = None,
    create_missing: bool = False,
    rich_editor: bool = False,
    editor_font_size: int | None = None,
) -> dict[str, object]:
    artifact = artifact.strip()
    editor_font_size = _clamp_artifact_editor_font_size(editor_font_size)
    structured_artifact, markdown_path = _structured_artifact_for_edit_request(
        project_root,
        artifact,
        requested_path,
    )
    if structured_artifact:
        records, jsonl_path = _ensure_structured_edit_records(
            project_root,
            structured_artifact,
            markdown_path,
        )
        return {
            "mode": "structured",
            "artifact": artifact,
            "artifact_name": structured_artifact,
            "path": requested_path,
            "title": title or ARTIFACT_TITLES[structured_artifact],
            "markdown_path": markdown_path,
            "jsonl_path": jsonl_path,
            "records": records,
            "list_fields": sorted(ARTIFACT_EDITOR_LIST_FIELDS),
            "json_fields": sorted(ARTIFACT_EDITOR_JSON_FIELDS),
            "editor_font_size": editor_font_size,
        }

    if artifact == "document":
        markdown_path = (
            _ensure_document_target(project_root, requested_path)
            if create_missing
            else _document_target_path(project_root, requested_path)[0]
        )
        document_path = _document_target_path(project_root, markdown_path)[1]
    else:
        document_path = _artifact_event_document_path(
            project_root,
            artifact,
            requested_path,
        )
        markdown_path = document_path.relative_to(project_root).as_posix()
    if not document_path.exists():
        if artifact == "document" and not create_missing:
            raise StateError(f"document does not exist: {markdown_path}")
        document_path.parent.mkdir(parents=True, exist_ok=True)
        document_path.write_text(
            _document_starter_markdown(markdown_path),
            encoding="utf-8",
        )
    if artifact == "document" and literal_file(project_root, requested_path):
        text, revision = read_text_file(project_root, document_path)
        return {
            "mode": "markdown", "artifact": artifact, "path": requested_path,
            "title": title or markdown_path, "markdown_path": markdown_path,
            "markdown": text, "revision": revision, "rich_editor": False,
            "wrap_column": 0, "editor_font_size": editor_font_size,
        }
    markdown_text = document_path.read_text(encoding="utf-8")
    if artifact == "document":
        markdown_text = strip_document_type_header(markdown_text)
    return {
        "mode": "markdown",
        "artifact": artifact,
        "path": requested_path,
        "title": title or markdown_path,
        "markdown_path": markdown_path,
        "markdown": markdown_text,
        "rich_editor": bool(rich_editor and artifact == "document"),
        "wrap_column": (
            _RICH_MARKDOWN_WRAP_COLUMN if rich_editor and artifact == "document" else 0
        ),
        "editor_font_size": editor_font_size,
    }


def _structured_artifact_for_edit_request(
    project_root: Path,
    artifact: str,
    requested_path: str,
) -> tuple[str | None, str]:
    if artifact == "requirements":
        structured_artifact = "requirements"
        return structured_artifact, artifact_markdown_path(project_root, structured_artifact)
    if artifact == "route":
        default_path = ARTIFACT_EVENT_ROUTE_PATHS.get(requested_path, "")
        structured_artifact = STRUCTURED_ARTIFACT_BY_MARKDOWN_PATH.get(default_path)
        if structured_artifact:
            return (
                structured_artifact,
                _resolved_artifact_relative_path(project_root, default_path),
            )
        return None, default_path
    if artifact == "document" and requested_path:
        try:
            markdown_path = _document_target_path(project_root, requested_path)[0]
        except StateError:
            return None, ""
        for structured_artifact in ARTIFACT_DEFAULT_MARKDOWN_PATHS:
            if markdown_path == artifact_markdown_path(project_root, structured_artifact):
                return structured_artifact, markdown_path
    return None, ""


def _ensure_structured_edit_records(
    project_root: Path,
    artifact: str,
    markdown_path: str,
) -> tuple[list[dict[str, object]], str]:
    jsonl_path = artifact_jsonl_path(project_root, artifact, markdown_path)
    jsonl_file = _safe_project_document_path(project_root, jsonl_path)
    if jsonl_file.exists():
        return read_artifact_records(project_root, jsonl_path), jsonl_path

    markdown_file = _safe_project_document_path(project_root, markdown_path)
    if markdown_file.exists():
        import_artifact(
            project_root,
            artifact,
            markdown_path=markdown_path,
            jsonl_path=jsonl_path,
        )
        return read_artifact_records(project_root, jsonl_path), jsonl_path

    records = [
        {
            "schema_version": 1,
            "artifact_type": artifact,
            "record_type": "document",
            "id": _artifact_document_record_id(artifact),
            "order": 0,
            "title": ARTIFACT_TITLES[artifact],
            "body": "",
            "status": "draft",
        }
    ]
    _write_artifact_records(project_root, jsonl_path, records, artifact)
    render_artifact(
        project_root,
        artifact,
        jsonl_path=jsonl_path,
        markdown_path=markdown_path,
    )
    return records, jsonl_path


def _artifact_document_record_id(artifact: str) -> str:
    return {
        "requirements": "REQ-DOC",
        "design": "DES-DOC",
        "implementation-plan": "PLAN-DOC",
        "test-plan": "TEST-DOC",
    }.get(artifact, "DOC")


def _safe_project_document_path(project_root: Path, relative_path: str) -> Path:
    path = Path(relative_path)
    if path.is_absolute():
        raise StateError("document path must be relative")
    resolved = (project_root / path).resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as error:
        raise StateError("document path cannot escape the project") from error
    return resolved


def _write_artifact_records(
    project_root: Path,
    jsonl_path: str,
    records: list[dict[str, object]],
    artifact: str,
) -> None:
    if not records:
        raise StateError("artifact must contain at least one record")
    normalized_records: list[dict[str, object]] = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise StateError(f"record {index + 1} must be an object")
        normalized = dict(record)
        normalized.setdefault("schema_version", 1)
        normalized.setdefault("artifact_type", artifact)
        normalized.setdefault("record_type", "section")
        normalized_records.append(normalized)
    output_path = _safe_project_document_path(project_root, jsonl_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "\n".join(json.dumps(record, sort_keys=True) for record in normalized_records)
        + "\n",
        encoding="utf-8",
    )


def save_artifact_edit(
    project_root: Path | str,
    artifact: str,
    requested_path: str,
    payload: dict[str, object],
) -> dict[str, object]:
    project_root = Path(project_root).expanduser().resolve()
    artifact = artifact.strip()
    mode = str(payload.get("mode") or "")
    structured_artifact, markdown_path = _structured_artifact_for_edit_request(
        project_root,
        artifact,
        requested_path,
    )
    if structured_artifact:
        records = payload.get("records")
        if not isinstance(records, list):
            raise StateError("records must be a list")
        jsonl_path = artifact_jsonl_path(project_root, structured_artifact, markdown_path)
        _write_artifact_records(
            project_root,
            jsonl_path,
            records,
            structured_artifact,
        )
        result = render_artifact(
            project_root,
            structured_artifact,
            jsonl_path=jsonl_path,
            markdown_path=markdown_path,
        )
        return {
            "status": "saved",
            "mode": "structured",
            "artifact": structured_artifact,
            "markdown_path": result.markdown_path,
            "jsonl_path": result.jsonl_path,
            "record_count": result.record_count,
        }

    if mode != "markdown":
        raise StateError("artifact is not backed by a structured JSONL document")
    markdown = str(payload.get("markdown") or "")
    if artifact == "document" and (
        payload.get("revision") or literal_file(project_root, requested_path)
    ):
        revision = save_text_file(project_root, requested_path, markdown, payload.get("revision"))
        return {
            "status": "saved", "mode": "markdown",
            "markdown_path": requested_path, "revision": revision,
        }
    wrap_column = _markdown_wrap_column(payload.get("wrap_column"))
    if wrap_column:
        markdown = _wrap_markdown_prose(markdown, wrap_column)
    if artifact == "document":
        markdown = f"{markdown_document_header()}{strip_document_type_header(markdown)}"
    document_path = _artifact_event_document_path(
        project_root,
        artifact,
        requested_path,
    )
    if artifact == "document" and not document_path.is_file():
        raise StateError("document no longer exists")
    document_path.parent.mkdir(parents=True, exist_ok=True)
    document_path.write_text(markdown, encoding="utf-8")
    saved_path = _document_target_path(project_root, str(document_path))[0]
    return {
        "status": "saved",
        "mode": "markdown",
        "markdown_path": saved_path,
    }


def _artifact_editor_page(edit_data: dict[str, object]) -> str:
    data_json = json.dumps(edit_data).replace("</", "<\\/")
    title = html.escape(str(edit_data.get("title") or "Artifact Editor"))
    editor_font_size = _clamp_artifact_editor_font_size(
        edit_data.get("editor_font_size")
    )
    rich_editor_script = (
        _rich_markdown_editor_script() if edit_data.get("rich_editor") else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} Editor</title>
  <link rel="stylesheet" href="/assets/service/css/selects.css">
  <style>
    :root {{
      color-scheme: var(--theme-color-scheme, dark);
      --bg: var(--theme-bg, #10141f);
      --panel: var(--theme-panel, #151b29);
      --panel-soft: var(--theme-panel, #1d2638);
      --text: var(--theme-text, #e7edf7);
      --muted: var(--theme-muted, #aab8cf);
      --border: var(--theme-border, #2a3142);
      --accent: var(--theme-accent, #66d9e8);
      --accent-strong: var(--theme-accent, #1f6f8b);
      --dirty: var(--theme-warning, #ffd43b);
      --ok: var(--theme-success, #8ce99a);
      --error: var(--theme-error, #ff8787);
      --editor-font-size: {editor_font_size}px;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont,
        "Segoe UI", sans-serif;
      font-size: 14px;
    }}

    * {{
      box-sizing: border-box;
    }}

    html,
    body {{
      height: 100%;
      margin: 0;
      background: var(--bg);
      color: var(--text);
    }}

    body {{
      overflow: auto;
    }}

    body.markdown-mode {{
      overflow: hidden;
    }}

    main {{
      display: grid;
      gap: 14px;
      max-width: 1040px;
      margin: 0 auto;
      padding: 16px;
    }}

    body.markdown-mode main {{
      display: flex;
      flex-direction: column;
      gap: 0;
      width: 100%;
      height: 100%;
      max-width: none;
      margin: 0;
      padding: 0;
    }}

    .editor-header,
    .record-editor,
    .markdown-editor {{
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--panel);
    }}

    .editor-header {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 12px;
      align-items: center;
      padding: 12px;
    }}

    .editor-title {{
      min-width: 0;
    }}

    .editor-title h1 {{
      margin: 0;
      font-size: 17px;
      line-height: 1.25;
    }}

    .editor-meta {{
      margin-top: 4px;
      color: var(--muted);
      font-size: 12px;
    }}

    .editor-actions {{
      display: flex;
      gap: 8px;
      align-items: center;
      flex-wrap: wrap;
    }}

    button,
    .editor-actions select {{
      min-height: 34px;
      border: 1px solid var(--theme-border, #364156);
      border-radius: 6px;
      background: var(--panel-soft);
      color: var(--text);
      cursor: pointer;
      font: inherit;
      font-weight: 650;
      padding: 0 12px;
    }}

    .editor-actions select {{
      min-width: 130px;
      cursor: pointer;
      font-weight: 500;
    }}

    button.primary {{
      border-color: var(--accent-strong);
      background: var(--accent-strong);
      color: var(--theme-on-accent, #ffffff);
    }}

    button:disabled {{
      cursor: not-allowed;
      opacity: 0.55;
    }}

    .status {{
      color: var(--muted);
      min-height: 20px;
      font-size: 13px;
    }}

    .status.dirty {{
      color: var(--dirty);
    }}

    .status.saved {{
      color: var(--ok);
    }}

    .status.error {{
      color: var(--error);
    }}

    body.markdown-mode .editor-header {{
      flex: none;
      border-width: 0 0 1px;
      border-radius: 0;
    }}

    body.markdown-mode .status {{
      position: fixed;
      right: 10px;
      bottom: 10px;
      z-index: 2;
      min-height: 0;
      border-radius: 999px;
      background: color-mix(in srgb, var(--theme-bg, #0f1420) 90%, transparent);
      color: var(--muted);
      padding: 4px 10px;
      box-shadow: 0 8px 22px rgba(0, 0, 0, 0.22);
      pointer-events: none;
    }}

    body.markdown-mode .status:empty {{
      display: none;
    }}

    body.markdown-mode .status.error {{
      color: var(--error);
    }}

    .records {{
      display: grid;
      gap: 10px;
    }}

    body.markdown-mode .records {{
      display: block;
      flex: 1 1 auto;
      min-height: 0;
    }}

    details.record-editor > summary {{
      cursor: pointer;
      padding: 12px;
      color: var(--text);
      font-weight: 650;
    }}

    .record-summary {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 10px;
      align-items: center;
    }}

    .record-summary-text {{
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .record-summary-kind {{
      color: var(--muted);
      font-size: 12px;
      font-weight: 500;
    }}

    .record-body {{
      display: grid;
      gap: 12px;
      border-top: 1px solid var(--border);
      padding: 12px;
    }}

    .record-actions {{
      display: flex;
      gap: 8px;
      justify-content: flex-end;
    }}

    .field-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 10px;
    }}

    label {{
      display: grid;
      gap: 5px;
      min-width: 0;
      color: var(--muted);
      font-size: 12px;
      font-weight: 650;
      text-transform: uppercase;
    }}

    input,
    select,
    textarea {{
      width: 100%;
      border: 1px solid var(--theme-border, #364156);
      border-radius: 6px;
      background: var(--theme-bg, #0f1420);
      color: var(--text);
      font: inherit;
      font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
      line-height: 1.45;
      padding: 8px;
      text-transform: none;
    }}

    textarea {{
      min-height: 92px;
      resize: vertical;
    }}

    textarea.body-field {{
      min-height: 180px;
      font-size: var(--editor-font-size);
    }}

    .generated-fields {{
      border: 1px dashed var(--theme-border, #364156);
      border-radius: 7px;
      background: var(--theme-bg, #101725);
      color: var(--muted);
    }}

    .generated-fields > summary {{
      cursor: pointer;
      padding: 8px 10px;
      font-size: 12px;
      font-weight: 650;
      text-transform: uppercase;
    }}

    .generated-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 8px;
      padding: 0 10px 10px;
    }}

    .generated-field {{
      display: grid;
      gap: 3px;
      min-width: 0;
      font-size: 12px;
    }}

    .generated-field code {{
      overflow: hidden;
      border-radius: 4px;
      background: var(--theme-bg, #0f1420);
      color: var(--text);
      padding: 4px 6px;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}

    .markdown-editor {{
      display: grid;
      gap: 10px;
      padding: 12px;
    }}

    body.markdown-mode .markdown-editor {{
      display: block;
      height: 100%;
      border: 0;
      border-radius: 0;
      background: transparent;
      padding: 0;
    }}

    .markdown-editor textarea {{
      min-height: 62vh;
    }}

    body.markdown-mode .markdown-editor textarea {{
      display: block;
      width: 100%;
      height: 100%;
      min-height: 100%;
      border: 0;
      border-radius: 0;
      font-size: var(--editor-font-size);
      resize: none;
      padding: 14px 16px 36px;
    }}

    body.rich-markdown-mode .markdown-editor {{
      display: grid;
      grid-template-rows: auto minmax(0, 1fr);
      min-height: 100%;
    }}

    body.rich-markdown-mode .markdown-editor.source-mode {{
      display: block;
    }}

    .rich-toolbar[hidden],
    .rich-editor-surface[hidden] {{
      display: none;
    }}

    .rich-toolbar {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
      border-bottom: 1px solid var(--border);
      background: var(--theme-bg, #121827);
      padding: 8px;
    }}

    .rich-toolbar select,
    .rich-toolbar button {{
      min-height: 30px;
      border: 1px solid var(--theme-border, #354058);
      border-radius: 5px;
      background: var(--theme-panel, #171f31);
      color: var(--text);
      font-size: 12px;
      padding: 0 9px;
    }}

    .rich-toolbar button {{
      min-width: 32px;
    }}

    .rich-toolbar button.active {{
      border-color: var(--accent);
      color: var(--theme-text, #ffffff);
      background: var(--theme-raised, #1f3b4b);
    }}

    .rich-editor-surface {{
      min-height: 0;
      overflow: auto;
      background: var(--theme-bg, #0f1420);
    }}

    .rich-editor-surface .tiptap {{
      min-height: 100%;
      font-size: var(--editor-font-size);
      outline: none;
      padding: 16px 18px 40px;
    }}

    .rich-editor-surface .tiptap > :first-child {{
      margin-top: 0;
    }}

    .rich-editor-surface .tiptap h1,
    .rich-editor-surface .tiptap h2,
    .rich-editor-surface .tiptap h3 {{
      color: var(--theme-text, #ffffff);
      line-height: 1.2;
    }}

    .rich-editor-surface .tiptap h1 {{
      font-size: calc(var(--editor-font-size) * 2);
    }}

    .rich-editor-surface .tiptap h2 {{
      font-size: calc(var(--editor-font-size) * 1.5);
    }}

    .rich-editor-surface .tiptap h3 {{
      font-size: calc(var(--editor-font-size) * 1.25);
    }}

    .rich-editor-surface .tiptap table {{
      border-collapse: collapse;
      width: 100%;
    }}

    .rich-editor-surface .tiptap th,
    .rich-editor-surface .tiptap td {{
      border: 1px solid var(--border);
      padding: 6px 8px;
      vertical-align: top;
    }}

    .rich-editor-surface .tiptap th {{
      background: var(--theme-panel, #151b29);
    }}

    body.rich-markdown-mode .markdown-editor textarea.rich-source-fallback[hidden] {{
      display: none;
    }}

    .markdown-editor.rich-fallback {{
      grid-template-rows: auto minmax(0, 1fr);
    }}
  </style>
</head>
<body class="pane-service-page">
  <main>
    <header class="editor-header">
      <div class="editor-title">
        <h1>{title}</h1>
        <div id="editorMeta" class="editor-meta"></div>
      </div>
      <div class="editor-actions">
        <select id="recordType" aria-label="Record type to add">
          <option value="section">Section</option>
          <option value="requirement">Requirement</option>
          <option value="decision">Decision</option>
          <option value="interface">Interface</option>
          <option value="unit">Implementation unit</option>
          <option value="suite">Test suite</option>
          <option value="test">Test case</option>
        </select>
        <button id="addRecord" type="button">Add record</button>
        <button id="toggleMarkdownMode" type="button" hidden disabled>Markdown</button>
        <button id="saveArtifact" class="primary" type="button" disabled>Save</button>
      </div>
    </header>
    <div id="status" class="status"></div>
    <section id="records" class="records"></section>
  </main>
  <script src="/assets/service/js/core/select-menu.js"></script>
  <script>
    const EDIT_DATA = {data_json};
    const LIST_FIELDS = new Set(EDIT_DATA.list_fields || []);
    const JSON_FIELDS = new Set(EDIT_DATA.json_fields || []);
    const RICH_EDITOR_ENABLED = Boolean(EDIT_DATA.rich_editor);
    const MIN_EDITOR_FONT_SIZE = 1;
    const CORE_FIELDS = new Set([
      "schema_version",
      "artifact_type",
      "record_type",
      "id",
      "unit_id",
      "title",
      "order",
      "status",
      "phase",
      "sequence",
      "body",
    ]);
    const recordsRoot = document.getElementById("records");
    const recordType = document.getElementById("recordType");
    const addRecord = document.getElementById("addRecord");
    const saveArtifact = document.getElementById("saveArtifact");
    const toggleMarkdownMode = document.getElementById("toggleMarkdownMode");
    const statusLine = document.getElementById("status");
    const editorMeta = document.getElementById("editorMeta");
    let records = Array.isArray(EDIT_DATA.records)
      ? EDIT_DATA.records.map((record) => ({{ ...record }}))
      : [];
    let saveInFlight = false;
    let dirty = false;
    let markdownTextarea = null;
    let richMarkdownEditor = null;
    let richToolbar = null;
    let richEditorLoading = false;
    let markdownSourceMode = false;
    let editorFontSize = clampEditorFontSize(EDIT_DATA.editor_font_size || 16);

    const GENERATED_FIELDS = new Set([
      "schema_version",
      "artifact_type",
      "id",
      "unit_id",
      "order",
      "heading_level",
      "parent_id",
      "updated_at",
    ]);

    const COMMON_FIELDS = ["record_type", "title", "status", "body"];
    const RECORD_FIELDS = {{
      document: ["title", "summary", "scope", "out_of_scope", "personas", "status", "body"],
      section: ["title", "status", "body", "requirements", "tags", "links"],
      requirement: [
        "title",
        "statement",
        "body",
        "rationale",
        "priority",
        "acceptance_criteria",
        "verification",
        "dependencies",
        "status",
      ],
      decision: [
        "title",
        "context",
        "decision",
        "body",
        "consequences",
        "requirements",
        "status",
      ],
      interface: [
        "title",
        "kind",
        "producer",
        "consumer",
        "body",
        "schema",
        "requirements",
        "status",
      ],
      unit: [
        "title",
        "phase",
        "sequence",
        "body",
        "scope",
        "commit_tasks",
        "paths",
        "requirements",
        "design_sections",
        "dependencies",
        "exit_criteria",
        "status",
      ],
      suite: ["title", "body", "scope", "requirements", "status"],
      test: [
        "title",
        "level",
        "suite",
        "body",
        "requirements",
        "design_sections",
        "implementation_units",
        "preconditions",
        "steps",
        "expected_results",
        "automation",
        "status",
      ],
    }};

    function contextUrl(path) {{
      const contextId = EDIT_DATA.context_id || "";
      if (!contextId) {{
        return path;
      }}
      const separator = path.includes("?") ? "&" : "?";
      return `${{path}}${{separator}}context_id=${{encodeURIComponent(contextId)}}`;
    }}

    function setStatus(message, error = false) {{
      statusLine.textContent = message || "";
      statusLine.classList.toggle("error", Boolean(error));
      statusLine.classList.toggle("dirty", !error && dirty);
      statusLine.classList.toggle("saved", !error && !dirty && Boolean(message));
    }}

    function setDirty(nextDirty = true) {{
      dirty = Boolean(nextDirty);
      saveArtifact.disabled = saveInFlight || !dirty;
      if (dirty) {{
        setStatus("unsaved changes");
      }}
    }}

    function markDirty() {{
      setDirty(true);
    }}

    function clampEditorFontSize(value) {{
      const requested = Number(value);
      if (!Number.isFinite(requested)) {{
        return 16;
      }}
      return Math.max(MIN_EDITOR_FONT_SIZE, Math.round(requested));
    }}

    function applyEditorFontSize(value = editorFontSize) {{
      editorFontSize = clampEditorFontSize(value);
      document.documentElement.style.setProperty(
        "--editor-font-size",
        `${{editorFontSize}}px`,
      );
    }}

    function displayId(record) {{
      return record.id || record.unit_id || "";
    }}

    function recordSummary(record, index) {{
      const id = displayId(record);
      const title = record.title || "Untitled";
      const type = record.record_type || "section";
      return `${{id ? `${{id}}. ` : ""}}${{title}} · ${{type}} #${{index + 1}}`;
    }}

    function stringValue(value) {{
      if (value === undefined || value === null) {{
        return "";
      }}
      return String(value);
    }}

    function arrayValue(value) {{
      if (Array.isArray(value)) {{
        return value.join("\\n");
      }}
      return stringValue(value);
    }}

    function jsonValue(value) {{
      if (value === undefined || value === null || value === "") {{
        return "";
      }}
      if (typeof value === "string") {{
        return value;
      }}
      return JSON.stringify(value, null, 2);
    }}

    function recordKind(record) {{
      return String(record.record_type || "section");
    }}

    function generatedFieldEntries(record) {{
      return Object.entries(record)
        .filter(([field]) => GENERATED_FIELDS.has(field))
        .filter(([, value]) => value !== undefined && value !== null && value !== "");
    }}

    function editableFieldsForRecord(record) {{
      const fields = new Set(RECORD_FIELDS[recordKind(record)] || COMMON_FIELDS);
      fields.add("record_type");
      for (const field of Object.keys(record)) {{
        if (!GENERATED_FIELDS.has(field)) {{
          fields.add(field);
        }}
      }}
      return Array.from(fields);
    }}

    function fieldInputOptions(field) {{
      if (field === "record_type") {{
        return {{
          kind: "select",
          values: ["document", "section", "requirement", "decision", "interface", "unit", "suite", "test"],
        }};
      }}
      if (field === "status") {{
        return {{
          kind: "select",
          values: ["draft", "approved", "changed", "deprecated", "deferred"],
        }};
      }}
      if (field === "priority") {{
        return {{ kind: "select", values: ["", "must", "should", "could", "deferred"] }};
      }}
      if (["order", "phase", "sequence"].includes(field)) {{
        return {{ numeric: true }};
      }}
      if (field === "body" || LIST_FIELDS.has(field) || JSON_FIELDS.has(field)) {{
        return {{
          kind: "textarea",
          list: LIST_FIELDS.has(field),
          json: JSON_FIELDS.has(field),
        }};
      }}
      return {{}};
    }}

    function fieldLabel(field) {{
      if (field === "record_type") {{
        return "Type";
      }}
      return field.replace(/_/g, " ");
    }}

    function appendInput(container, record, field, label, options = {{}}) {{
      const wrapper = document.createElement("label");
      wrapper.textContent = label;
      let input;
      if (options.kind === "select") {{
        input = document.createElement("select");
        for (const optionValue of options.values || []) {{
          const option = document.createElement("option");
          option.value = optionValue;
          option.textContent = optionValue || "none";
          input.append(option);
        }}
        input.value = stringValue(record[field]);
      }} else if (options.kind === "textarea") {{
        input = document.createElement("textarea");
        input.value = options.list
          ? arrayValue(record[field])
          : options.json
          ? jsonValue(record[field])
          : stringValue(record[field]);
      }} else {{
        input = document.createElement("input");
        input.type = options.numeric ? "number" : "text";
        input.value = stringValue(record[field]);
      }}
      input.dataset.field = field;
      if (options.list) {{
        input.dataset.list = "1";
      }}
      if (options.json) {{
        input.dataset.json = "1";
      }}
      if (options.numeric) {{
        input.dataset.numeric = "1";
      }}
      if (field === "body") {{
        input.classList.add("body-field");
        input.placeholder = "Markdown text, tables, code fences, and Mermaid diagrams";
      }}
      input.addEventListener("input", markDirty);
      input.addEventListener("change", markDirty);
      wrapper.append(input);
      container.append(wrapper);
      return input;
    }}

    function renderStructuredEditor() {{
      document.body.classList.remove("markdown-mode", "rich-markdown-mode");
      if (richMarkdownEditor) {{
        richMarkdownEditor.destroy();
        richMarkdownEditor = null;
      }}
      markdownTextarea = null;
      richToolbar = null;
      editorMeta.textContent = `${{EDIT_DATA.markdown_path}} · source ${{EDIT_DATA.jsonl_path}}`;
      addRecord.hidden = false;
      recordType.hidden = false;
      recordsRoot.replaceChildren();
      for (const [index, record] of records.entries()) {{
        const details = document.createElement("details");
        details.className = "record-editor";
        details.open = index === 0 || dirty;
        details.dataset.index = String(index);

        const summary = document.createElement("summary");
        const summaryInner = document.createElement("span");
        summaryInner.className = "record-summary";
        const summaryText = document.createElement("span");
        summaryText.className = "record-summary-text";
        summaryText.textContent = recordSummary(record, index);
        const summaryKind = document.createElement("span");
        summaryKind.className = "record-summary-kind";
        summaryKind.textContent = recordKind(record);
        summaryInner.append(summaryText, summaryKind);
        summary.append(summaryInner);
        details.append(summary);

        const body = document.createElement("div");
        body.className = "record-body";
        const grid = document.createElement("div");
        grid.className = "field-grid";
        for (const field of editableFieldsForRecord(record)) {{
          if (field === "body") {{
            continue;
          }}
          appendInput(grid, record, field, fieldLabel(field), fieldInputOptions(field));
        }}
        body.append(grid);
        if (editableFieldsForRecord(record).includes("body")) {{
          appendInput(body, record, "body", "Markdown body", fieldInputOptions("body"));
        }}

        const generatedEntries = generatedFieldEntries(record);
        if (generatedEntries.length > 0) {{
          const generated = document.createElement("details");
          generated.className = "generated-fields";
          const generatedSummary = document.createElement("summary");
          generatedSummary.textContent = "Generated fields";
          generated.append(generatedSummary);
          const generatedGrid = document.createElement("div");
          generatedGrid.className = "generated-grid";
          for (const [field, value] of generatedEntries) {{
            const wrapper = document.createElement("div");
            wrapper.className = "generated-field";
            const name = document.createElement("span");
            name.textContent = field.replace(/_/g, " ");
            const code = document.createElement("code");
            code.textContent = Array.isArray(value) || typeof value === "object"
              ? JSON.stringify(value)
              : String(value);
            wrapper.append(name, code);
            generatedGrid.append(wrapper);
          }}
          generated.append(generatedGrid);
          body.append(generated);
        }}

        const actions = document.createElement("div");
        actions.className = "record-actions";
        const duplicate = document.createElement("button");
        duplicate.type = "button";
        duplicate.textContent = "Duplicate";
        duplicate.addEventListener("click", () => duplicateRecord(index));
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Delete";
        remove.disabled = records.length <= 1;
        remove.addEventListener("click", () => deleteRecord(index));
        actions.append(duplicate, remove);
        body.append(actions);

        details.append(body);
        recordsRoot.append(details);
      }}
    }}

    function markdownValue() {{
      return markdownTextarea ? markdownTextarea.value : "";
    }}

    function setMarkdownValue(value) {{
      const nextValue = String(value || "");
      if (markdownTextarea) {{
        markdownTextarea.value = nextValue;
      }}
      if (
        !markdownSourceMode && richMarkdownEditor &&
        richMarkdownEditor.commands &&
        typeof richMarkdownEditor.commands.setContent === "function"
      ) {{
        richMarkdownEditor.commands.setContent(nextValue, {{ contentType: "markdown" }});
      }}
    }}

    function appendMarkdownSnippet(snippet) {{
      const prefix = markdownValue().replace(/\\s*$/, "");
      const nextValue = `${{prefix}}${{prefix ? "\\n\\n" : ""}}${{snippet}}\\n`;
      setMarkdownValue(nextValue);
      markDirty();
    }}

    {rich_editor_script}

    function renderMarkdownEditor() {{
      document.body.classList.add("markdown-mode");
      document.body.classList.toggle("rich-markdown-mode", RICH_EDITOR_ENABLED);
      if (richMarkdownEditor) {{
        richMarkdownEditor.destroy();
        richMarkdownEditor = null;
      }}
      editorMeta.textContent = EDIT_DATA.markdown_path || "";
      addRecord.hidden = true;
      recordType.hidden = true;
      recordsRoot.replaceChildren();
      const wrapper = document.createElement("section");
      wrapper.className = "markdown-editor";
      if (RICH_EDITOR_ENABLED) {{
        wrapper.classList.add("rich-markdown-editor", "rich-fallback");
        toggleMarkdownMode.hidden = false;
      }}
      const textarea = document.createElement("textarea");
      textarea.id = "markdownSource";
      textarea.className = RICH_EDITOR_ENABLED ? "rich-source-fallback" : "";
      textarea.setAttribute("aria-label", EDIT_DATA.markdown_path || "Markdown");
      textarea.spellcheck = true;
      textarea.value = EDIT_DATA.markdown || "";
      textarea.addEventListener("input", markDirty);
      textarea.addEventListener("change", markDirty);
      markdownTextarea = textarea;
      if (RICH_EDITOR_ENABLED) {{
        wrapper.append(createRichToolbar());
        const surface = document.createElement("div");
        surface.className = "rich-editor-surface";
        surface.setAttribute("aria-label", EDIT_DATA.markdown_path || "Markdown");
        wrapper.append(surface, textarea);
        recordsRoot.append(wrapper);
        initializeRichMarkdownEditor(wrapper, surface);
      }} else {{
        wrapper.append(textarea);
        recordsRoot.append(wrapper);
      }}
    }}

    function splitLines(value) {{
      return String(value || "")
        .split(/\\r?\\n/)
        .map((line) => line.trim())
        .filter(Boolean);
    }}

    function parseInputValue(input) {{
      if (input.dataset.list === "1") {{
        return splitLines(input.value);
      }}
      if (input.dataset.json === "1") {{
        const raw = input.value.trim();
        if (!raw) {{
          return {{}};
        }}
        return JSON.parse(raw);
      }}
      if (input.dataset.numeric === "1") {{
        if (!input.value.trim()) {{
          return undefined;
        }}
        return Number(input.value);
      }}
      return input.value;
    }}

    function collectStructuredRecords() {{
      const collected = [];
      for (const details of recordsRoot.querySelectorAll(".record-editor")) {{
        const original = records[Number(details.dataset.index || "0")] || {{}};
        const record = {{ ...original }};
        record.schema_version = original.schema_version || 1;
        record.artifact_type = original.artifact_type || EDIT_DATA.artifact_name;
        for (const input of details.querySelectorAll("[data-field]")) {{
          const field = input.dataset.field;
          const value = parseInputValue(input);
          if (value === undefined || value === "" || (Array.isArray(value) && value.length === 0)) {{
            continue;
          }}
          if (JSON_FIELDS.has(field) && Object.keys(value).length === 0) {{
            continue;
          }}
          record[field] = value;
        }}
        collected.push(record);
      }}
      return collected;
    }}

    function collectMarkdownDocument() {{
      return markdownValue();
    }}

    function nextGeneratedId(type) {{
      const existing = new Set(records.map((record) => displayId(record)).filter(Boolean));
      const prefixByType = {{
        document: "DOC",
        section: `${{String(EDIT_DATA.artifact_name || "doc").toUpperCase().replace(/[^A-Z0-9]+/g, "")}}SEC`,
        requirement: "REQ",
        decision: "DEC",
        interface: "IFACE",
        unit: "PH1-C",
        suite: "TS",
        test: "TEST",
      }};
      const prefix = prefixByType[type] || "REC";
      for (let index = 1; index < 10000; index += 1) {{
        const candidate = type === "unit"
          ? `${{prefix}}${{index}}`
          : `${{prefix}}-${{String(index).padStart(3, "0")}}`;
        if (!existing.has(candidate)) {{
          return candidate;
        }}
      }}
      return `${{prefix}}-${{Date.now()}}`;
    }}

    function nextOrder() {{
      const nextOrder = records.reduce((maximum, record) => {{
        const order = Number(record.order || 0);
        return Number.isFinite(order) ? Math.max(maximum, order) : maximum;
      }}, 0) + 10;
      return nextOrder;
    }}

    function newRecord(type) {{
      const record = {{
        schema_version: 1,
        artifact_type: EDIT_DATA.artifact_name,
        record_type: type,
        title: `New ${{type.replace(/-/g, " ")}}`,
        order: nextOrder(),
        body: "",
        status: "draft",
      }};
      if (type === "unit") {{
        record.unit_id = nextGeneratedId(type);
        record.phase = 1;
        record.sequence = 1;
      }} else {{
        record.id = nextGeneratedId(type);
      }}
      return record;
    }}

    function addSectionRecord() {{
      records.push(newRecord(recordType.value || "section"));
      renderStructuredEditor();
      const last = recordsRoot.querySelector(".record-editor:last-child");
      if (last) {{
        last.open = true;
        last.scrollIntoView({{ block: "nearest" }});
      }}
      markDirty();
    }}

    function duplicateRecord(index) {{
      const original = records[index];
      if (!original) {{
        return;
      }}
      const copy = {{ ...original, order: nextOrder(), title: `${{original.title || "Record"}} copy` }};
      if (copy.unit_id) {{
        copy.unit_id = nextGeneratedId("unit");
      }} else if (copy.id) {{
        copy.id = nextGeneratedId(recordKind(copy));
      }}
      records.splice(index + 1, 0, copy);
      renderStructuredEditor();
      markDirty();
    }}

    function deleteRecord(index) {{
      if (records.length <= 1) {{
        return;
      }}
      const record = records[index];
      const name = record ? recordSummary(record, index) : "this record";
      if (!window.confirm(`Delete ${{name}}?`)) {{
        return;
      }}
      records.splice(index, 1);
      renderStructuredEditor();
      markDirty();
    }}

    async function save(options = {{}}) {{
      if (saveInFlight) {{
        return false;
      }}
      if (!dirty && !options.force) {{
        return true;
      }}
      saveInFlight = true;
      saveArtifact.disabled = true;
      setStatus("saving...");
      try {{
        const payload = EDIT_DATA.mode === "structured"
          ? {{
              mode: "structured",
              artifact: EDIT_DATA.artifact,
              path: EDIT_DATA.path || "",
              records: collectStructuredRecords(),
            }}
          : {{
              mode: "markdown",
              artifact: EDIT_DATA.artifact,
              path: EDIT_DATA.path || "",
              markdown: collectMarkdownDocument(),
              revision: EDIT_DATA.revision,
              wrap_column: markdownSourceMode ? 0 : Number(EDIT_DATA.wrap_column || 0),
            }};
        const response = await fetch(contextUrl("/api/artifacts/edit"), {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload),
        }});
        const result = await response.json().catch(() => ({{ error: "save failed" }}));
        if (!response.ok) {{
          throw new Error(result.error || "save failed");
        }}
        if (EDIT_DATA.mode === "structured") {{
          records = collectStructuredRecords();
        }}
        setDirty(false);
        if (result.revision) EDIT_DATA.revision = result.revision;
        setStatus(`saved ${{result.markdown_path || EDIT_DATA.markdown_path}}`);
        if (window.parent) {{
          window.parent.postMessage(
            {{
              type: "electroboy-artifact-saved",
              path: result.markdown_path || EDIT_DATA.markdown_path,
            }},
            window.location.origin,
          );
        }}
        return true;
      }} catch (error) {{
        setStatus(error.message || String(error), true);
        return false;
      }} finally {{
        saveInFlight = false;
        saveArtifact.disabled = !dirty;
      }}
    }}

    addRecord.addEventListener("click", addSectionRecord);
    saveArtifact.addEventListener("click", () => {{
      save({{ force: true }});
    }});

    function comparableEditorText(value, matchCase) {{
      const text = String(value || "");
      return matchCase ? text : text.toLocaleLowerCase();
    }}

    function editorTextMatches(value, query, matchCase) {{
      return comparableEditorText(value, matchCase)
        === comparableEditorText(query, matchCase);
    }}

    function editorMatchOffset(value, query, matchCase, start = 0) {{
      const source = comparableEditorText(value, matchCase);
      const needle = comparableEditorText(query, matchCase);
      if (!needle) {{
        return -1;
      }}
      const offset = source.indexOf(needle, Math.max(0, start));
      return offset >= 0 ? offset : source.indexOf(needle);
    }}

    function replaceTextControlSelection(control, query, replacement, matchCase) {{
      if (!control || typeof control.setRangeText !== "function") {{
        return false;
      }}
      let start = Number(control.selectionStart || 0);
      let end = Number(control.selectionEnd || 0);
      const selected = control.value.slice(start, end);
      if (!editorTextMatches(selected, query, matchCase)) {{
        start = editorMatchOffset(control.value, query, matchCase, end);
        if (start < 0) {{
          return false;
        }}
        end = start + query.length;
      }}
      control.focus();
      control.setRangeText(String(replacement || ""), start, end, "end");
      control.dispatchEvent(new Event("input", {{ bubbles: true }}));
      return true;
    }}

    function findEditorSelection(options = {{}}) {{
      if (!markdownTextarea || (richMarkdownEditor && !markdownSourceMode)) {{
        return null;
      }}
      const query = String(options.query || "");
      if (!query) {{
        return false;
      }}
      const control = markdownTextarea;
      const source = comparableEditorText(control.value, options.matchCase);
      const needle = comparableEditorText(query, options.matchCase);
      const start = control.selectionStart;
      const end = control.selectionEnd;
      let offset;
      if (options.direction < 0) {{
        const before = start - needle.length;
        offset = before < 0 ? -1 : source.lastIndexOf(needle, before);
        if (offset < 0) offset = source.lastIndexOf(needle);
      }} else {{
        offset = source.indexOf(needle, options.advance === false ? start : end);
        if (offset < 0) offset = source.indexOf(needle);
      }}
      if (offset < 0) {{
        return false;
      }}
      control.setSelectionRange(offset, offset + query.length);
      control.focus();
      const measure = control.cloneNode(false);
      measure.removeAttribute("id");
      Object.assign(measure.style, {{
        position: "absolute",
        visibility: "hidden",
        width: `${{control.offsetWidth}}px`,
        height: "0",
        minHeight: "0",
      }});
      measure.value = control.value.slice(0, offset + query.length);
      control.after(measure);
      control.scrollTop = Math.max(0, measure.scrollHeight - control.clientHeight / 2);
      measure.remove();
      return true;
    }}

    function richEditorSelectionBounds() {{
      if (markdownSourceMode || !richMarkdownEditor || !richMarkdownEditor.view) {{
        return null;
      }}
      const selection = window.getSelection();
      if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {{
        return null;
      }}
      const range = selection.getRangeAt(0);
      const editorRoot = richMarkdownEditor.view.dom;
      if (
        !editorRoot.contains(range.startContainer)
        || !editorRoot.contains(range.endContainer)
      ) {{
        return null;
      }}
      try {{
        return {{
          from: richMarkdownEditor.view.posAtDOM(
            range.startContainer,
            range.startOffset,
          ),
          to: richMarkdownEditor.view.posAtDOM(
            range.endContainer,
            range.endOffset,
          ),
        }};
      }} catch (error) {{
        return null;
      }}
    }}

    function richEditorBoundsMatch(bounds, query, matchCase) {{
      if (!bounds || bounds.from === bounds.to) {{
        return false;
      }}
      const selected = richMarkdownEditor.state.doc.textBetween(
        bounds.from,
        bounds.to,
        "\\n",
      );
      return editorTextMatches(selected, query, matchCase);
    }}

    function nextRichEditorMatch(query, matchCase) {{
      if (markdownSourceMode || !richMarkdownEditor) {{
        return null;
      }}
      const matches = [];
      richMarkdownEditor.state.doc.descendants((node, position) => {{
        if (!node.isText || !node.text) {{
          return;
        }}
        const source = comparableEditorText(node.text, matchCase);
        const needle = comparableEditorText(query, matchCase);
        let offset = source.indexOf(needle);
        while (offset >= 0) {{
          matches.push({{
            from: position + offset,
            to: position + offset + query.length,
          }});
          offset = source.indexOf(needle, offset + Math.max(needle.length, 1));
        }}
      }});
      if (!matches.length) {{
        return null;
      }}
      const cursor = richMarkdownEditor.state.selection.to;
      return matches.find((match) => match.from >= cursor) || matches[0];
    }}

    function replaceRichEditorSelection(query, replacement, matchCase) {{
      if (markdownSourceMode || !richMarkdownEditor) {{
        return false;
      }}
      let bounds = richEditorSelectionBounds();
      if (!richEditorBoundsMatch(bounds, query, matchCase)) {{
        const editorSelection = richMarkdownEditor.state.selection;
        bounds = {{ from: editorSelection.from, to: editorSelection.to }};
      }}
      if (!richEditorBoundsMatch(bounds, query, matchCase)) {{
        bounds = nextRichEditorMatch(query, matchCase);
      }}
      if (!bounds) {{
        return false;
      }}
      let chain = richMarkdownEditor
        .chain()
        .focus()
        .setTextSelection(bounds);
      if (replacement) {{
        chain = chain.insertContent({{ type: "text", text: String(replacement) }});
      }} else {{
        chain = chain.deleteSelection();
      }}
      chain.run();
      return true;
    }}

    function replaceEditorSelection(options = {{}}) {{
      const query = String(options.query || "");
      if (!query) {{
        return false;
      }}
      const replacement = String(options.replacement || "");
      const matchCase = Boolean(options.matchCase);
      if (replaceRichEditorSelection(query, replacement, matchCase)) {{
        return true;
      }}
      const activeControl = document.activeElement;
      if (
        activeControl
        && activeControl.matches("textarea, input[type='text'], input[type='search']")
        && replaceTextControlSelection(
          activeControl,
          query,
          replacement,
          matchCase,
        )
      ) {{
        return true;
      }}
      return replaceTextControlSelection(
        markdownTextarea,
        query,
        replacement,
        matchCase,
      );
    }}

    window.ElectroBoyDocumentEditor = Object.freeze({{
      findSelection: findEditorSelection,
      replaceSelection: replaceEditorSelection,
    }});

    window.addEventListener("message", async (event) => {{
      if (event.origin !== window.location.origin) {{
        return;
      }}
      const data = event.data || {{}};
      if (data.type === "electroboy-editor-font-size") {{
        applyEditorFontSize(data.font_size);
        return;
      }}
      if (data.type !== "electroboy-save-request") {{
        return;
      }}
      const ok = await save({{ force: true }});
      if (window.parent) {{
        window.parent.postMessage(
          {{
            type: "electroboy-artifact-save-complete",
            token: data.token || "",
            ok,
          }},
          window.location.origin,
        );
      }}
    }});
    window.addEventListener("beforeunload", (event) => {{
      if (!dirty) {{
        return;
      }}
      event.preventDefault();
      event.returnValue = "";
    }});
    applyEditorFontSize();
    if (EDIT_DATA.mode === "structured") {{
      renderStructuredEditor();
    }} else {{
      renderMarkdownEditor();
    }}
  </script>
</body>
</html>
"""


def _rich_markdown_editor_script() -> str:
    return """
    function richButton(command, label, title) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.command = command;
      button.title = title;
      button.setAttribute("aria-label", title);
      button.textContent = label;
      button.addEventListener("click", () => executeRichCommand(command));
      return button;
    }

    function createRichToolbar() {
      const toolbar = document.createElement("div");
      toolbar.className = "rich-toolbar";

      const heading = document.createElement("select");
      heading.dataset.heading = "1";
      heading.title = "Block style";
      heading.setAttribute("aria-label", "Block style");
      for (const [value, label] of [
        ["paragraph", "Paragraph"],
        ["1", "Heading 1"],
        ["2", "Heading 2"],
        ["3", "Heading 3"],
      ]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        heading.append(option);
      }
      heading.addEventListener("change", () => {
        if (!richMarkdownEditor) {
          return;
        }
        if (heading.value === "paragraph") {
          richMarkdownEditor.chain().focus().setParagraph().run();
        } else {
          richMarkdownEditor
            .chain()
            .focus()
            .toggleHeading({ level: Number(heading.value) })
            .run();
        }
      });

      toolbar.append(
        heading,
        richButton("bold", "B", "Bold"),
        richButton("italic", "I", "Italic"),
        richButton("code", "`", "Inline code"),
        richButton("bulletList", "Bullet", "Bullet list"),
        richButton("orderedList", "1.", "Numbered list"),
        richButton("blockquote", "Quote", "Quote"),
        richButton("codeBlock", "Code", "Code block"),
        richButton("link", "Link", "Link"),
        richButton("table", "Table", "Insert table"),
        richButton("mermaid", "Mermaid", "Insert Mermaid block"),
      );
      richToolbar = toolbar;
      return toolbar;
    }

    function executeRichCommand(command) {
      if (!richMarkdownEditor) {
        return;
      }
      const chain = richMarkdownEditor.chain().focus();
      if (command === "bold") {
        chain.toggleBold().run();
      } else if (command === "italic") {
        chain.toggleItalic().run();
      } else if (command === "code") {
        chain.toggleCode().run();
      } else if (command === "bulletList") {
        chain.toggleBulletList().run();
      } else if (command === "orderedList") {
        chain.toggleOrderedList().run();
      } else if (command === "blockquote") {
        chain.toggleBlockquote().run();
      } else if (command === "codeBlock") {
        chain.toggleCodeBlock().run();
      } else if (command === "link") {
        const previous = richMarkdownEditor.getAttributes("link").href || "";
        const href = window.prompt("Link URL", previous);
        if (href === null) {
          return;
        }
        if (!href.trim()) {
          chain.unsetLink().run();
        } else {
          chain.setLink({ href: href.trim() }).run();
        }
      } else if (command === "table") {
        chain.insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run();
      } else if (command === "mermaid") {
        appendMarkdownSnippet(
          "```mermaid\\ngraph TD\\n  A[Start] --> B[Next]\\n```",
        );
      }
      updateRichToolbarState();
    }

    function updateRichToolbarState() {
      if (!richToolbar || !richMarkdownEditor) {
        return;
      }
      const heading = richToolbar.querySelector("[data-heading]");
      if (heading) {
        if (richMarkdownEditor.isActive("heading", { level: 1 })) {
          heading.value = "1";
        } else if (richMarkdownEditor.isActive("heading", { level: 2 })) {
          heading.value = "2";
        } else if (richMarkdownEditor.isActive("heading", { level: 3 })) {
          heading.value = "3";
        } else {
          heading.value = "paragraph";
        }
      }
      for (const button of richToolbar.querySelectorAll("[data-command]")) {
        const command = button.dataset.command || "";
        const activeByCommand = {
          bold: "bold",
          italic: "italic",
          code: "code",
          bulletList: "bulletList",
          orderedList: "orderedList",
          blockquote: "blockquote",
          codeBlock: "codeBlock",
          link: "link",
        };
        button.classList.toggle(
          "active",
          Boolean(activeByCommand[command]) &&
            richMarkdownEditor.isActive(activeByCommand[command]),
        );
      }
    }

    function setMarkdownSourceMode(sourceMode, wrapper, surface) {
      if (!richMarkdownEditor || !markdownTextarea) return;
      if (!sourceMode) {
        richMarkdownEditor.commands.setContent(markdownTextarea.value, {
          contentType: "markdown",
          emitUpdate: false,
        });
      }
      markdownSourceMode = sourceMode;
      wrapper.classList.toggle("source-mode", sourceMode);
      richToolbar.hidden = sourceMode;
      surface.hidden = sourceMode;
      markdownTextarea.hidden = !sourceMode;
      toggleMarkdownMode.textContent = sourceMode ? "Formatted" : "Markdown";
      toggleMarkdownMode.setAttribute("aria-label", sourceMode
        ? "Switch to formatted editing" : "Switch to Markdown source editing");
      if (sourceMode) markdownTextarea.focus();
      else richMarkdownEditor.commands.focus();
    }

    async function initializeRichMarkdownEditor(wrapper, surface) {
      if (!RICH_EDITOR_ENABLED || richEditorLoading) {
        return;
      }
      richEditorLoading = true;
      surface.setAttribute("aria-busy", "true");
      setStatus("loading rich editor...");
      try {
        const [
          coreModule,
          starterKitModule,
          markdownModule,
          linkModule,
          tableModule,
          tableRowModule,
          tableHeaderModule,
          tableCellModule,
        ] = await Promise.all([
          import("https://esm.sh/@tiptap/core"),
          import("https://esm.sh/@tiptap/starter-kit"),
          import("https://esm.sh/@tiptap/markdown"),
          import("https://esm.sh/@tiptap/extension-link"),
          import("https://esm.sh/@tiptap/extension-table"),
          import("https://esm.sh/@tiptap/extension-table-row"),
          import("https://esm.sh/@tiptap/extension-table-header"),
          import("https://esm.sh/@tiptap/extension-table-cell"),
        ]);
        const Editor = coreModule.Editor;
        const StarterKit = starterKitModule.default || starterKitModule.StarterKit;
        const Markdown = markdownModule.Markdown || markdownModule.default;
        const Link = linkModule.default || linkModule.Link;
        const Table = tableModule.default || tableModule.Table;
        const TableRow = tableRowModule.default || tableRowModule.TableRow;
        const TableHeader = tableHeaderModule.default || tableHeaderModule.TableHeader;
        const TableCell = tableCellModule.default || tableCellModule.TableCell;
        if (!Editor || !StarterKit || !Markdown) {
          throw new Error("Tiptap Markdown modules are unavailable");
        }
        richMarkdownEditor = new Editor({
          element: surface,
          extensions: [
            StarterKit,
            Markdown,
            Link ? Link.configure({ openOnClick: false }) : null,
            Table ? Table.configure({ resizable: true }) : null,
            TableRow,
            TableHeader,
            TableCell,
          ].filter(Boolean),
          content: markdownTextarea ? markdownTextarea.value : "",
          contentType: "markdown",
          editorProps: {
            attributes: {
              spellcheck: "true",
            },
          },
          onUpdate: () => {
            if (markdownTextarea) {
              markdownTextarea.value = richMarkdownEditor.getMarkdown();
            }
            markDirty();
          },
          onSelectionUpdate: updateRichToolbarState,
          onFocus: updateRichToolbarState,
        });
        surface.removeAttribute("aria-busy");
        if (markdownTextarea) {
          markdownTextarea.hidden = true;
        }
        wrapper.classList.remove("rich-fallback");
        toggleMarkdownMode.disabled = false;
        toggleMarkdownMode.setAttribute("aria-label", "Switch to Markdown source editing");
        toggleMarkdownMode.onclick = () =>
          setMarkdownSourceMode(!markdownSourceMode, wrapper, surface);
        setStatus("");
        updateRichToolbarState();
      } catch (error) {
        wrapper.classList.add("rich-fallback");
        surface.remove();
        if (markdownTextarea) {
          markdownTextarea.hidden = false;
        }
        setStatus(`rich editor unavailable: ${error.message || error}`, true);
      } finally {
        richEditorLoading = false;
      }
    }
"""


def _document_target_path(project_root: Path | str, relative_path: str) -> tuple[str, Path]:
    project_root = Path(project_root).expanduser().resolve()
    normalized_path = _normalize_document_target_path(relative_path)
    requested_path = Path(normalized_path)
    document_path = (
        requested_path.resolve()
        if requested_path.is_absolute()
        else (project_root / requested_path).resolve()
    )
    try:
        stored_path = document_path.relative_to(project_root).as_posix()
    except ValueError:
        stored_path = document_path.as_posix()
    return stored_path, document_path


def _document_image_asset(
    project_root: Path | str,
    document_target: str,
    image_source: str,
) -> tuple[Path, str]:
    _stored_path, document_path = _document_target_path(
        project_root,
        document_target,
    )
    return resolve_markdown_image_path(document_path, image_source)


def _resolved_artifact_relative_path(
    project_root: Path | str,
    default_relative_path: str,
) -> str:
    project_root = Path(project_root).expanduser().resolve()
    relative_path = default_relative_path
    run_id = StateStore(project_root).current_run_id()
    if run_id:
        relative_path = resolve_artifact_path(
            artifact_paths_for_run(project_root, run_id),
            default_relative_path,
        )
    return _document_target_path(project_root, relative_path)[0]


def _resolved_artifact_document_path(
    project_root: Path | str,
    default_relative_path: str,
) -> Path:
    project_root = Path(project_root).expanduser().resolve()
    relative_path = _resolved_artifact_relative_path(
        project_root,
        default_relative_path,
    )
    return _document_target_path(project_root, relative_path)[1]


def _artifact_event_document_path(
    project_root: Path | str,
    artifact: str,
    requested_path: str,
) -> Path:
    project_root = Path(project_root).expanduser().resolve()
    if artifact == "requirements":
        return _resolved_artifact_document_path(project_root, "docs/requirements.md")
    if artifact == "document":
        return _document_target_path(project_root, requested_path)[1]
    if artifact == "route":
        relative_path = ARTIFACT_EVENT_ROUTE_PATHS.get(requested_path)
        if relative_path is None:
            raise StateError(f"unknown artifact route: {requested_path}")
        return _resolved_artifact_document_path(project_root, relative_path)
    raise StateError(f"unknown artifact: {artifact}")


def _rewrite_document_image_sources(
    rendered: str,
    document_target: str,
    asset_context: Mapping[str, str] | None,
) -> str:
    if not asset_context or "<img" not in rendered.lower():
        return rendered

    def replace(match: re.Match[str]) -> str:
        source = html.unescape(match.group("src")).strip()
        parsed = urlsplit(source)
        if (
            not source
            or source.startswith("#")
            or source.startswith("//")
            or parsed.scheme not in {"", "file"}
        ):
            return match.group(0)
        parameters = {
            "document_path": document_target,
            "image_path": source,
            **{key: str(value) for key, value in asset_context.items() if value},
        }
        image_url = f"/artifacts/document-image?{urlencode(parameters)}"
        escaped_url = html.escape(image_url, quote=True)
        return (
            f'{match.group("prefix")}{match.group("quote")}'
            f'{escaped_url}{match.group("quote")}'
        )

    return _DOCUMENT_IMAGE_SRC_RE.sub(replace, rendered)


def external_link_html(url: str) -> tuple[str, HTTPStatus]:
    raw_url = str(url or "").strip()
    parts = urlsplit(raw_url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        return (
            "<!doctype html><html><body>"
            "<p>Unsupported external link.</p></body></html>",
            HTTPStatus.BAD_REQUEST,
        )
    normalized_url = parts.geturl()
    title = parts.netloc
    escaped_url = html.escape(normalized_url, quote=True)
    escaped_title = html.escape(title)
    encoded_url = json.dumps(normalized_url).replace("<", "\\u003c")
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>External Link</title>
  <style>
    :root {{
      color-scheme: var(--theme-color-scheme, dark);
      font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont,
        "Segoe UI", sans-serif;
    }}
    * {{
      box-sizing: border-box;
    }}
    body {{
      min-height: 100vh;
      margin: 0;
      display: grid;
      place-items: center;
      background: var(--theme-bg, #111722);
      color: var(--theme-text, #e8edf7);
    }}
    main {{
      width: min(560px, calc(100vw - 32px));
      border: 1px solid var(--theme-border, #2f3a4f);
      border-radius: 8px;
      background: var(--theme-panel, #151d2b);
      padding: 28px;
      box-shadow: 0 18px 48px rgba(0, 0, 0, .28);
    }}
    .label {{
      margin: 0 0 8px;
      color: var(--theme-muted, #98a6bd);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0;
      text-transform: uppercase;
    }}
    h1 {{
      margin: 0;
      overflow-wrap: anywhere;
      font-size: 22px;
      line-height: 1.25;
    }}
    .url {{
      margin: 16px 0 22px;
      overflow-wrap: anywhere;
      color: var(--theme-text, #b9c4d7);
      font: 13px/1.5 "SFMono-Regular", Consolas, "Liberation Mono",
        Menlo, monospace;
    }}
    .actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}
    a.button {{
      display: inline-flex;
      min-height: 36px;
      align-items: center;
      justify-content: center;
      border: 1px solid var(--theme-accent, #5b8def);
      border-radius: 6px;
      background: var(--theme-accent, #2f68d8);
      color: var(--theme-on-accent, #ffffff);
      font-size: 14px;
      font-weight: 650;
      padding: 7px 14px;
      text-decoration: none;
    }}
    .hint {{
      margin: 0;
      color: var(--theme-muted, #8d9ab1);
      font-size: 13px;
    }}
  </style>
</head>
<body>
  <main>
    <p class="label">External link</p>
    <h1>{escaped_title}</h1>
    <p class="url">{escaped_url}</p>
    <div class="actions">
      <a
        class="button"
        href="{escaped_url}"
        target="_blank"
        rel="noopener noreferrer"
        data-open
      >Open in Browser</a>
      <p class="hint">Use file navigation to return to the document.</p>
    </div>
  </main>
  <script>
    (() => {{
      const externalUrl = {encoded_url};
      const opener = document.querySelector("[data-open]");
      opener?.addEventListener("click", (event) => {{
        event.preventDefault();
        window.open(externalUrl, "_blank", "noopener,noreferrer");
      }});
    }})();
  </script>
</body>
</html>"""
    return page, HTTPStatus.OK


def _document_link_script(relative_path: str) -> str:
    encoded_path = json.dumps(relative_path, ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    script = r"""
  <script>
    (() => {
      const currentDocumentPath = __DOCUMENT_PATH__;

      function decodeLinkPart(value) {
        try {
          return decodeURIComponent(value);
        } catch (error) {
          return value;
        }
      }

      function repositoryDocumentTarget(href) {
        const rawHref = String(href || "").trim();
        if (
          !rawHref ||
          /^[a-z][a-z0-9+.-]*:/i.test(rawHref) ||
          rawHref.startsWith("//")
        ) {
          return null;
        }
        const hashIndex = rawHref.indexOf("#");
        const rawFragment = hashIndex >= 0 ? rawHref.slice(hashIndex + 1) : "";
        const pathAndQuery = hashIndex >= 0 ? rawHref.slice(0, hashIndex) : rawHref;
        const queryIndex = pathAndQuery.indexOf("?");
        const rawPath = queryIndex >= 0
          ? pathAndQuery.slice(0, queryIndex)
          : pathAndQuery;
        if (!rawPath) {
          return {
            path: currentDocumentPath,
            label: currentDocumentPath.replace(/\.md$/i, "") || currentDocumentPath,
            fragment: decodeLinkPart(rawFragment),
          };
        }
        const linkPath = decodeLinkPart(rawPath).replace(/\\/g, "/");
        const absolutePath = linkPath.startsWith("/");
        const segments = absolutePath
          ? []
          : currentDocumentPath.split("/").slice(0, -1);
        for (const segment of linkPath.split("/")) {
          if (!segment || segment === ".") {
            continue;
          }
          if (segment === "..") {
            if (segments.length === 0) {
              return null;
            }
            segments.pop();
            continue;
          }
          segments.push(segment);
        }
        const path = `${absolutePath ? "/" : ""}${segments.join("/")}`;
        if (!/\.md$/i.test(path)) {
          return null;
        }
        return {
          path,
          label: path.replace(/\.md$/i, "") || path,
          fragment: decodeLinkPart(rawFragment),
        };
      }

      function externalLinkTarget(href) {
        const rawHref = String(href || "").trim();
        if (!rawHref) {
          return null;
        }
        let url;
        try {
          url = new URL(rawHref, window.location.href);
        } catch (error) {
          return null;
        }
        if (
          (url.protocol !== "http:" && url.protocol !== "https:") ||
          url.origin === window.location.origin
        ) {
          return null;
        }
        return {
          url: url.href,
          label: rawHref,
          external: true,
        };
      }

      function scrollToDocumentFragment(fragment) {
        if (!fragment) {
          window.scrollTo({ top: 0, behavior: "auto" });
          const nextUrl = new URL(window.location.href);
          nextUrl.hash = "";
          window.history.replaceState(
            null,
            "",
            `${nextUrl.pathname}${nextUrl.search}`,
          );
          return;
        }
        const target = document.getElementById(fragment);
        if (!target) {
          return;
        }
        target.scrollIntoView({ block: "start" });
        window.history.replaceState(null, "", `#${encodeURIComponent(fragment)}`);
      }

      function currentDocumentLocation() {
        const hash = String(window.location.hash || "").replace(/^#/, "");
        return {
          fragment: decodeLinkPart(hash),
          scrollX: window.scrollX,
          scrollY: window.scrollY,
        };
      }

      function applyDocumentLocation(value) {
        const location = value && typeof value === "object" ? value : {};
        const hasScrollPosition =
          Number.isFinite(location.scrollX) && Number.isFinite(location.scrollY);
        window.requestAnimationFrame(() => {
          window.requestAnimationFrame(() => {
            if (!hasScrollPosition) {
              scrollToDocumentFragment(String(location.fragment || ""));
              return;
            }
            window.scrollTo({
              left: Math.max(0, location.scrollX),
              top: Math.max(0, location.scrollY),
              behavior: "auto",
            });
            const nextUrl = new URL(window.location.href);
            nextUrl.hash = String(location.fragment || "");
            window.history.replaceState(
              null,
              "",
              `${nextUrl.pathname}${nextUrl.search}${nextUrl.hash}`,
            );
          });
        });
      }

      document.addEventListener("click", (event) => {
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.altKey ||
          event.ctrlKey ||
          event.metaKey ||
          event.shiftKey ||
          !(event.target instanceof Element)
        ) {
          return;
        }
        const link = event.target.closest("a[href]");
        if (!link || link.hasAttribute("download")) {
          return;
        }
        const href = link.getAttribute("href");
        const target = repositoryDocumentTarget(href) || externalLinkTarget(href);
        if (!target) {
          return;
        }
        event.preventDefault();
        if (target.external && target.url) {
          if (window.parent === window) {
            window.location.assign(target.url);
            return;
          }
          let openedExternally = false;
          try {
            openedExternally = Boolean(
              window.open(target.url, "_blank", "noopener,noreferrer"),
            );
          } catch (error) {
            openedExternally = false;
          }
          window.parent.postMessage(
            {
              type: "electroboy:document-link",
              target: {
                url: target.url,
                label: target.label,
                external: true,
              },
              source: {
                target: {
                  path: currentDocumentPath,
                  label: currentDocumentPath.replace(/\.md$/i, "")
                    || currentDocumentPath,
                },
                location: currentDocumentLocation(),
              },
              location: {},
              openedExternally,
            },
            window.location.origin,
          );
          return;
        }
        if (window.parent === window) {
          if (target.path === currentDocumentPath) {
            scrollToDocumentFragment(target.fragment);
            return;
          }
          const nextUrl = new URL(window.location.href);
          nextUrl.searchParams.set("path", target.path);
          nextUrl.searchParams.set("title", target.label);
          nextUrl.hash = target.fragment;
          window.location.assign(nextUrl);
          return;
        }
        window.parent.postMessage(
          {
            type: "electroboy:document-link",
            target: { path: target.path, label: target.label },
            source: {
              target: {
                path: currentDocumentPath,
                label: currentDocumentPath.replace(/\.md$/i, "")
                  || currentDocumentPath,
              },
              location: currentDocumentLocation(),
            },
            location: { fragment: target.fragment },
            fragment: target.fragment,
          },
          window.location.origin,
        );
      });
      window.addEventListener("message", (event) => {
        if (event.origin !== window.location.origin) {
          return;
        }
        const data = event.data || {};
        if (
          data.type !== "electroboy:document-location" ||
          data.path !== currentDocumentPath
        ) {
          return;
        }
        applyDocumentLocation(data.location);
      });
    })();
  </script>
"""
    return script.replace("__DOCUMENT_PATH__", encoded_path)


def _mermaid_script(rendered: str) -> str:
    if 'class="mermaid"' not in rendered:
        return ""
    return """
  <script src="/assets/service/js/core/mermaid.js"></script>
  <script>
    window.addEventListener("DOMContentLoaded", () => {
      window.ElectroBoyMermaid.render(document);
    });
  </script>
"""
