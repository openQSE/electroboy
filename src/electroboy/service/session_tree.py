"""Process ownership for interactive sessions. Branch traversal and recovery."""

import os
import shutil
from collections import defaultdict

from ..models import utc_now
from .sessions import (
    SESSION_BACKEND_TMUX,
    AgentSession,
    AgentSessionError,
    _tmux_has_session,
)


def termination_order(
    roots: list[AgentSession], children: list[AgentSession]
) -> list[AgentSession]:
    """Visit each descendant once, even with overlapping stop requests."""
    by_parent = defaultdict(list)
    for child in children:
        by_parent[child.metadata.get("parent_session_id")].append(child)
    seen = set()
    order = []
    stack = [(root, False) for root in roots]
    while stack:
        session, visited = stack.pop()
        if visited:
            order.append(session)
        elif id(session) not in seen:
            seen.add(id(session))
            if isinstance(session, AgentSession):
                session.stopping = True
            stack.append((session, True))
            stack.extend(
                (child, False)
                for child in by_parent[getattr(session, "session_id", "")]
            )
    return order


def reconcile_child_records(records: list[dict]) -> bool:
    """Mark dead owners and missing tmux processes as terminated."""
    changed = False
    for record in records:
        if not isinstance(record, dict) or record.get("status") not in (
            "created",
            "running",
        ):
            continue
        metadata = record.get("metadata")
        if not isinstance(metadata, dict) or not metadata.get("parent_session_id"):
            continue
        if record.get("backend") == SESSION_BACKEND_TMUX:
            name = record.get("tmux_session")
            if not name or not shutil.which("tmux") or _tmux_has_session(name):
                continue
        else:
            pid = record.get("owner_pid")
            if not isinstance(pid, int) or not 0 < pid < 2**31:
                continue
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pass
            except PermissionError:
                continue
            else:
                continue
        record.update(status="terminated", updated_at=utc_now())
        changed = True
    return changed


def stop_sessions(order: list[AgentSession]) -> bool:
    """Stop outside the context lock and report survivors after one retry."""
    terminated = False
    failures = []
    for session in order:
        if session.is_active():
            for _ in range(2):
                try:
                    session.terminate()
                except (OSError, AgentSessionError):
                    pass
                if not session.is_active():
                    break
            else:
                failures.append(session.session_id)
            terminated = True
    if failures:
        raise AgentSessionError(f"Failed to stop sessions: {failures}")
    return terminated
