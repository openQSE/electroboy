"""Clear ad-hoc history with isolated provider and transcript fixtures."""

import json
from unittest import mock

import pytest

from electroboy.service.app import ServiceState
from electroboy.service.sessions import AgentSessionError
from electroboy.state_store import StateStore
from electroboy.workflows.creative_writing.sessions import creative_document_scope_key
from electroboy.modules.session_history import HiddenSessionHistory


@pytest.fixture
def setup_history(tmp_path):
    service = tmp_path / "service"
    root = tmp_path / "project"
    service.mkdir()
    root.mkdir()
    StateStore(root).init_run(run_id="test")
    config = service / "config" / "harness.yaml"
    config.parent.mkdir()
    config.write_text("opencode:\n  command: [ai-opencode, opencode]\n")
    state = ServiceState(service)
    workspace = state.create_context(workflow_id="software")["context_id"]
    workspace = state.open_project(workspace, str(root))["context_id"]
    records_path = service / ".electroboy/service/sessions.json"
    records_path.parent.mkdir(parents=True, exist_ok=True)
    transcript_dir = records_path.parent / "session-transcripts"
    transcript_dir.mkdir(exist_ok=True)

    def add(
        ident,
        provider_id,
        *,
        binary="ai-opencode",
        status="completed",
        kind="ad-hoc",
        cwd=None,
        scope_key="",
    ):
        transcript = transcript_dir / f"{ident}.jsonl"
        transcript.write_text("private history")
        record = {
            "session_id": ident,
            "workspace_id": workspace,
            "kind": kind,
            "cwd": str(cwd or root),
            "status": status,
            "name": ident,
            "transcript_path": str(transcript),
            "metadata": {
                "provider": "opencode",
                "provider_binary": binary,
                "provider_executable": f"/bin/{binary}",
                "provider_session_id": provider_id,
                "creative_scope_key": scope_key,
            },
        }
        data = (
            json.loads(records_path.read_text())
            if records_path.exists()
            else {"sessions": []}
        )
        data["sessions"].append(record)
        records_path.write_text(json.dumps(data))
        return transcript

    with mock.patch("shutil.which", side_effect=lambda name: f"/bin/{name}"):
        yield state, workspace, root, service, add, records_path


def test_clear_hides_only_selected_harness_and_survives_restart(setup_history):
    state, workspace, root, service, add, records = setup_history
    first = add("first", "ses_first")
    other = add("other", "ses_other", binary="opencode")
    controller = state.workflow_controller("software")
    assert [
        x["provider_session_id"]
        for x in controller.ad_hoc_sessions(workspace, "ai-opencode")["sessions"]
    ] == ["ses_first"]
    result = controller.clear_ad_hoc_sessions(
        workspace, "ai-opencode", ["ses_first"], False
    )
    assert result == {"cleared": ["ses_first"], "failed": []}
    assert (
        first.exists()
        and other.exists()
        and len(json.loads(records.read_text())["sessions"]) == 2
    )
    assert not controller.ad_hoc_sessions(workspace, "ai-opencode")["sessions"]
    assert controller.ad_hoc_sessions(workspace, "opencode")["sessions"]
    assert HiddenSessionHistory(service).hidden(root, "opencode", "ai-opencode") == {
        "ses_first"
    }
    restarted = ServiceState(service)
    new_workspace = restarted.create_context(workflow_id="software")["context_id"]
    new_workspace = restarted.open_project(new_workspace, str(root))["context_id"]
    assert not restarted.workflow_controller("software").ad_hoc_sessions(
        new_workspace, "ai-opencode"
    )["sessions"]


def test_delete_history_removes_provider_tree_and_only_its_records(setup_history):
    state, workspace, root, service, add, records = setup_history
    parent = add("parent", "ses_parent")
    child = add("child", "ses_child")
    other = add("other", "ses_other", binary="opencode")
    controller = state.workflow_controller("software")
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            return_value={"ses_parent", "ses_child"},
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode"
        ) as delete,
    ):
        result = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_parent", "ses_child"], True
        )
    assert result["failed"] == []
    assert set(result["cleared"]) == {"ses_parent", "ses_child"}
    delete.assert_called_once_with("/bin/ai-opencode", root, "ses_parent")
    assert not parent.exists() and not child.exists() and other.exists()
    assert [
        item["session_id"] for item in json.loads(records.read_text())["sessions"]
    ] == ["other"]
    assert not HiddenSessionHistory(service).pending(root, "opencode", "ai-opencode")


def test_running_and_cross_scope_records_block_deletion(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    add("running", "ses_first", status="running")
    controller = state.workflow_controller("software")
    with pytest.raises(AgentSessionError, match="running"):
        controller.clear_ad_hoc_sessions(workspace, "ai-opencode", ["ses_first"], False)
    with pytest.raises(AgentSessionError, match="running"):
        controller.clear_ad_hoc_sessions(workspace, "ai-opencode", ["ses_first"], True)
    assert transcript.exists()


def test_partial_cleanup_is_retried_without_deleting_provider_twice(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    controller = state.workflow_controller("software")
    original = state.purge_completed_session_records
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            return_value={"ses_first"},
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode"
        ) as delete,
        mock.patch.object(
            state,
            "purge_completed_session_records",
            side_effect=[OSError("disk error"), None],
        ) as purge,
    ):
        first = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
        assert first["failed"] and transcript.exists()
        assert HiddenSessionHistory(service).pending(root, "opencode", "ai-opencode")[0][
            "provider_deleted"
        ]
        assert controller.ad_hoc_sessions(workspace, "ai-opencode")["sessions"][0][
            "deletion_pending"
        ]
        purge.side_effect = original
        second = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
    assert second["cleared"] == ["ses_first"] and not second["failed"]
    delete.assert_called_once()
    assert not transcript.exists() and json.loads(records.read_text())["sessions"] == []


def test_unverified_identity_cannot_be_permanently_deleted(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    data = json.loads(records.read_text())
    data["sessions"][0]["metadata"].pop("provider_executable")
    records.write_text(json.dumps(data))
    controller = state.workflow_controller("software")
    with mock.patch(
        "electroboy.modules.session_history.delete_opencode"
    ) as delete:
        result = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
    assert result["failed"] and not result["cleared"]
    delete.assert_not_called()
    assert transcript.exists()


def test_wrong_scope_and_stale_session_ids_are_rejected(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    controller = state.workflow_controller("software")
    with pytest.raises(AgentSessionError, match="changed"):
        controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_missing"], True
        )
    assert transcript.exists()


def test_cross_workflow_child_blocks_provider_deletion(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    add("child", "ses_child", kind="creative-writing")
    controller = state.workflow_controller("software")
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            return_value={"ses_first", "ses_child"},
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode"
        ) as delete,
    ):
        result = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
    assert result["failed"] and not result["cleared"]
    delete.assert_not_called()
    assert transcript.exists()


def test_invalid_transcript_path_prevents_provider_deletion(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    data = json.loads(records.read_text())
    data["sessions"][0]["transcript_path"] = str(root / "not-a-transcript")
    records.write_text(json.dumps(data))
    controller = state.workflow_controller("software")
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            return_value={"ses_first"},
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode"
        ) as delete,
    ):
        result = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
    assert result["failed"] and not result["cleared"]
    delete.assert_not_called()
    assert transcript.exists()


def test_pending_unknown_provider_outcome_can_be_retried(setup_history):
    from electroboy.modules.session_history_provider import ProviderSessionMissing

    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    controller = state.workflow_controller("software")
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            side_effect=[{"ses_first"}, ProviderSessionMissing("missing")],
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode",
            side_effect=AgentSessionError("timeout"),
        ),
    ):
        first = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
        assert first["failed"] and transcript.exists()
        assert not HiddenSessionHistory(service).pending(root, "opencode", "ai-opencode")[
            0
        ]["provider_deleted"]
        second = controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )
    assert second["cleared"] == ["ses_first"] and not transcript.exists()


def test_opencode_tree_follows_pagination_and_rejects_running_children(tmp_path):
    from electroboy.modules.session_history_provider import opencode_tree

    def reply(executable, root, *args):
        if args[1] == "session.active":
            return {"data": {"ses_child": {"type": "running"}}}
        if args[1] == "session.get":
            return {
                "data": {"id": "ses_parent", "location": {"directory": str(tmp_path)}}
            }
        if "parentID=ses_parent" in args:
            return {"data": [{"id": "ses_child"}], "cursor": {}}
        return {"data": [], "cursor": {}}

    with mock.patch(
        "electroboy.modules.session_history_provider._command", side_effect=reply
    ):
        with pytest.raises(AgentSessionError, match="running"):
            opencode_tree("/bin/fixture", tmp_path, "ses_parent")


def test_codex_tree_preflights_and_uses_selected_wrapper(tmp_path):
    from electroboy.modules.session_history_provider import codex_tree_and_delete

    executable = tmp_path / "codex-ornl-fixture"
    marker = tmp_path / "deleted.txt"
    executable.write_text(
        f"#!{__import__('sys').executable}\n"
        "import json,sys\n"
        "for line in sys.stdin:\n"
        " r=json.loads(line); method=r.get('method'); ident=r.get('id')\n"
        " if method == 'initialize': result={}\n"
        " elif method == 'thread/read': result={'thread':{'id':r['params']['threadId'],'cwd':r'CWD','status':{'type':'idle'}}}\n".replace(
            "CWD", str(tmp_path)
        )
        + " elif method == 'thread/list': result={'data':([] if r['params']['archived'] else [{'id':'child','status':{'type':'notLoaded'}}]),'nextCursor':None}\n"
        f" elif method == 'thread/delete': open({str(marker)!r},'w').write(r['params']['threadId']); result={{}}\n"
        " else: continue\n"
        " print(json.dumps({'id':ident,'result':result}),flush=True)\n"
    )
    executable.chmod(0o755)
    captured = []
    with pytest.raises(AgentSessionError, match="active or used elsewhere"):
        codex_tree_and_delete(
            str(executable), tmp_path, "parent", {"child"}, captured.append
        )
    assert not marker.exists() and not captured
    tree = codex_tree_and_delete(
        str(executable), tmp_path, "parent", set(), captured.append
    )
    assert tree == {"parent", "child"} and captured == [tree]
    assert marker.read_text() == "parent"


def test_incomplete_deletion_remains_retryable_after_restart(setup_history):
    state, workspace, root, service, add, records = setup_history
    transcript = add("first", "ses_first")
    controller = state.workflow_controller("software")
    with (
        mock.patch(
            "electroboy.modules.session_history.opencode_tree",
            return_value={"ses_first"},
        ),
        mock.patch(
            "electroboy.modules.session_history.delete_opencode"
        ) as delete,
        mock.patch.object(
            state, "purge_completed_session_records", side_effect=OSError("disk error")
        ),
    ):
        assert controller.clear_ad_hoc_sessions(
            workspace, "ai-opencode", ["ses_first"], True
        )["failed"]
        restarted = ServiceState(service)
        new_workspace = restarted.create_context(workflow_id="software")["context_id"]
        new_workspace = restarted.open_project(new_workspace, str(root))["context_id"]
        result = restarted.workflow_controller("software").clear_ad_hoc_sessions(
            new_workspace, "ai-opencode", ["ses_first"], True
        )
    assert result == {"cleared": ["ses_first"], "failed": []}
    delete.assert_called_once()
    assert not transcript.exists()
    assert not json.loads(records.read_text())["sessions"]

def test_creative_clear_and_delete_are_scoped_to_the_launch_chooser(setup_history):
    state, _, root, _, add, records = setup_history
    context_id = state.create_context(workflow_id="creative-writing")["context_id"]
    context_id = state.open_creative_project(context_id, str(root))["context_id"]
    (root / "chapter.md").write_text("# Chapter")
    general = add("general", "ses_general", kind="creative-writing", scope_key="general")
    document = add(
        "chapter", "ses_chapter", kind="creative-writing",
        scope_key=creative_document_scope_key("chapter.md"),
    )
    doc_scope = {"scope": "document", "active_document": "chapter.md"}
    controller = state.workflow_controller("creative-writing")
    with pytest.raises(AgentSessionError, match="Session history changed"):
        controller.clear_creative_agent_sessions(
            context_id, "ai-opencode", ["ses_chapter"], True,
        )
    assert controller.clear_creative_agent_sessions(
        context_id, "ai-opencode", ["ses_general"], False,
    ) == {"cleared": ["ses_general"], "failed": []}
    assert general.exists()
    assert controller.creative_agent_sessions(context_id, agent_binary="ai-opencode")["sessions"] == []
    with (
        mock.patch("electroboy.modules.session_history.opencode_tree",
                   return_value={"ses_chapter", "ses_general"}) as tree,
        mock.patch("electroboy.modules.session_history.delete_opencode") as delete,
    ):
        result = controller.clear_creative_agent_sessions(
            context_id, "ai-opencode", ["ses_chapter"], True, **doc_scope,
        )
        assert "another scope" in result["failed"][0]["error"]
        delete.assert_not_called()
        assert document.exists()
        tree.return_value = {"ses_chapter"}
        assert controller.clear_creative_agent_sessions(
            context_id, "ai-opencode", ["ses_chapter"], True, **doc_scope,
        ) == {"cleared": ["ses_chapter"], "failed": []}
    delete.assert_called_once()
    assert general.exists() and not document.exists()
    assert [entry["session_id"] for entry in json.loads(records.read_text())["sessions"]] == [
        "general",
    ]
