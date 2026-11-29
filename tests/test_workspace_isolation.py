from __future__ import annotations

import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from electroboy.service import ServiceState, create_server
from electroboy.service.http import JsonResponse
from electroboy.service.registry import RouteDefinition
from electroboy.service.routes import RouteDispatcher, RouteOperations, RouteRequest
from electroboy.service.sessions import AgentSession, AgentSessionError
from electroboy.service.services import build_service_services
from electroboy.service.workspaces import WorkspaceRegistry
from electroboy.state_store import StateStore


class WorkspaceIsolationTests(unittest.TestCase):
    def test_shared_workspace_connections_use_one_agent_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            workspace = state.create_context(workflow_id="software")["context_id"]
            registry = state.workspace_registry
            registry.records[workspace].attachment_policy = "shared-singleton"
            first = registry.attach(workspace, "first")
            second = registry.attach(workspace, "second")
            registry.validate(workspace, "first", first["lease_token"])
            registry.validate(workspace, "second", second["lease_token"])
            registry.agent_default(workspace, "codex-fixture-alpha")
            registry.set_agent_default(workspace, "opencode")
            restored = ServiceState(Path(tmp)).workspace_registry
            self.assertEqual(restored.agent_default(workspace, "codex"), "opencode")

    def test_agent_info_limits_records_to_the_current_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            first = state.create_context(workflow_id="software")["context_id"]
            second = state.create_context(workflow_id="software")["context_id"]
            records = {"sessions": [
                {"workspace_id": first, "session_id": "one", "status": "completed",
                 "kind": "ad-hoc", "metadata": {"provider": "codex",
                 "provider_binary": "codex-fixture-alpha", "secret": "do not expose"}},
                {"workspace_id": second, "session_id": "two", "kind": "ad-hoc",
                 "metadata": {"provider": "codex", "provider_binary": "codex-fixture-alpha"}},
            ]}
            services = build_service_services(state, state.workflow_registry).sessions
            with mock.patch("electroboy.service.app._load_service_session_records", return_value=records):
                result = services.workspace_agent_sessions(first)
            self.assertEqual([entry["session_id"] for entry in result], ["one"])
            self.assertNotIn("secret", json.dumps(result))

    def test_background_factory_captures_workspace_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            config = Path(tmp) / "config" / "harness.yaml"
            config.parent.mkdir(exist_ok=True)
            config.write_text("codex:\n  command: [codex-fixture-alpha, codex-fixture-beta]\nopencode:\n  command: [opencode]\n")
            workspace = state.create_context(workflow_id="software")["context_id"]
            services = build_service_services(state, state.workflow_registry).sessions
            with mock.patch("shutil.which", side_effect=lambda name: f"/bin/{name}"):
                services.set_workspace_backend(workspace, "codex-fixture-alpha")
                captured = services.runtime_factory(workspace)
                services.set_workspace_backend(workspace, "opencode")
                next_factory = services.runtime_factory(workspace)
            self.assertEqual(captured("code_review", Path(tmp)).config.command, "codex-fixture-alpha")
            self.assertEqual(next_factory("code_review", Path(tmp)).config.adapter, "opencode_exec")

    def test_workspace_selection_is_captured_for_agent_preparation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            config = Path(tmp) / "config" / "harness.yaml"
            config.parent.mkdir(exist_ok=True)
            config.write_text("codex:\n  command: [codex-fixture-alpha, codex-fixture-beta]\nopencode:\n  command: [opencode]\n")
            first = state.create_context(workflow_id="software")["context_id"]
            second = state.create_context(workflow_id="software")["context_id"]
            services = build_service_services(state, state.workflow_registry).sessions
            with mock.patch("shutil.which", side_effect=lambda name: f"/bin/{name}"):
                services.set_workspace_backend(first, "codex-fixture-alpha")
                services.set_workspace_backend(second, "opencode")
                selection = services.resolve_workspace_selection(first)
                services.set_workspace_backend(first, "codex-fixture-beta")
                session = AgentSession(["codex"], Path(tmp), kind="ad-hoc")
                services.prepare(state.contexts[first], session, selection=selection)
            self.assertEqual(session.metadata["provider_binary"], "codex-fixture-alpha")
            self.assertEqual(session.command[0], "codex-fixture-alpha")
            with mock.patch("shutil.which", side_effect=lambda name: f"/bin/{name}"):
                self.assertEqual(services.workspace_backend_payload(first)["backend"], "codex-fixture-beta")
                self.assertEqual(services.workspace_backend_payload(second)["backend"], "opencode")

    def test_workspace_agent_config_is_scoped_and_requires_a_lease(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server(Path(tmp), port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                state = server.service_state
                first = state.create_context(connection_id="first")
                second = state.create_context(connection_id="second")
                first_id = first["context_id"]
                second_id = second["context_id"]
                url = (
                    f"/api/workspaces/agent-config?workspace_id={first_id}"
                    f"&connection_id=first&lease_token={first['lease_token']}"
                )
                with mock.patch("shutil.which", return_value="/bin/true"):
                    status, payload = self._request(server, "POST", url, {"backend": "opencode"})
                self.assertEqual(status, 200)
                self.assertEqual(payload["backend"], "opencode")
                self.assertEqual(
                    state.workspace_registry.agent_default(second_id, "codex"), "codex"
                )
                status, _ = self._request(
                    server, "POST", "/api/workspaces/agent-config", {"backend": "codex"},
                )
                self.assertEqual(status, 409)
                status, _ = self._request(
                    server, "POST", f"/api/workspaces/agent-config?workspace_id={first_id}",
                    {"backend": "codex"},
                )
                self.assertEqual(status, 409)
                status, _ = self._request(server, "GET", "/api/workspaces/agent-sessions")
                self.assertEqual(status, 409)
                info_url = url.replace("agent-config", "agent-sessions")
                records = {"sessions": [
                    {"workspace_id": first_id, "session_id": "one", "kind": "ad-hoc",
                     "metadata": {"provider": "codex", "provider_binary": "codex-fixture-alpha"}},
                    {"workspace_id": second_id, "session_id": "two", "kind": "ad-hoc",
                     "metadata": {"provider": "codex", "provider_binary": "codex-fixture-alpha"}},
                ]}
                with mock.patch.object(state, "session_registry_payload", return_value=records):
                    status, payload = self._request(server, "GET", info_url)
                self.assertEqual(status, 200)
                self.assertEqual([entry["session_id"] for entry in payload["sessions"]], ["one"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_agent_defaults_are_isolated_persisted_and_survive_project_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            first = state.create_context(workflow_id="creative-writing")["context_id"]
            second = state.create_context(workflow_id="software")["context_id"]
            registry = state.workspace_registry
            for workspace in (first, second):
                registry.adopt_context(state.contexts[workspace], project_identity=tmp)
            self.assertEqual(registry.agent_default(first, "codex-fixture-alpha"), "codex-fixture-alpha")
            self.assertEqual(registry.agent_default(second, "codex-fixture-alpha"), "codex-fixture-alpha")
            registry.set_agent_default(first, "opencode")
            context = state.contexts[first]
            context.reset_project(
                workflow_id="creative-writing", project_mode="creative",
                activation_root=Path(tmp), active_project_root=Path(tmp),
            )
            registry.persist(first)
            restored = ServiceState(Path(tmp)).workspace_registry
            self.assertEqual(restored.agent_default(first, "codex"), "opencode")
            self.assertEqual(restored.agent_default(second, "codex"), "codex-fixture-alpha")

    def test_agent_default_write_failure_preserves_previous_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            workspace = state.create_context(workflow_id="software")["context_id"]
            registry = state.workspace_registry
            registry.agent_default(workspace, "codex")
            with mock.patch.object(registry, "_save_locked", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    registry.set_agent_default(workspace, "opencode")
            self.assertEqual(registry.agent_default(workspace, "other"), "codex")

    @staticmethod
    def _request(
        server: object,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object]]:
        host, port = server.server_address[:2]
        connection = http.client.HTTPConnection(host, port, timeout=2)
        try:
            connection.request(
                method,
                path,
                body=(json.dumps(payload).encode("utf-8") if payload else None),
                headers={"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            body = json.loads(response.read().decode("utf-8"))
            return response.status, body
        finally:
            connection.close()

    def test_route_can_opt_out_of_workspace_lease_validation(self) -> None:
        class RejectingWorkspaces:
            def validate(self, *_args: object) -> None:
                raise ValueError("workspace lease should not be validated")

        class CapturingTransport:
            response: object | None = None

            def read_json_body(self) -> dict[str, object]:
                return {}

            def stream_session_events(self, _session: object) -> None:
                raise AssertionError("unexpected stream")

            def stream_agent_events(self, _context_id: str) -> None:
                raise AssertionError("unexpected stream")

            def stream_artifact_events(self, _targets: object) -> None:
                raise AssertionError("unexpected stream")

            def stream_progress_events(self, *_args: object) -> None:
                raise AssertionError("unexpected stream")

            def emit_response(self, response: object) -> None:
                self.response = response

        dispatcher = RouteDispatcher()
        dispatcher.register(
            RouteDefinition(
                "POST",
                "/api/workflow/recover",
                "workflow",
                "recover",
                requires_workspace_lease=False,
            ),
            lambda _request: JsonResponse({"status": "recovered"}),
        )
        transport = CapturingTransport()
        request = RouteRequest(
            method="POST",
            path="/api/workflow/recover",
            query="workspace_id=workspace-1&connection_id=tab-a&lease_token=stale",
            services=mock.Mock(workspaces=RejectingWorkspaces()),
            config=mock.Mock(root=Path("."), state_root=Path(".")),
            transport=transport,
            operations=RouteOperations(
                service_index_factory=lambda: "",
                health_payload_factory=lambda: {},
                frontend_asset_payload_factory=lambda: [],
                file_browser_factory=lambda _path, _mode, _extension: "",
            ),
        )

        self.assertTrue(dispatcher.dispatch(request))
        self.assertIsInstance(transport.response, JsonResponse)
        assert isinstance(transport.response, JsonResponse)
        self.assertEqual(transport.response.payload, {"status": "recovered"})

    def test_workspace_routes_enforce_leases_and_switch_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = create_server(Path(tmp), port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                first_status, first = self._request(
                    server,
                    "POST",
                    "/api/contexts",
                    {"connection_id": "tab-a", "workflow_id": "software"},
                )
                workspace_id = str(first["workspace_id"])
                first_token = str(first["lease_token"])
                query = (
                    f"workspace_id={workspace_id}&connection_id=tab-a"
                    "&lease_token=wrong"
                )
                rejected_status, _rejected = self._request(
                    server,
                    "GET",
                    f"/api/project?{query}",
                )

                second_status, second = self._request(
                    server,
                    "POST",
                    "/api/contexts",
                    {"connection_id": "tab-b", "workflow_id": "software"},
                )
                second_id = str(second["workspace_id"])
                second_token = str(second["lease_token"])
                second_query = (
                    f"workspace_id={second_id}&connection_id=tab-b"
                    f"&lease_token={second_token}"
                )
                attached_status, attached = self._request(
                    server,
                    "POST",
                    f"/api/workspaces/attach?{second_query}",
                    {
                        "workspace_id": workspace_id,
                        "connection_id": "tab-b",
                        "lease_token": second_token,
                    },
                )
                first_query = (
                    f"workspace_id={workspace_id}&connection_id=tab-a"
                    f"&lease_token={first_token}"
                )
                detached_status, _detached = self._request(
                    server,
                    "POST",
                    f"/api/workspaces/detach?{first_query}",
                    {"connection_id": "tab-a", "lease_token": first_token},
                )
                new_owner_query = (
                    f"workspace_id={workspace_id}&connection_id=tab-b"
                    f"&lease_token={attached['lease_token']}"
                )
                new_owner_status, _project = self._request(
                    server,
                    "GET",
                    f"/api/project?{new_owner_query}",
                )
            finally:
                server.shutdown()
                thread.join(timeout=2)
                server.server_close()

        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertEqual(rejected_status, 409)
        self.assertEqual(attached_status, 200)
        self.assertEqual(attached["workspace_id"], workspace_id)
        self.assertEqual(detached_status, 409)
        self.assertEqual(new_owner_status, 200)

    def test_workspace_payload_lists_attached_and_detached_workspaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = ServiceState(root)
            attached = state.create_context("tab-a", "software")
            attached_id = str(attached["workspace_id"])
            state.workspace_registry.adopt_context(
                state.context_store.require(attached_id),
                name="Attached workspace",
                project_identity=str(root / "attached"),
            )
            detached = state.create_context("tab-b", "software")
            detached_id = str(detached["workspace_id"])
            state.workspace_registry.adopt_context(
                state.context_store.require(detached_id),
                name="Detached workspace",
                project_identity=str(root / "detached"),
            )
            state.workspace_registry.detach(
                detached_id,
                "tab-b",
                str(detached["lease_token"]),
            )

            payload = state.workspace_payload(workflow_id="software")

        rows = {row["workspace_id"]: row for row in payload["workspaces"]}
        self.assertTrue(rows[attached_id]["attached"])
        self.assertFalse(rows[detached_id]["attached"])

    def test_clear_route_removes_only_detached_workspaces_for_workflow(self) -> None:
        class FakeSession:
            def __init__(self) -> None:
                self.active = True

            def is_active(self) -> bool:
                return self.active

            def terminate(self) -> None:
                self.active = False

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = create_server(root, port=0)
            state = server.service_state
            self.assertIsNotNone(state)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                software = state.create_context("tab-a", "software")
                software_id = str(software["workspace_id"])
                state.workspace_registry.adopt_context(
                    state.context_store.require(software_id),
                    name="Software workspace",
                    project_identity=str(root / "software"),
                )
                session = FakeSession()
                state.context_store.require(software_id).ad_hoc_session = session
                state.workspace_registry.detach(
                    software_id,
                    "tab-a",
                    str(software["lease_token"]),
                )

                creative = state.create_context("tab-b", "creative-writing")
                creative_id = str(creative["workspace_id"])
                state.workspace_registry.adopt_context(
                    state.context_store.require(creative_id),
                    name="Creative workspace",
                    project_identity=str(root / "creative"),
                )
                state.workspace_registry.detach(
                    creative_id,
                    "tab-b",
                    str(creative["lease_token"]),
                )

                status, payload = self._request(
                    server,
                    "POST",
                    "/api/workspaces/clear?workflow_id=software",
                )
                software_status, software_payload = self._request(
                    server,
                    "GET",
                    "/api/workspaces?workflow_id=software",
                )
                creative_status, creative_payload = self._request(
                    server,
                    "GET",
                    "/api/workspaces?workflow_id=creative-writing",
                )
            finally:
                server.shutdown()
                thread.join(timeout=2)
                server.server_close()

            restored = ServiceState(root)

        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "cleared")
        self.assertEqual(payload["cleared_workspace_count"], 1)
        self.assertEqual(payload["terminated_session_count"], 1)
        self.assertFalse(session.active)
        self.assertEqual(software_status, 200)
        self.assertEqual(software_payload["workspaces"], [])
        self.assertEqual(creative_status, 200)
        self.assertEqual(
            [row["workspace_id"] for row in creative_payload["workspaces"]],
            [creative_id],
        )
        self.assertNotIn(software_id, restored.workspace_registry.records)
        self.assertIn(creative_id, restored.workspace_registry.records)

    def test_clear_route_removes_only_selected_workspaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = create_server(root, port=0)
            state = server.service_state
            self.assertIsNotNone(state)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                selected = state.create_context("tab-a", "software")
                selected_id = str(selected["workspace_id"])
                state.workspace_registry.adopt_context(
                    state.context_store.require(selected_id),
                    name="Selected workspace",
                    project_identity=str(root / "selected"),
                )
                state.workspace_registry.detach(
                    selected_id,
                    "tab-a",
                    str(selected["lease_token"]),
                )

                retained = state.create_context("tab-b", "software")
                retained_id = str(retained["workspace_id"])
                state.workspace_registry.adopt_context(
                    state.context_store.require(retained_id),
                    name="Retained workspace",
                    project_identity=str(root / "retained"),
                )
                state.workspace_registry.detach(
                    retained_id,
                    "tab-b",
                    str(retained["lease_token"]),
                )

                other_workflow = state.create_context("tab-c", "creative-writing")
                other_workflow_id = str(other_workflow["workspace_id"])
                state.workspace_registry.adopt_context(
                    state.context_store.require(other_workflow_id),
                    name="Other workflow workspace",
                    project_identity=str(root / "other-workflow"),
                )
                state.workspace_registry.detach(
                    other_workflow_id,
                    "tab-c",
                    str(other_workflow["lease_token"]),
                )

                invalid_status, invalid_payload = self._request(
                    server,
                    "POST",
                    "/api/workspaces/clear?workflow_id=software",
                    {"workspace_ids": selected_id},
                )
                status, payload = self._request(
                    server,
                    "POST",
                    "/api/workspaces/clear?workflow_id=software",
                    {"workspace_ids": [selected_id, other_workflow_id]},
                )
                software_status, software_payload = self._request(
                    server,
                    "GET",
                    "/api/workspaces?workflow_id=software",
                )
                creative_status, creative_payload = self._request(
                    server,
                    "GET",
                    "/api/workspaces?workflow_id=creative-writing",
                )
            finally:
                server.shutdown()
                thread.join(timeout=2)
                server.server_close()

        self.assertEqual(invalid_status, 400)
        self.assertIn("workspace_ids", str(invalid_payload["error"]))
        self.assertEqual(status, 200)
        self.assertEqual(payload["cleared_workspace_count"], 1)
        self.assertEqual(software_status, 200)
        self.assertEqual(
            [row["workspace_id"] for row in software_payload["workspaces"]],
            [retained_id],
        )
        self.assertEqual(creative_status, 200)
        self.assertEqual(
            [row["workspace_id"] for row in creative_payload["workspaces"]],
            [other_workflow_id],
        )

    def test_detached_project_resumes_original_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service_root = root / "service"
            project_root = root / "QFw"
            service_root.mkdir()
            project_root.mkdir()
            StateStore(project_root).init_run(run_id="run-1")

            state = ServiceState(service_root)
            first = state.create_context("tab-a", "software")
            opened = state.open_project(
                str(first["workspace_id"]),
                str(project_root),
            )
            workspace_id = str(opened["workspace_id"])
            state.workspace_registry.detach(
                workspace_id,
                "tab-a",
                str(first["lease_token"]),
            )

            second = state.create_context("tab-b", "software")
            resumed = state.open_project(
                str(second["workspace_id"]),
                str(project_root),
            )

        self.assertEqual(resumed["status"], "resumed")
        self.assertEqual(resumed["workspace_id"], workspace_id)
        self.assertEqual(resumed["active_project_root"], str(project_root.resolve()))

    def test_workspace_payload_requires_workflow_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service_root = root / "service"
            project_root = root / "QFw"
            service_root.mkdir()
            project_root.mkdir()
            StateStore(project_root).init_run(run_id="run-1")

            state = ServiceState(service_root)
            first = state.create_context("tab-a", "software")
            opened = state.open_project(
                str(first["workspace_id"]),
                str(project_root),
            )
            workspace_id = str(opened["workspace_id"])
            state.workspace_registry.detach(
                workspace_id,
                "tab-a",
                str(first["lease_token"]),
            )

            unfiltered = state.workspace_payload()
            filtered = state.workspace_payload(workflow_id="software")

        self.assertEqual(unfiltered["workspaces"], [])
        self.assertEqual(
            [workspace["workspace_id"] for workspace in filtered["workspaces"]],
            [workspace_id],
        )

    def test_attached_project_rejects_second_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service_root = root / "service"
            project_root = root / "QFw"
            service_root.mkdir()
            project_root.mkdir()
            StateStore(project_root).init_run(run_id="run-1")

            state = ServiceState(service_root)
            first = state.create_context("tab-a", "software")
            state.open_project(str(first["workspace_id"]), str(project_root))
            second = state.create_context("tab-b", "software")

            with self.assertRaisesRegex(ValueError, "already in use"):
                state.open_project(
                    str(second["workspace_id"]),
                    str(project_root),
                )

    def test_workspace_persists_namespaced_state_across_service_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            service_root = root / "service"
            project_root = root / "QFw"
            service_root.mkdir()
            project_root.mkdir()
            StateStore(project_root).init_run(run_id="run-1")

            state = ServiceState(service_root)
            created = state.create_context("tab-a", "software")
            workspace_id = str(created["workspace_id"])
            state.open_project(workspace_id, str(project_root))
            context = state.context_store.require(workspace_id)
            context.workflow("software")["custom_marker"] = "preserved"
            state.workspace_registry.save_client_state(
                workspace_id,
                {
                    "open_documents": [
                        {"label": "README", "path": "README.md"}
                    ]
                },
            )
            state.workspace_registry.detach(
                workspace_id,
                "tab-a",
                str(created["lease_token"]),
            )

            restored = ServiceState(service_root)
            payload = restored.project_payload(workspace_id)

        restored_context = restored.context_store.require(workspace_id)
        self.assertEqual(
            restored_context.workflow("software")["custom_marker"],
            "preserved",
        )
        self.assertEqual(
            payload["workspace_client_state"]["open_documents"][0]["path"],
            "README.md",
        )

    def test_exclusive_lease_expires_and_allows_new_attachment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            state.workspace_registry.lease_seconds = 0.01
            created = state.create_context("tab-a", "software")
            workspace_id = str(created["workspace_id"])
            first_token = str(created["lease_token"])
            time.sleep(0.02)

            attached = state.workspace_registry.attach(workspace_id, "tab-b")

            with self.assertRaisesRegex(ValueError, "not attached"):
                state.workspace_registry.heartbeat(
                    workspace_id,
                    "tab-a",
                    first_token,
                )

        self.assertTrue(attached["lease_token"])
        self.assertEqual(attached["connection_count"], 1)

    def test_expired_lease_rejects_stale_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            state.workspace_registry.lease_seconds = 0.01
            created = state.create_context("tab-a", "software")
            workspace_id = str(created["workspace_id"])
            lease_token = str(created["lease_token"])
            time.sleep(0.02)

            state.workspace_registry.list_detached(workflow_id="software")
            record = state.workspace_registry.require_record(workspace_id)
            self.assertNotIn("tab-a", record.connections)

            with self.assertRaisesRegex(ValueError, "not attached"):
                state.workspace_registry.validate(
                    workspace_id,
                    "tab-a",
                    lease_token,
                )

    def test_exclusive_attachment_takes_over_active_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            first = state.create_context("tab-a", "software")
            second = state.create_context("tab-b", "software")
            workspace_id = str(first["workspace_id"])
            first_token = str(first["lease_token"])

            attached = state.workspace_registry.switch(
                str(second["workspace_id"]),
                workspace_id,
                "tab-b",
                str(second["lease_token"]),
            )
            record = state.workspace_registry.require_record(workspace_id)

            with self.assertRaisesRegex(ValueError, "not attached"):
                state.workspace_registry.heartbeat(
                    workspace_id,
                    "tab-a",
                    first_token,
                )
            renewed = state.workspace_registry.heartbeat(
                workspace_id,
                "tab-b",
                str(attached["lease_token"]),
            )

        self.assertNotIn("tab-a", record.connections)
        self.assertIn("tab-b", record.connections)
        self.assertEqual(renewed["connection_count"], 1)

    def test_shared_singleton_accepts_multiple_connections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = ServiceState(Path(tmp))
            first = state.create_context("tab-a", "software")
            workspace, token_a, created = (
                state.workspace_registry.resolve_shared_singleton(
                    str(first["workspace_id"]),
                    workflow_id="better-planned-family",
                    owner_key="actor-1",
                    name="Better Planned",
                    connection_id="tab-a",
                )
            )
            second = state.create_context("tab-b", "software")
            same_workspace, token_b, created_again = (
                state.workspace_registry.resolve_shared_singleton(
                    str(second["workspace_id"]),
                    workflow_id="better-planned-family",
                    owner_key="actor-1",
                    name="Better Planned",
                    connection_id="tab-b",
                )
            )
            metadata = state.workspace_registry.metadata(workspace.context_id)

        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(same_workspace.context_id, workspace.context_id)
        self.assertNotEqual(token_a, token_b)
        self.assertEqual(metadata["connection_count"], 2)

        first_state = state.workspace_registry.connection_state(
            workspace.context_id,
            "tab-a",
            "better-planned",
        )
        second_state = state.workspace_registry.connection_state(
            workspace.context_id,
            "tab-b",
            "better-planned",
        )
        first_state["selected_account"] = "family-a"
        second_state["selected_account"] = "family-b"
        self.assertEqual(first_state["selected_account"], "family-a")
        self.assertEqual(second_state["selected_account"], "family-b")

        with self.assertRaisesRegex(ValueError, "workflow authentication"):
            state.workspace_registry.switch(
                workspace.context_id,
                workspace.context_id,
                "tab-a",
                token_a,
            )

    def test_agent_process_cannot_attach_to_another_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project_root = root / "QFw"
            project_root.mkdir()
            StateStore(project_root).init_run(run_id="run-1")
            state = ServiceState(root)
            first = state.create_context()
            second = state.create_context()
            state.open_project(str(first["workspace_id"]), str(project_root))
            controller = state.workflow_controller("software")
            with mock.patch("electroboy.service.AgentSession.start"):
                session, _started = controller.start_ad_hoc_agent(
                    str(first["workspace_id"])
                )

            with self.assertRaises(AgentSessionError):
                state.attach_session(
                    str(second["workspace_id"]),
                    session.session_id,
                )

    def test_process_without_workspace_identity_is_not_restored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            records = root / ".electroboy" / "service" / "sessions.json"
            records.parent.mkdir(parents=True)
            records.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "sessions": [
                            {
                                "backend": "tmux",
                                "session_id": "orphan",
                                "tmux_session": "electroboy-orphan",
                                "command": ["codex"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch(
                    "electroboy.service.app.shutil.which",
                    return_value="/usr/bin/tmux",
                ),
                mock.patch(
                    "electroboy.service.app._tmux_has_session",
                    return_value=True,
                ),
                mock.patch(
                    "electroboy.service.TmuxAgentSession.attach_existing"
                ) as attach_existing,
            ):
                state = ServiceState(root, session_backend="tmux")

        attach_existing.assert_not_called()
        self.assertEqual(state.context_store.contexts, {})


if __name__ == "__main__":
    unittest.main()
