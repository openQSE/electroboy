"""Persistent visibility and deletion state for agent session history."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from electroboy.service.agent_backend import AgentSelection
from electroboy.service.agent_migration import write_json_atomic
from electroboy.service.services import SessionServices
from electroboy.service.sessions import AgentSessionError

from .session_history_provider import (
    ProviderSessionMissing, codex_tree_and_delete, delete_opencode, opencode_tree,
)


_ACTIVE_RECORD_STATUSES = {"created", "running"}


class HiddenSessionHistory:
    def __init__(self, state_root: Path, *, kind: str = "", scope: str = "") -> None:
        self.path = state_root / ".electroboy/service/hidden-ad-hoc-history.json"

        # Unscoped records retain the original software history keys.
        self.scope_key = {"kind": kind, "scope": scope} if kind else {}

    def _load(self) -> dict[str, list[dict]]:
        if not self.path.exists():
            return {"sessions": [], "pending": []}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("invalid history")
            for name in ("sessions", "pending"):
                records = payload.get(name, [])
                if not isinstance(records, list) or any(
                    not isinstance(x, dict) for x in records
                ):
                    raise ValueError(f"invalid {name}")
                payload[name] = records
            return payload
        except (OSError, ValueError, TypeError) as error:
            raise AgentSessionError(
                f"Cannot read hidden session history: {error}"
            ) from error

    def _save(self, payload: dict) -> None:
        write_json_atomic(self.path, payload)

    def key(self, root: Path, provider: str, binary: str, session_id: str) -> dict[str, str]:
        return {
            **self.scope_key,
            "root": str(root.resolve()),
            "provider": provider,
            "binary": binary,
            "session_id": session_id,
        }

    def hidden(self, root: Path, provider: str, binary: str) -> set[str]:
        return {
            str(item.get("session_id") or "")
            for item in self._load()["sessions"]
            if item.get("root") == str(root.resolve())
            and item.get("provider") == provider
            and item.get("binary") == binary
            and item.get("kind", "") == self.scope_key.get("kind", "")
            and item.get("scope", "") == self.scope_key.get("scope", "")
        }

    def hide(self, root: Path, provider: str, binary: str, ids: list[str]) -> None:
        payload = self._load()
        for session_id in ids:
            key = self.key(root, provider, binary, session_id)
            if key not in payload["sessions"]:
                payload["sessions"].append(key)
        self._save(payload)

    def unhide(self, root: Path, provider: str, binary: str, session_id: str) -> None:
        payload = self._load()
        key = self.key(root, provider, binary, session_id)
        if key in payload["sessions"]:
            payload["sessions"].remove(key)
            self._save(payload)

    def pending(self, root: Path, provider: str, binary: str) -> list[dict]:
        return [
            item
            for item in self._load()["pending"]
            if item.get("root") == str(root.resolve())
            and item.get("provider") == provider
            and item.get("binary") == binary
            and item.get("kind", "") == self.scope_key.get("kind", "")
            and item.get("scope", "") == self.scope_key.get("scope", "")
        ]

    def require_resumable(
        self, root: Path, selection: AgentSelection, session_id: str,
    ) -> None:
        if session_id and any(
            session_id == record.get("session_id") or session_id in (record.get("tree") or [])
            for record in self.pending(root, selection.provider, selection.binary)
        ):
            raise AgentSessionError("Finish deleting the selected session before resuming it.")

    def set_pending(self, record: dict) -> None:
        payload = self._load()
        key = {
            name: record[name] for name in (*self.scope_key, "root", "provider", "binary", "session_id")
        }
        payload["pending"] = [
            item
            for item in payload["pending"]
            if item.get("kind", "") != self.scope_key.get("kind", "")
            or any(item.get(name) != value for name, value in key.items())
        ]
        payload["pending"].append(record)
        self._save(payload)

    def finish(self, root: Path, provider: str, binary: str, session_id: str) -> None:
        payload = self._load()
        key = self.key(root, provider, binary, session_id)
        payload["pending"] = [
            item
            for item in payload["pending"]
            if item.get("kind", "") != self.scope_key.get("kind", "")
            or any(item.get(name) != value for name, value in key.items())
        ]
        if key not in payload["sessions"]:
            payload["sessions"].append(key)
        self._save(payload)


def visible_session_history(
    entries: list[dict], selection: AgentSelection, running_ids: set[str],
    hidden: set[str], pending: list[dict],
) -> list[dict]:
    """Filter chooser history and surface incomplete deletions for retry."""
    sessions = [
        entry
        for entry in entries
        if str(entry.get("provider_session_id") or "").strip().lower()
        not in running_ids
        and str(entry.get("provider_session_id") or "") not in hidden
        and (
            not entry.get("provider_binary")
            or entry.get("provider_binary") == selection.binary
        )
    ]
    by_id = {}
    for entry in sessions:
        by_id.setdefault(entry.get("provider_session_id"), []).append(entry)
    for item in pending:
        session_id = item["session_id"]
        if session_id.lower() in running_ids:
            continue
        if session_id in by_id:
            for entry in by_id[session_id]:
                entry["deletion_pending"] = True
        else:
            sessions.append({
                "provider_session_id": session_id,
                "provider_binary": selection.binary,
                "provider_executable": item.get("executable", ""),
                "title": item.get("title") or "Incomplete deletion",
                "deletion_pending": True,
            })
    return sessions


def clear_session_history(
    sessions: SessionServices,
    root: Path,
    selection: AgentSelection,
    history: HiddenSessionHistory,
    shown: list[dict],
    session_ids: list[str],
    delete_history: bool,
    *,
    in_scope: Callable[[dict], bool],
    catalog_tree: Callable[[set[str]], list[dict]],
    remove_catalog_sessions: Callable[[set[str]], None],
) -> dict[str, object]:
    """Clear validated entries for a single scope under the browser context lock."""
    if not isinstance(delete_history, bool):
        raise AgentSessionError("Delete history must be true or false.")
    if (
        not isinstance(session_ids, list)
        or not session_ids
        or len(session_ids) > 500
        or any(not isinstance(x, str) or not x or len(x) > 200 for x in session_ids)
        or len(set(session_ids)) != len(session_ids)
    ):
        raise AgentSessionError("Invalid session selection.")
    by_id = {
        str(item["provider_session_id"]): item for item in shown
        if item.get("provider_session_id") and item.get("resumable") is not False
        and item.get("status") not in _ACTIVE_RECORD_STATUSES
    }
    if any(ident not in by_id for ident in session_ids):
        raise AgentSessionError(
            "Session history changed; refresh and try again."
        )
    for item in sessions.all_records():
        meta = item.get("metadata") or {}
        if (
            isinstance(meta, dict)
            and item.get("status") in _ACTIVE_RECORD_STATUSES
            and meta.get("provider") == selection.provider
            and str(meta.get("provider_session_id") or "") in session_ids
        ):
            raise AgentSessionError("A selected session is still running.")
    store = history
    pending = {
        item["session_id"]: item
        for item in store.pending(root, selection.provider, selection.binary)
    }
    if not delete_history:
        if any(ident in pending for ident in session_ids):
            raise AgentSessionError(
                "An incomplete deletion must be retried with Delete history selected."
            )
        store.hide(root, selection.provider, selection.binary, session_ids)
        return {"cleared": session_ids, "failed": []}

    cleared, failed = [], []
    covered: set[str] = set()
    for ident in session_ids:
        if ident in covered:
            cleared.append(ident)
            continue
        entry = by_id[ident]
        try:
            saved = pending.get(ident)
            if saved and saved.get("executable") != selection.executable:
                raise AgentSessionError(
                    "The recorded harness executable has changed."
                )
            if not saved:
                recorded = entry.get("provider_executable")
                if (
                    entry.get("provider_binary") != selection.binary
                    or not recorded
                    or Path(str(recorded)).resolve()
                    != Path(selection.executable).resolve()
                ):
                    raise AgentSessionError(
                        "The original harness identity cannot be verified."
                    )
            record = saved or {
                **store.key(root, selection.provider, selection.binary, ident),
                "executable": selection.executable,
                "title": str(
                    entry.get("title") or entry.get("name") or "Agent session"
                ),
                "provider_deleted": False,
            }

            def related(tree: set[str]) -> list[str]:
                result = []
                for item in sessions.all_records():
                    meta = item.get("metadata") or {}
                    if (
                        not isinstance(meta, dict)
                        or meta.get("provider") != selection.provider
                    ):
                        continue
                    if str(meta.get("provider_session_id") or "") not in tree:
                        continue
                    if (
                        item.get("status") in _ACTIVE_RECORD_STATUSES
                        or not in_scope(item)
                        or Path(str(item.get("cwd") or ".")).resolve()
                        != root.resolve()
                        or meta.get("provider_binary") != selection.binary
                        or not meta.get("provider_executable")
                        or Path(str(meta["provider_executable"])).resolve()
                        != Path(selection.executable).resolve()
                    ):
                        raise AgentSessionError(
                            "A related session is running or belongs to another scope or harness."
                        )
                    result.append(str(item["session_id"]))
                if selection.provider == "codex":
                    catalog = catalog_tree(tree)
                    all_records = {
                        str(item.get("session_id") or ""): item
                        for item in sessions.all_records()
                    }
                    for item in catalog:
                        recorded_path = item.get("provider_executable")
                        if (
                            item.get("provider_binary") != selection.binary
                            or not recorded_path
                            or Path(str(recorded_path)).resolve()
                            != Path(selection.executable).resolve()
                        ):
                            raise AgentSessionError(
                                "A related catalog entry belongs to another or unknown harness."
                            )
                        local_id = str(item.get("electroboy_session_id") or "")
                        if local_id and local_id not in result:
                            if local_id in all_records:
                                raise AgentSessionError(
                                    "A related session record has a different scope."
                                )
                            result.append(local_id)
                return result

            def prepare(tree: set[str]) -> None:
                record["tree"] = sorted(tree)
                record["record_ids"] = related(tree)
                sessions.validate_completed_records(
                    record["record_ids"]
                )
                store.set_pending(record)

            if not record.get("provider_deleted"):
                try:
                    if selection.provider == "codex":
                        protected = set()
                        for item in sessions.all_records():
                            meta = item.get("metadata") or {}
                            if (
                                not isinstance(meta, dict)
                                or meta.get("provider") != "codex"
                            ):
                                continue
                            if (
                                item.get("status") in _ACTIVE_RECORD_STATUSES
                                or not in_scope(item)
                                or Path(str(item.get("cwd") or ".")).resolve()
                                != root.resolve()
                                or meta.get("provider_binary")
                                != selection.binary
                            ):
                                protected.add(
                                    str(meta.get("provider_session_id") or "")
                                )
                        codex_tree_and_delete(
                            selection.executable,
                            root,
                            ident,
                            protected,
                            prepare,
                        )
                    else:
                        tree = opencode_tree(selection.executable, root, ident)
                        prepare(tree)
                        delete_opencode(selection.executable, root, ident)
                except ProviderSessionMissing:
                    if not saved or not saved.get("tree"):
                        raise
                record["provider_deleted"] = True
                store.set_pending(record)
            tree = set(record.get("tree") or [])
            if not tree or ident not in tree:
                raise AgentSessionError(
                    "Deletion recovery record is incomplete."
                )
            record_ids = related(tree)
            saved_ids = set(record.get("record_ids") or [])
            current_ids = {
                str(item.get("session_id") or "")
                for item in sessions.all_records()
            }
            for missing in saved_ids - set(record_ids):
                if (
                    missing in current_ids
                    or sessions.transcript_exists(missing)
                ):
                    raise AgentSessionError(
                        "A related transcript can no longer be verified for deletion."
                    )
            sessions.purge_completed_records(record_ids)
            if selection.provider == "codex":
                remove_catalog_sessions(tree)
            store.finish(root, selection.provider, selection.binary, ident)
            covered.update(tree)
            cleared.append(ident)
        except (AgentSessionError, OSError, ValueError) as error:
            failed.append({"session_id": ident, "error": str(error)})
    return {"cleared": cleared, "failed": failed}



def read_session_catalog(path: Path) -> list[dict]:
    """Read catalog entries strictly before permanent deletion."""
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(
            payload.get("sessions"), list
        ):
            raise ValueError("invalid session catalog")
    except (OSError, ValueError) as error:
        raise AgentSessionError(f"Cannot read session catalog: {error}") from error
    return payload["sessions"]
