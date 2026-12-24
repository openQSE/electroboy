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


def test_launch_is_idle_and_deduplicated(tree, monkeypatch):
    from types import SimpleNamespace
    from electroboy.modules import agent_sidebars
    from electroboy.service.services import build_service_services

    state, sessions = tree
    parent = sessions[0]
    parent.metadata.update(provider_session_id="parent", provider_binary=sys.executable)
    services = build_service_services(state, state.workflow_registry)
    monkeypatch.setattr(type(services.workspaces), "validate", lambda *args: None)
    data = dict(parent_session_id=parent.session_id, mode="inherit", request_id="one", focus="a\nb")
    request = SimpleNamespace(
        body=lambda: data, services=services, workspace_id="tree", context_id="tree",
        params={"workspace_id": ["tree"]}, connection_id="a", lease_token="b",
    )
    calls = []

    def fork(*args):
        calls.append(args)
        return "child"

    monkeypatch.setattr(agent_sidebars, "create_thread", fork)
    monkeypatch.setattr(AgentSession, "start", lambda s: None)
    result = agent_sidebars._launch(request)
    child = state.session_by_id("tree", result["session_id"])
    assert agent_sidebars._launch(request)["session_id"] == child.session_id
    assert calls == [(sys.executable, parent.cwd, "parent", "inherit", "a\nb")]
    assert child.command[-2:] == ["resume", "child"]
    assert "a\nb" not in str(child.metadata)
    assert state.selected_session("tree") is parent

    def stop_parent(*args):
        state.terminate_session("tree", parent.session_id)
        return "cancelled"

    data.update(request_id="two")
    monkeypatch.setattr(agent_sidebars, "create_thread", stop_parent)
    with pytest.raises(Exception, match="unknown agent session|no longer running"):
        agent_sidebars._launch(request)
    assert len(state.contexts["tree"].child_sessions) == 4


def test_summary_keeps_goal_and_recent_messages(tmp_path):
    import json
    from electroboy.adapters.codex_sidebar import summary

    path = tmp_path / "test.jsonl"
    lines = [{"type": "session_meta", "payload": {}}]
    for i in range(25):
        lines.append({"type": "response_item", "payload": {
            "type": "message", "role": "user" if i == 0 else "assistant",
            "content": [{"text": f"message-{i}: " + "x" * 2000}],
        }})
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    result = summary(path, "", tmp_path)
    assert len(result) < 1700
    assert "message-0:" in result and "message-24:" in result and "message-10:" not in result
