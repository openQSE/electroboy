"""Interactive branch ownership and context initialization."""

import sys
import time
from pathlib import Path

import pytest

from electroboy.service.agent_backend import AgentSelection
from electroboy.service.app import ServiceState
from electroboy.service.sessions import AgentSession


@pytest.fixture
def tree(tmp_path):
    state = ServiceState(tmp_path)
    context = state.context_store.get_or_create("tree")
    sessions = []
    try:
        for parent in (None, 0, 1, 0):
            session = AgentSession(
                [sys.executable, "-c", "import time; time.sleep(60)"], tmp_path,
                kind="ad-hoc" if parent is None else "sidebar",
                metadata={} if parent is None else {"parent_session_id": sessions[parent].session_id},
            )
            with state.lock:
                state._prepare_session_locked(context, session, AgentSelection("codex", "codex", sys.executable))
                state._attach_session_locked(context, session)
            sessions.append(session)
            session.start()
        context.selected_session_id = sessions[0].session_id
        yield state, sessions
    finally:
        for session in sessions:
            if session.is_active():
                session.terminate()
            if session._waiter_thread:
                session._waiter_thread.join(3)


@pytest.mark.parametrize("index,live", [(0, []), (1, [0, 3]), (2, [0, 1, 3])])
@pytest.mark.parametrize("exit_type", ["stop", "kill"])
def test_recursive_termination(tree, index, live, exit_type):
    state, sessions = tree
    if exit_type == "stop":
        state.terminate_session("tree", sessions[index].session_id)
    else:
        sessions[index].process.kill()
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        active = [i for i, s in enumerate(sessions) if s.is_active()]
        if active == live:
            break
        time.sleep(0.02)
    assert active == live
    assert all(Path(s.transcript_path).exists() for s in sessions)
