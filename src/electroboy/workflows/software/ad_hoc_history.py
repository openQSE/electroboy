"""Persistent visibility and deletion state for ad-hoc session history."""

from __future__ import annotations

import json
from pathlib import Path

from electroboy.service.agent_migration import write_json_atomic
from electroboy.service.sessions import AgentSessionError


class HiddenAdHocHistory:
    def __init__(self, state_root: Path) -> None:
        self.path = state_root / ".electroboy/service/hidden-ad-hoc-history.json"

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
                f"Cannot read hidden ad-hoc history: {error}"
            ) from error

    def _save(self, payload: dict) -> None:
        write_json_atomic(self.path, payload)

    @staticmethod
    def key(root: Path, provider: str, binary: str, session_id: str) -> dict[str, str]:
        return {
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
        ]

    def set_pending(self, record: dict) -> None:
        payload = self._load()
        key = {
            name: record[name] for name in ("root", "provider", "binary", "session_id")
        }
        payload["pending"] = [
            item
            for item in payload["pending"]
            if any(item.get(name) != value for name, value in key.items())
        ]
        payload["pending"].append(record)
        self._save(payload)

    def finish(self, root: Path, provider: str, binary: str, session_id: str) -> None:
        payload = self._load()
        key = self.key(root, provider, binary, session_id)
        payload["pending"] = [
            item
            for item in payload["pending"]
            if any(item.get(name) != value for name, value in key.items())
        ]
        if key not in payload["sessions"]:
            payload["sessions"].append(key)
        self._save(payload)
