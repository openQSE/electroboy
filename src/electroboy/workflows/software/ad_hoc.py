"""Ad-hoc agent commands and project-scoped provider session history."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from collections.abc import Callable, Collection
from datetime import datetime, timezone
from pathlib import Path

from electroboy.adapters.codex_sessions import (
    CODEX_SESSION_ID_RE,
    CodexSessionSummary,
    codex_session_by_id,
    codex_session_from_path,
    codex_session_paths,
    codex_sessions_directory,
)
from electroboy.runtime import interactive_command
from electroboy.service.agent_backend import migrate_agent_selection
from electroboy.service.agent_migration import (
    migrate_session_catalog,
    preserve_unresolved_selection,
)
from electroboy.service.sessions import AgentSessionError

AD_HOC_CATALOG_RELATIVE_PATH = Path(".electroboy") / "service" / "ad-hoc-sessions.json"
_LEGACY_AD_HOC_PROMPT = "Here is the code base. Follow what the operator says."
# Historical session discovery needs the original marker even if prompts change.
_AD_HOC_PROMPT_PREFIX = "You are an ad-hoc agent for this code base."
_CATALOG_LOCK = threading.Lock()


def upgrade_agent_history(service_root: Path, project_root: Path) -> None:
    """Upgrade this project's catalog under its existing synchronization lock."""
    with _CATALOG_LOCK:
        migrate_session_catalog(_catalog_path(service_root), project_root)


def recorded_agent_session(
    service_root: Path,
    project_root: Path,
    session_id: str,
) -> dict[str, object] | None:
    requested = session_id.strip().lower()
    if not requested:
        return None
    with _CATALOG_LOCK:
        for entry in _load_catalog(service_root)["sessions"]:
            if _entry_project_root(entry) != project_root.expanduser().resolve():
                continue
            if requested in {
                str(entry.get("provider_session_id") or "").lower(),
                str(entry.get("electroboy_session_id") or "").lower(),
            }:
                return dict(entry)
    return None


def ad_hoc_agent_command(
    root: Path,
    provider_session_id: str | None = None,
    backend: str = "codex",
) -> list[str]:
    """Build a prompt-free interactive command for ad-hoc work."""

    return interactive_command(
        root, "", backend=backend, session_id=provider_session_id
    )


def create_codex_ad_hoc_session(
    root: Path, executable: str, title: str = ""
) -> CodexSessionSummary:
    """Persist an empty Codex thread, then use its exact ID for the TUI."""
    messages: queue.Queue[dict[str, object]] = queue.Queue()
    try:
        process = subprocess.Popen(
            [executable, "app-server"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
            env={
                **os.environ,
                "ELECTROBOY_PROJECT_ROOT": str(root.resolve()),
                "AI_PIPELINE_PROJECT_ROOT": str(root.resolve()),
            },
        )
    except OSError as error:
        raise AgentSessionError(f"Cannot start Codex app server: {error}") from error

    def read_responses() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                messages.put(event)

    reader = threading.Thread(target=read_responses, daemon=True)
    reader.start()

    def request(request_id: int, method: str, params: dict[str, object]) -> dict:
        assert process.stdin is not None
        try:
            process.stdin.write(
                json.dumps({"id": request_id, "method": method, "params": params})
                + "\n"
            )
            process.stdin.flush()
        except (OSError, BrokenPipeError) as error:
            raise AgentSessionError("Codex app server closed unexpectedly.") from error
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                event = messages.get(
                    timeout=max(0.001, min(0.25, deadline - time.monotonic()))
                )
            except queue.Empty:
                if process.poll() is not None:
                    raise AgentSessionError("Codex app server exited unexpectedly.")
                continue
            if event.get("id") != request_id:
                continue
            if "error" in event:
                error = event["error"]
                detail = (
                    error.get("message", "request failed")
                    if isinstance(error, dict)
                    else "request failed"
                )
                raise AgentSessionError(f"Codex {method} failed: {detail}")
            result = event.get("result")
            return result if isinstance(result, dict) else {}
        raise AgentSessionError(f"Codex {method} timed out.")

    try:
        request(
            1, "initialize", {"clientInfo": {"name": "electroboy", "version": "0.1"}}
        )
        assert process.stdin is not None
        process.stdin.write(json.dumps({"method": "initialized", "params": {}}) + "\n")
        process.stdin.flush()
        result = request(2, "thread/start", {"cwd": str(root.resolve())})
        thread = result.get("thread")
        thread_id = str(thread.get("id") or "") if isinstance(thread, dict) else ""
        if not CODEX_SESSION_ID_RE.fullmatch(thread_id):
            raise AgentSessionError("Codex did not return a valid new session ID.")
        # Naming an empty thread makes it durable without submitting a model turn.
        request(
            3,
            "thread/name/set",
            {"threadId": thread_id, "name": title or "Ad-hoc session"},
        )
    finally:
        if process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        reader.join(timeout=3)
        if process.stdout:
            process.stdout.close()

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        session = codex_session_by_id(thread_id, executable=executable, root=root)
        if session and session.cwd == root.resolve():
            return session
        time.sleep(0.05)
    raise AgentSessionError("Codex did not persist the new ad-hoc session.")


def ad_hoc_session_history(
    service_root: Path,
    project_root: Path,
    *,
    executable: str | None = None,
    agent_binary: str = "",
) -> list[dict[str, object]]:
    """Return validated indexed ad-hoc sessions for one project root."""

    resolved_root = project_root.expanduser().resolve()
    with _CATALOG_LOCK:
        catalog = _load_catalog(service_root)
        retained: list[dict[str, object]] = []
        project_entries: list[dict[str, object]] = []
        for entry in catalog["sessions"]:
            if _entry_project_root(entry) != resolved_root or (
                agent_binary
                and entry.get("provider_binary")
                and entry.get("provider_binary") != agent_binary
            ):
                retained.append(entry)
                continue
            session = _indexed_session(entry, resolved_root, executable=executable)
            if session is None:
                # Switching executables must not erase another account's history.
                retained.append(entry)
                continue
            project_entries.append(
                preserve_unresolved_selection(
                    entry,
                    _history_entry(
                        session,
                        electroboy_session_id=str(
                            entry.get("electroboy_session_id") or ""
                        ),
                        title=str(entry.get("title") or "").strip() or None,
                    ),
                )
            )
        catalog["sessions"] = [*project_entries, *retained]
        _save_catalog(service_root, catalog)
        return sorted(
            [_history_payload(entry) for entry in project_entries],
            key=lambda entry: str(entry.get("updated_at") or ""),
            reverse=True,
        )


def remember_ad_hoc_session(
    service_root: Path,
    session: CodexSessionSummary,
    *,
    electroboy_session_id: str = "",
    title: str | None = None,
) -> dict[str, object]:
    """Record a provider session explicitly selected for ad-hoc use."""

    with _CATALOG_LOCK:
        catalog = _load_catalog(service_root)
        existing = next(
            (
                entry
                for entry in catalog["sessions"]
                if str(entry.get("provider_session_id") or "") == session.session_id
            ),
            None,
        )
        entry = _history_entry(
            session,
            electroboy_session_id=(
                electroboy_session_id
                or str((existing or {}).get("electroboy_session_id") or "")
            ),
            title=title or str((existing or {}).get("title") or "") or None,
        )
        _upsert_catalog_entry(catalog, entry)
        _save_catalog(service_root, catalog)
        return entry


def ad_hoc_catalog_tree(
    service_root: Path, project_root: Path, session_ids: set[str]
) -> list[dict[str, object]]:
    """Read catalog links for a provider tree without concealing corruption."""
    with _CATALOG_LOCK:
        path = _catalog_path(service_root)
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(
                payload.get("sessions"), list
            ):
                raise ValueError("invalid ad-hoc catalog")
        except (OSError, ValueError) as error:
            raise AgentSessionError(f"Cannot read ad-hoc catalog: {error}") from error
        return [
            dict(entry)
            for entry in payload["sessions"]
            if isinstance(entry, dict)
            and _entry_project_root(entry) == project_root.resolve()
            and entry.get("provider_session_id") in session_ids
        ]


def remove_ad_hoc_catalog_sessions(
    service_root: Path, project_root: Path, session_ids: set[str], binary: str
) -> None:
    """Remove only the selected project's entries for one configured harness."""
    with _CATALOG_LOCK:
        catalog = _load_catalog(service_root)
        catalog["sessions"] = [
            entry
            for entry in catalog["sessions"]
            if not (
                _entry_project_root(entry) == project_root.resolve()
                and entry.get("provider_session_id") in session_ids
                and entry.get("provider_binary") == binary
            )
        ]
        _save_catalog(service_root, catalog)


def rename_ad_hoc_session_title(
    service_root: Path,
    *,
    electroboy_session_id: str = "",
    provider_session_id: str = "",
    title: str = "",
) -> bool:
    """Update a saved ad-hoc resume title after an ElectroBoy session rename."""

    electroboy_session_id = electroboy_session_id.strip()
    provider_session_id = provider_session_id.strip().lower()
    title = " ".join(str(title or "").split())
    if not electroboy_session_id and not provider_session_id:
        return False
    with _CATALOG_LOCK:
        catalog = _load_catalog(service_root)
        changed = False
        for entry in catalog["sessions"]:
            entry_provider_id = str(entry.get("provider_session_id") or "")
            entry_electroboy_id = str(entry.get("electroboy_session_id") or "")
            matches = (
                electroboy_session_id and entry_electroboy_id == electroboy_session_id
            ) or (
                provider_session_id
                and entry_provider_id.strip().lower() == provider_session_id
            )
            if not matches:
                continue
            if title:
                if entry.get("title") != title:
                    entry["title"] = title
                    changed = True
            elif "title" in entry:
                entry.pop("title", None)
                changed = True
        if changed:
            _save_catalog(service_root, catalog)
        return changed


def resumable_ad_hoc_session(
    service_root: Path,
    provider_session_id: str,
    project_root: Path,
    *,
    executable: str | None = None,
) -> CodexSessionSummary | None:
    """Resolve an indexed UUID, importing an explicit UUID when necessary."""

    resolved_root = project_root.expanduser().resolve()
    with _CATALOG_LOCK:
        catalog = _load_catalog(service_root)
        indexed = next(
            (
                entry
                for entry in catalog["sessions"]
                if str(entry.get("provider_session_id") or "").lower()
                == provider_session_id.lower()
            ),
            None,
        )
    session = (
        _indexed_session(indexed, resolved_root, executable=executable)
        if indexed
        else None
    )
    if session is None and indexed is None:
        session = codex_session_by_id(
            provider_session_id, executable=executable, root=resolved_root
        )
    if session is None or session.cwd != resolved_root:
        return None
    return session


def start_ad_hoc_session_tracking(
    service_root: Path,
    project_root: Path,
    electroboy_session_id: str,
    known_paths: Collection[Path],
    is_active: Callable[[], bool],
    on_registered: Callable[[CodexSessionSummary], None] | None = None,
    *,
    title: str | None = None,
    executable: str | None = None,
) -> threading.Thread:
    """Register the one Codex rollout created by a new ad-hoc launch."""

    thread = threading.Thread(
        target=_track_new_ad_hoc_session,
        args=(
            service_root,
            project_root,
            electroboy_session_id,
            frozenset(path.resolve() for path in known_paths),
            is_active,
            on_registered,
            title,
            executable,
            codex_sessions_directory(executable=executable, root=project_root),
        ),
        name=f"electroboy-ad-hoc-index-{electroboy_session_id[:8]}",
        daemon=True,
    )
    thread.start()
    return thread


def _track_new_ad_hoc_session(
    service_root: Path,
    project_root: Path,
    electroboy_session_id: str,
    known_paths: frozenset[Path],
    is_active: Callable[[], bool],
    on_registered: Callable[[CodexSessionSummary], None] | None,
    title: str | None,
    executable: str | None,
    directory: Path,
) -> None:
    resolved_root = project_root.expanduser().resolve()
    while True:
        for path in codex_session_paths(directory=directory) - known_paths:
            session = codex_session_from_path(
                path, include_messages=False, executable=executable
            )
            if session is None or session.cwd != resolved_root:
                continue
            session = codex_session_from_path(path, executable=executable)
            if (
                session is None
                or session.cwd != resolved_root
                or not _is_ad_hoc_session(session)
            ):
                continue
            remember_ad_hoc_session(
                service_root,
                session,
                electroboy_session_id=electroboy_session_id,
                title=title,
            )
            if on_registered is not None:
                on_registered(session)
            return
        if not is_active():
            return
        time.sleep(0.25)


def _is_ad_hoc_session(session: CodexSessionSummary) -> bool:
    return any(_is_ad_hoc_prompt(message) for message in session.user_messages)


def _is_ad_hoc_prompt(message: str) -> bool:
    stripped = message.strip()
    return stripped == _LEGACY_AD_HOC_PROMPT or stripped.startswith(
        _AD_HOC_PROMPT_PREFIX
    )


def _history_entry(
    session: CodexSessionSummary,
    *,
    electroboy_session_id: str = "",
    title: str | None = None,
) -> dict[str, object]:
    return migrate_agent_selection(
        {
            **session.payload(),
            "electroboy_session_id": electroboy_session_id,
            "title": title or _session_title(session),
            "last_validated_at": datetime.now(timezone.utc).isoformat(),
            "resumable": True,
        }
    )


def _session_title(session: CodexSessionSummary) -> str:
    for message in session.user_messages:
        text = message.strip()
        if (
            not text
            or _is_ad_hoc_prompt(text)
            or text.startswith("<environment_context>")
        ):
            continue
        single_line = " ".join(text.split())
        return single_line[:117] + "..." if len(single_line) > 120 else single_line
    return "Ad-hoc session"


def _history_payload(entry: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in entry.items()
        if key not in {"session_path", "last_validated_at"}
    }


def _catalog_path(service_root: Path) -> Path:
    return service_root.expanduser().resolve() / AD_HOC_CATALOG_RELATIVE_PATH


def _load_catalog(service_root: Path) -> dict[str, object]:
    path = _catalog_path(service_root)
    if not path.exists():
        return {"schema_version": 2, "sessions": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 2, "sessions": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
        return {"schema_version": 2, "sessions": []}
    return {
        "schema_version": 2,
        "sessions": [
            dict(entry) for entry in payload["sessions"] if isinstance(entry, dict)
        ],
    }


def _save_catalog(service_root: Path, catalog: dict[str, object]) -> None:
    path = _catalog_path(service_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    sessions = catalog.get("sessions", [])
    payload = {
        "schema_version": 2,
        "sessions": sessions[:500] if isinstance(sessions, list) else [],
    }
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _entry_project_root(entry: dict[str, object]) -> Path | None:
    value = str(entry.get("project_root") or "").strip()
    return Path(value).expanduser().resolve() if value else None


def _indexed_session(
    entry: dict[str, object],
    project_root: Path,
    *,
    executable: str | None = None,
) -> CodexSessionSummary | None:
    session_id = str(entry.get("provider_session_id") or "").strip().lower()
    if not session_id:
        return None
    path_value = str(entry.get("session_path") or "").strip()
    if path_value:
        path = Path(path_value).expanduser().resolve()
        sessions_root = codex_sessions_directory(
            executable=executable, root=project_root
        ).resolve()
        if not path.is_relative_to(sessions_root):
            return None
        session = codex_session_from_path(
            path,
            include_messages=False,
            executable=str(entry.get("provider_executable") or executable or "")
            or None,
        )
    else:
        # Schema version 1 catalogs did not persist rollout paths. Resolve only
        # the UUIDs already present in the catalog; do not discover new history.
        session = codex_session_by_id(
            session_id, include_messages=False, executable=executable, root=project_root
        )
    if (
        session is None
        or session.session_id.lower() != session_id
        or session.cwd != project_root
    ):
        return None
    return session


def _upsert_catalog_entry(
    catalog: dict[str, object],
    entry: dict[str, object],
) -> None:
    session_id = str(entry.get("provider_session_id") or "")
    sessions = catalog.setdefault("sessions", [])
    if not isinstance(sessions, list):
        sessions = []
        catalog["sessions"] = sessions
    sessions[:] = [
        entry,
        *[
            existing
            for existing in sessions
            if isinstance(existing, dict)
            and str(existing.get("provider_session_id") or "") != session_id
        ],
    ]
