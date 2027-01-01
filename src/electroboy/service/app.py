"""Local browser service for ElectroBoy."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .. import __version__
from ..ide import IDEEditorContext, IDELocation
from ..ide.service import IDEService
from ..models import utc_now
from ..state_store import StateError
from .context import BrowserContext, ContextStore
from .file_watch import file_signature as _file_signature
from .frontend import (
    SERVICE_STATIC_ROUTE_PREFIX,
    frontend_asset_payload,
    read_service_binary_asset,
    read_service_text_asset,
    render_service_index,
    service_asset_content_type,
    with_theme_assets,
)
from .frontend_debug import append_frontend_debug_payload
from .http import (
    byte_range,
    BinaryResponse,
    HtmlResponse,
    JsonResponse,
    ServiceResponse,
    StreamResponse,
    TextResponse,
)
from .live_transport import (
    LiveTransportSession,
    WebSocketConnection,
    configure_websocket_socket,
    validate_websocket_origin,
    websocket_accept_value,
    websocket_server_address,
    websocket_upgrade_requested,
)
from .progress_events import progress_issue_events
from .recent_projects import (
    recent_project_entries as _recent_project_entries,
)
from .registry import (
    ModuleRegistry,
    WorkflowDefinition,
    WorkflowRegistry,
    build_module_registry,
    build_workflow_registry,
    installed_workflow_factories,
)
from .agent_backend import AgentBackend, AgentSelection, migrate_agent_selection
from .agent_migration import migrate_workspace_sessions, write_json_atomic
from .routes import RouteOperations, RouteRequest, build_route_dispatcher
from .services import build_service_services
from .session_tree import reconcile_child_records, stop_sessions, termination_order
from .sessions import (
    SESSION_BACKEND_PTY,
    SESSION_BACKEND_TMUX,
    AgentSession,
    AgentSessionError,
    TmuxAgentSession,
    normalize_session_name,
    _agent_process_env,
    _normalize_session_backend,
    _session_backend_from_env,
    _subprocess_output_text,
    _tmux_has_session,
)
from .workflow_config import (
    configured_workflows,
    workflow_config_payload,
)
from .workspaces import WorkspaceRegistry

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SPLASH_IMAGE_ROUTE = "/assets/electroboy-splash-16x9.png"
CREATIVE_SPLASH_IMAGE_ROUTE = "/assets/electroboy-splash-creative-writing-16x9.png"
SPLASH_IMAGE_PACKAGE = "electroboy"
SPLASH_IMAGE_RESOURCE = "electroboy-splash-16x9.png"
CREATIVE_SPLASH_IMAGE_RESOURCE = "electroboy-splash-creative-writing-16x9.png"
SERVICE_SESSION_RECORDS_RELATIVE_PATH = (
    Path(".electroboy") / "service" / "sessions.json"
)
SERVICE_SESSION_TRANSCRIPTS_RELATIVE_DIR = (
    Path(".electroboy") / "service" / "session-transcripts"
)
SESSION_EVENT_REPLAY_LIMIT = 300
SESSION_EVENT_REPLAY_CHAR_LIMIT = 250_000


INDEX_HTML_TEMPLATE = read_service_text_asset("index.html")


def _render_service_text_asset(name: str) -> str:
    return _apply_service_asset_replacements(read_service_text_asset(name))


def _apply_service_asset_replacements(text: str) -> str:
    return (
        text.replace("__SPLASH_IMAGE_ROUTE__", SPLASH_IMAGE_ROUTE)
        .replace("__CREATIVE_SPLASH_IMAGE_ROUTE__", CREATIVE_SPLASH_IMAGE_ROUTE)
    )


def _optional_service_text_asset(name: str) -> str:
    try:
        return _apply_service_asset_replacements(read_service_text_asset(name))
    except FileNotFoundError:
        return ""


INDEX_PAGE_HTML = _apply_service_asset_replacements(
    render_service_index(INDEX_HTML_TEMPLATE)
)
INDEX_HTML = "\n".join(
    [
        INDEX_PAGE_HTML,
        read_service_text_asset("css/shell.css"),
        read_service_text_asset("js/core/registry.js"),
        _optional_service_text_asset("js/modules/agent-pane-tools.js"),
        _optional_service_text_asset("js/modules/agent-sessions.js"),
        _optional_service_text_asset("js/modules/agenda.js"),
        _optional_service_text_asset("js/modules/assignments.js"),
        _optional_service_text_asset("js/modules/calendar.js"),
        _optional_service_text_asset("js/modules/documents.js"),
        _optional_service_text_asset("js/modules/binder.js"),
        _optional_service_text_asset("js/modules/corkboard.js"),
        _optional_service_text_asset("js/modules/file-browser.js"),
        _optional_service_text_asset("js/modules/progress.js"),
        _optional_service_text_asset("js/modules/project-shell.js"),
        _render_service_text_asset("js/core/runtime.js"),
    ]
)

PANE_WINDOW_HTML = read_service_text_asset("pane-window.html")


def pane_window_html(
    kind: str,
    workflow_registry: WorkflowRegistry | None = None,
) -> str:
    module_registry = (
        workflow_registry.modules if workflow_registry is not None else None
    )
    page = render_service_index(
        PANE_WINDOW_HTML,
        module_registry,
        workflow_registry,
    )
    return page.replace("__PANE_KIND__", json.dumps(kind))


FILE_BROWSER_WINDOW_HTML = read_service_text_asset("file-browser.html")


def _new_file_extension(value: str = "") -> str:
    requested = str(value or "").strip()
    if not requested:
        return ""
    if "/" in requested or "\\" in requested:
        return ""
    extension = requested if requested.startswith(".") else f".{requested}"
    allowed = set(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
    )
    if len(extension) > 80 or any(
        character not in allowed for character in extension
    ):
        return ""
    return extension


def file_browser_window_html(
    initial_path: str,
    mode: str = "project",
    new_extension: str = "",
) -> str:
    valid_modes = {
        "link",
        "document",
        "document-new",
        "file-open",
        "folder-open",
        "file-new",
        "project-new",
    }
    select_mode = mode if mode in valid_modes else "project"
    return (
        FILE_BROWSER_WINDOW_HTML.replace(
            "__INITIAL_PATH__",
            json.dumps(initial_path),
        )
        .replace("__SELECT_MODE__", json.dumps(select_mode))
        .replace(
            "__NEW_FILE_EXTENSION__",
            json.dumps(_new_file_extension(new_extension)),
        )
    )


def _ide_optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _write_editor_context(
    project_root: Path,
    editor_context: IDEEditorContext | None,
) -> None:
    path = project_root / ".electroboy" / "ide" / "editor-context.json"
    if editor_context is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(
            {"schema_version": 1, **editor_context.payload()},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


@dataclass
class ServiceState:
    root: Path
    state_root: Path | None = None
    session_backend: str = SESSION_BACKEND_PTY
    workflow_registry: WorkflowRegistry | None = None
    context_store: ContextStore = field(default_factory=ContextStore)
    workspace_registry: WorkspaceRegistry = field(init=False)
    workflow_controllers: dict[str, Any] = field(
        init=False,
        default_factory=dict,
    )
    ide_service: IDEService = field(init=False)
    agent_backend: AgentBackend = field(init=False)

    @property
    def lock(self) -> threading.RLock:
        return self.context_store.lock

    @property
    def contexts(self) -> dict[str, BrowserContext]:
        return self.context_store.contexts

    def __post_init__(self) -> None:
        self.agent_backend = AgentBackend(
            self.lock, self._backend_roots,
            Path(self.state_root or self.root).resolve() / ".electroboy/service/agent-backend.json",
            Path(self.state_root or self.root).resolve() / "config/harness.yaml",
        )
        self.root = self.root.resolve()
        self.state_root = Path(self.state_root or self.root).resolve()
        self.workspace_registry = WorkspaceRegistry(
            self.state_root,
            self.context_store,
        )
        self.ide_service = IDEService(context_callback=self._record_ide_context)
        self.session_backend = _normalize_session_backend(self.session_backend)
        if self.workflow_registry is None:
            module_registry = build_module_registry()
            self.workflow_registry = build_workflow_registry(module_registry)
        self.bind_workflow_registry(self.workflow_registry)
        (self.state_root / SERVICE_SESSION_TRANSCRIPTS_RELATIVE_DIR).mkdir(
            parents=True,
            exist_ok=True,
        )
        records = _load_service_session_records(self.state_root)
        if reconcile_child_records(records["sessions"]):
            _save_service_session_records(self.state_root, records)
        if self.session_backend == SESSION_BACKEND_TMUX:
            self._restore_tmux_sessions()

    def workflow_controller(self, workflow_id: str) -> Any:
        """Create executable workflow behavior on first use and cache it."""
        with self.lock:
            existing = self.workflow_controllers.get(workflow_id)
            if existing is not None:
                return existing
            if self.workflow_registry is None:
                raise StateError("workflow registry is not configured")
            try:
                workflow = self.workflow_registry.get(workflow_id)
            except KeyError as error:
                raise StateError(f"unknown workflow: {workflow_id}") from error
            if workflow.controller_factory is None:
                raise StateError(
                    f"workflow has no executable controller: {workflow_id}"
                )
            controller = workflow.controller_factory(
                build_service_services(self, self.workflow_registry)
            )
            if controller.workflow_id != workflow.id:
                raise ValueError(
                    "workflow controller id does not match its definition: "
                    f"{controller.workflow_id} != {workflow.id}"
                )
            self.workflow_controllers[workflow_id] = controller
            return controller

    def bind_workflow_registry(self, registry: WorkflowRegistry) -> None:
        """Replace definitions and release lazily created controllers."""
        with self.lock:
            previous = tuple(self.workflow_controllers.values())
            self.workflow_registry = registry
            self.workflow_controllers = {}
        _close_workflow_controllers(previous)

    def close_workflow_controllers(self) -> None:
        with self.lock:
            controllers = tuple(self.workflow_controllers.values())
            self.workflow_controllers = {}
        _close_workflow_controllers(controllers)

    def provider_history(
        self, root: Path, kind: str, scope_key: str = "", *, provider: str = "",
    ):
        entries = []
        for record in _load_service_session_records(self.state_root).get(
            "sessions", []
        ):
            metadata = record.get("metadata") or {}
            if (
                (provider and metadata.get("provider") != provider)
                or record.get("kind") != kind
            ):
                continue
            if Path(str(record.get("cwd") or ".")).resolve() != root.resolve():
                continue
            if scope_key and metadata.get("creative_scope_key") != scope_key:
                continue
            provider_id = str(metadata.get("provider_session_id") or "")
            if provider_id:
                entries.append(
                    {
                        **record,
                        **metadata,
                        "provider_session_id": provider_id,
                        "electroboy_session_id": record["session_id"],
                        "title": record.get("name") or record.get("label"),
                        "resumable": True,
                        "status": "completed",
                    }
                )
        return entries

    def _backend_roots(self):
        return {
            self.root,
            *(
                context.active_project_root
                for context in self.contexts.values()
                if context.active_project_root
            ),
        }

    def _prepare_session_locked(
        self,
        context: BrowserContext,
        session: AgentSession,
        selection: AgentSelection | None = None,
    ) -> AgentSession:
        if self.session_backend == SESSION_BACKEND_TMUX and not isinstance(
            session,
            TmuxAgentSession,
        ):
            session = TmuxAgentSession.from_agent_session(session)
        if session.kind != "project-shell":
            if selection is None:
                raise AgentSessionError("Agent selection is required.")
            self.agent_backend.prepare_selection(session, selection)
        session.persist_to(
            context_id=context.context_id,
            transcript_path=_service_session_transcript_path(
                self.state_root,
                session.session_id,
            ),
            on_status_changed=self._record_session_status,
        )
        _upsert_service_session_record(
            self.state_root,
            _service_session_record(self.state_root, context, session),
        )
        return session

    def _record_session_locked(
        self,
        context: BrowserContext,
        session: AgentSession,
    ) -> None:
        _upsert_service_session_record(
            self.state_root,
            _service_session_record(self.state_root, context, session),
        )

    def _record_session_status(self, session: AgentSession) -> None:
        try:
            with self.lock:
                context = self.contexts.get(str(session.context_id or ""))
                if context is not None:
                    self._record_session_locked(context, session)
        finally:
            if session.status in {"completed", "terminated"} and not session.stopping:
                self._terminate_sessions([session])

    def _restore_tmux_sessions(self) -> None:
        if shutil.which("tmux") is None:
            return
        records = _load_service_session_records(self.state_root)
        restored_sessions: list[TmuxAgentSession] = []
        with self.lock:
            for entry in records.get("sessions", []):
                if not isinstance(entry, dict):
                    continue
                if str(entry.get("backend") or "") != SESSION_BACKEND_TMUX:
                    continue
                session_id = str(entry.get("session_id") or "").strip()
                tmux_name = str(entry.get("tmux_session") or "").strip()
                if not session_id or not tmux_name or not _tmux_has_session(tmux_name):
                    continue
                workspace_id = str(entry.get("workspace_id") or "").strip()
                context_id = workspace_id or str(
                    entry.get("context_id") or ""
                ).strip()
                if not context_id:
                    continue
                context = self.context_store.get(context_id)
                if workspace_id and context is None:
                    continue
                context = context or self.context_store.get_or_create(context_id)
                activation_root = str(entry.get("activation_root") or "").strip()
                active_root = str(entry.get("active_project_root") or "").strip()
                context.activation_root = (
                    Path(activation_root) if activation_root else None
                )
                context.active_project_root = Path(active_root) if active_root else None
                context.project_mode = str(entry.get("project_mode") or "project")
                context.workflow_id = (
                    "creative-writing"
                    if context.project_mode == "creative"
                    else "software"
                )
                context.active_repository_name = (
                    str(entry.get("active_repository_name"))
                    if entry.get("active_repository_name")
                    else None
                )
                self.workspace_registry.adopt_context(
                    context,
                    name=(
                        Path(active_root).name
                        if active_root
                        else Path(activation_root).name
                        if activation_root
                        else "Restored workspace"
                    ),
                    project_identity=active_root or activation_root,
                )
                command = [
                    str(item)
                    for item in entry.get("command", [])
                    if isinstance(item, str)
                ]
                if not command:
                    continue
                cwd = str(entry.get("cwd") or active_root or self.root)
                session = TmuxAgentSession(
                    command=command,
                    cwd=Path(cwd),
                    session_id=session_id,
                    label=str(entry.get("label") or "agent"),
                    name=str(entry.get("name") or ""),
                    kind=str(entry.get("kind") or "agent"),
                    interactive=bool(entry.get("interactive", True)),
                    metadata=(
                        entry.get("metadata")
                        if isinstance(entry.get("metadata"), dict)
                        else None
                    ),
                    tmux_name=tmux_name,
                )
                session.persist_to(
                    context_id=context.context_id,
                    transcript_path=_service_session_transcript_path(
                        self.state_root,
                        session.session_id,
                    ),
                )
                self._attach_session_locked(context, session)
                if session.kind != "project-shell" and not session.metadata.get(
                    "parent_session_id"
                ):
                    context.selected_session_id = session.session_id
                restored_sessions.append(session)
        for session in restored_sessions:
            session.on_status_changed = self._record_session_status
            session.attach_existing()
        for context in list(self.contexts.values()):
            live = {
                s.session_id for s in self._context_sessions_locked(context)
                if s.is_active()
            }
            self._terminate_sessions([
                child for child in list(context.child_sessions.values())
                if child.metadata.get("parent_session_id") not in live
                or child.metadata.get("stop_requested")
            ])

    def create_context(
        self,
        connection_id: str = "",
        workflow_id: str = "",
    ) -> dict[str, object]:
        workflows = self.workflow_registry.values() if self.workflow_registry else ()
        workflow_ids = {workflow.id for workflow in workflows}
        workflow_id = workflow_id if workflow_id in workflow_ids else (
            "software"
            if "software" in workflow_ids
            else (workflows[0].id if workflows else "")
        )
        context, lease_token = self.workspace_registry.create_draft(
            workflow_id=workflow_id,
            connection_id=connection_id,
        )
        return {
            **self.project_payload(context.context_id),
            "status": "created",
            "lease_token": lease_token,
        }

    def project_payload(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            active_project_root = context.active_project_root
            workflow_id = context.workflow_id
            if active_project_root is not None:
                self._upgrade_workspace_agent_state(context, active_project_root)
        payload = project_payload(
            self.root,
            context,
            active_project_root,
            state_root=self.state_root,
        )
        controller = self.workflow_controllers.get(workflow_id)
        extension = getattr(controller, "project_payload_extension", None)
        if callable(extension):
            payload.update(extension(context_id))
        try:
            payload.update(self.workspace_registry.metadata(context_id))
            payload["workspace_client_state"] = (
                self.workspace_registry.client_state(context_id)
            )
        except KeyError:
            pass
        self.workspace_registry.persist(context_id)
        return payload

    def _upgrade_workspace_agent_state(
        self, context: BrowserContext, project_root: Path,
    ) -> None:
        """Normalize legacy agent data once when opening a workspace project."""
        root = project_root.expanduser().resolve()
        state = context.module("agent_backend")
        if state.get("history_version") == 1 and state.get("history_project") == str(root):
            return
        self.workspace_registry.agent_default(context.context_id, self.agent_backend.binary)
        migrate_workspace_sessions(
            _service_session_records_path(self.state_root), context.context_id, root,
        )
        controller = self.workflow_controller(context.workflow_id)
        upgrade = getattr(controller, "upgrade_agent_history", None)
        if callable(upgrade):
            upgrade(root)
        for session in self._context_process_sessions_locked(context):
            if session.kind != "project-shell":
                session.metadata = migrate_agent_selection(session.metadata)
        previous_version = state.get("history_version")
        previous_project = state.get("history_project")
        state.update({"history_version": 1, "history_project": str(root)})
        try:
            self.workspace_registry.persist(context.context_id)
        except Exception:
            if previous_version is None:
                state.pop("history_version", None)
            else:
                state["history_version"] = previous_version
            if previous_project is None:
                state.pop("history_project", None)
            else:
                state["history_project"] = previous_project
            raise

    def workspace_payload(
        self,
        *,
        workflow_id: str = "",
    ) -> dict[str, object]:
        if not workflow_id.strip():
            return {"workspaces": []}
        rows = self.workspace_registry.list_attachable(workflow_id=workflow_id)
        for row in rows:
            workspace_id = str(row.get("workspace_id") or "")
            context = self.context_store.get(workspace_id)
            if context is None:
                continue
            row["workflow_stage"] = context.workflow_stage or "project"
            row["running_agent_count"] = sum(
                1
                for session in self._context_process_sessions_locked(context)
                if session.is_active()
            )
        return {"workspaces": rows}

    def clear_workspaces(
        self,
        workflow_id: str,
        workspace_ids: list[str] | None = None,
    ) -> dict[str, object]:
        with self.lock:
            contexts = self.workspace_registry.clear_detached(
                workflow_id=workflow_id,
                workspace_ids=workspace_ids,
            )
            sessions = [
                session
                for context in contexts
                for session in self._context_process_sessions_locked(context)
            ]
        terminated_count = sum(1 for session in sessions if session.is_active())
        self._terminate_sessions(sessions)
        return {
            "status": "cleared",
            "cleared_workspace_count": len(contexts),
            "terminated_session_count": terminated_count,
        }

    def attach_workspace(
        self,
        current_workspace_id: str,
        target_workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        attachment = self.workspace_registry.switch(
            current_workspace_id,
            target_workspace_id,
            connection_id,
            lease_token,
        )
        return {
            **self.project_payload(target_workspace_id),
            "status": "attached",
            "lease_token": attachment["lease_token"],
        }

    def detach_workspace(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        return self.workspace_registry.detach(
            workspace_id,
            connection_id,
            lease_token,
        )

    def heartbeat_workspace(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        return self.workspace_registry.heartbeat(
            workspace_id,
            connection_id,
            lease_token,
        )

    def project_mode(self, context_id: str) -> str:
        with self.lock:
            context = self._context_locked(context_id)
            return context.project_mode

    def workflow_payload(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            active_project_root = context.active_project_root
            workflow_id = context.workflow_id
        controller = self.workflow_controllers.get(workflow_id)
        payload_factory = getattr(controller, "workflow_payload", None)
        if callable(payload_factory):
            return payload_factory(context_id)
        workflow = (
            self.workflow_registry.get(workflow_id)
            if self.workflow_registry is not None and workflow_id
            else None
        )
        return workflow_payload(active_project_root, workflow)

    def workflow_context_state(
        self,
        context_id: str,
        workflow_id: str,
    ) -> dict[str, object]:
        """Return state isolated to one registered workflow."""

        if self.workflow_registry is None:
            raise StateError("workflow registry is not configured")
        self.workflow_registry.get(workflow_id)
        with self.lock:
            return self._context_locked(context_id).workflow(workflow_id)

    def module_context_state(
        self,
        context_id: str,
        module_id: str,
    ) -> dict[str, object]:
        """Return state under a module's declared namespace."""

        if self.workflow_registry is None:
            raise StateError("workflow registry is not configured")
        module = self.workflow_registry.modules.get(module_id)
        namespace = module.state_namespace or module.id
        with self.lock:
            return self._context_locked(context_id).module(namespace)

    def project_status_payload(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            command_root = self._command_root_locked(context)
        if command_root is None:
            raise StateError("activate a project first")
        output, ok = _status_snapshot(command_root)
        return {
            "ok": ok,
            "output": output,
        }

    def create_feature_collection(
        self,
        context_id: str,
        name: str,
    ) -> dict[str, object]:
        return self.workflow_controller("software").create_feature_collection(
            context_id,
            name,
        )

    def switch_feature_collection(
        self,
        context_id: str,
        collection_id: str,
    ) -> dict[str, object]:
        return self.workflow_controller("software").switch_feature_collection(
            context_id,
            collection_id,
        )

    def start_feature_work_item(
        self,
        context_id: str,
        *,
        title: str,
        feature_name: str | None = None,
        collection_id: str | None = None,
        parent_slug: str | None = None,
        branch: bool = False,
        stash_subrepo_changes: bool = False,
    ) -> dict[str, object]:
        return self.workflow_controller("software").start_feature_work_item(
            context_id,
            title=title,
            feature_name=feature_name,
            collection_id=collection_id,
            parent_slug=parent_slug,
            branch=branch,
            stash_subrepo_changes=stash_subrepo_changes,
        )

    def switch_feature_work_item(
        self,
        context_id: str,
        slug: str,
    ) -> dict[str, object]:
        return self.workflow_controller("software").switch_feature_work_item(
            context_id,
            slug,
        )

    def start_bug_work_item(
        self,
        context_id: str,
        *,
        issue_reference: str,
        branch: bool = False,
        stash_subrepo_changes: bool = False,
    ) -> dict[str, object]:
        return self.workflow_controller("software").start_bug_work_item(
            context_id,
            issue_reference=issue_reference,
            branch=branch,
            stash_subrepo_changes=stash_subrepo_changes,
        )

    def switch_bug_work_item(
        self,
        context_id: str,
        slug: str,
    ) -> dict[str, object]:
        return self.workflow_controller("software").switch_bug_work_item(
            context_id,
            slug,
        )

    def select_workflow_stage(
        self,
        context_id: str,
        stage: str,
    ) -> dict[str, object]:
        with self.lock:
            workflow_id = self._context_locked(context_id).workflow_id
        controller = self.workflow_controller(workflow_id)
        select_stage = getattr(controller, "select_workflow_stage", None)
        if not callable(select_stage):
            raise StateError(
                f"workflow does not support stage selection: {workflow_id}"
            )
        return select_stage(context_id, stage)

    def approve_requirements(
        self,
        context_id: str,
        *,
        skip_approval: bool = False,
    ) -> dict[str, object]:
        return self.workflow_controller("software").approve_requirements(
            context_id,
            skip_approval=skip_approval,
        )

    def open_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("software").open_project(context_id, path)

    def create_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("software").create_project(context_id, path)

    def open_creative_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("creative-writing").open_creative_project(
            context_id,
            path,
        )

    def create_creative_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("creative-writing").create_creative_project(
            context_id,
            path,
        )

    def open_meta_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("software").open_meta_project(
            context_id,
            path,
        )

    def create_meta_project(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("software").create_meta_project(
            context_id,
            path,
        )

    def add_meta_repository(self, context_id: str, path: str) -> dict[str, object]:
        return self.workflow_controller("software").add_meta_repository(
            context_id,
            path,
        )

    def start_meta_repository(self, context_id: str, repository: str) -> dict[str, object]:
        return self.workflow_controller("software").start_meta_repository(
            context_id,
            repository,
        )

    def remove_meta_repository(self, context_id: str, repository: str) -> dict[str, object]:
        return self.workflow_controller("software").remove_meta_repository(
            context_id,
            repository,
        )

    def deactivate_project(
        self,
        context_id: str,
        *,
        terminate_agents: bool = False,
    ) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            sessions = self._context_process_sessions_locked(context)
            active_sessions = [session for session in sessions if session.is_active()]
            if active_sessions and not terminate_agents:
                active_labels = ", ".join(
                    _session_display_label(session) for session in active_sessions[:3]
                )
                extra = "" if len(active_sessions) <= 3 else "..."
                raise AgentSessionError(
                    "deactivation would terminate active agent sessions: "
                    f"{active_labels}{extra}"
                )
        self._terminate_sessions(sessions)
        self.ide_service.stop(context_id, "project deactivated")
        with self.lock:
            context = self._context_locked(context_id)
            context.reset_project(
                workflow_id=context.workflow_id,
                project_mode="none",
                activation_root=None,
                active_project_root=None,
            )
            self.workspace_registry.close(context_id)
        return {
            **project_payload(
                self.root,
                context,
                None,
                state_root=self.state_root,
            ),
            "status": "deactivated",
        }

    def ide_runtime_status(self) -> dict[str, object]:
        return self.ide_service.runtime_status()

    def install_ide_runtime(self) -> dict[str, object]:
        return self.ide_service.install()

    def start_ide(self, context_id: str) -> dict[str, object]:
        return self.ide_service.start(
            context_id,
            self.active_project_root(context_id),
        )

    def ide_status(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            project_root = context.active_project_root
        return self.ide_service.status(context_id, project_root)

    def stop_ide(
        self,
        context_id: str,
        reason: str = "requested",
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.stop(context_id, reason)

    def open_ide_location(
        self,
        context_id: str,
        location: dict[str, object],
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.open_location(
            context_id,
            IDELocation(
                path=str(location.get("path") or ""),
                line=_ide_optional_int(location.get("line")),
                column=_ide_optional_int(location.get("column")),
                end_line=_ide_optional_int(location.get("end_line")),
                end_column=_ide_optional_int(location.get("end_column")),
                symbol=str(location.get("symbol") or "") or None,
            ),
        )

    def ide_diagnostics(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.diagnostics(context_id)

    def record_ide_input_event(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.record_input_event(context_id, payload)

    def set_ide_color_scheme(
        self, context_id: str, theme: dict[str, object]
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.set_color_scheme(context_id, theme)

    def ide_configuration(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.configuration_status(context_id)

    def configure_ide(
        self,
        context_id: str,
        values: dict[str, object],
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.configure(context_id, values)

    def ide_network_status(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.network_status(context_id)

    def configure_ide_network(
        self,
        context_id: str,
        *,
        mode: str,
        rules: object,
        temporary_rules: object,
        audit_acknowledged: bool,
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.configure_network(
            context_id,
            mode=mode,
            rules=rules,
            temporary_rules=temporary_rules,
            audit_acknowledged=audit_acknowledged,
        )

    def clear_ide_network_events(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.clear_network_events(context_id)

    def record_ide_csp_violation(
        self,
        context_id: str,
        payload: object,
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.record_csp_violation(payload, context_id)

    def ide_editor_context(self, context_id: str) -> dict[str, object] | None:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.editor_context(context_id)

    def ide_neovim_status(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.neovim_status()

    def launch_ide_neovim(self, context_id: str) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.launch_neovim(context_id)

    def configure_ide_neovim(
        self,
        context_id: str,
        *,
        enabled: bool,
        executable: str,
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.configure_neovim(
            enabled=enabled,
            executable=executable,
        )

    def _record_ide_context(
        self,
        context_id: str,
        editor_context: IDEEditorContext | None,
    ) -> None:
        with self.lock:
            context = self.contexts.get(context_id)
            if context is None:
                return
            context.editor_context = editor_context
            project_root = context.active_project_root
        if project_root is not None:
            _write_editor_context(project_root, editor_context)

    def attach_ide_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.attach_view(context_id, view_id)

    def detach_ide_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]:
        with self.lock:
            self._context_locked(context_id)
        return self.ide_service.detach_view(context_id, view_id)

    def start_requirements_agent(
        self,
        context_id: str,
        *,
        allow_stage_reopen: bool = False,
        session_id: str = "",
        provider_session_id: str = "",
        name: str = "",
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").start_requirements_agent(
            context_id,
            allow_stage_reopen=allow_stage_reopen,
            session_id=session_id,
            provider_session_id=provider_session_id,
            name=name,
            agent_binary=agent_binary,
        )

    def restart_requirements_agent(
        self,
        context_id: str,
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").restart_requirements_agent(
            context_id
        )

    def complete_requirements_agent(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("software").complete_requirements_agent(
            context_id
        )

    def skip_requirements_agent(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("software").skip_requirements_agent(context_id)

    def start_design_agent(
        self,
        context_id: str,
        *,
        allow_stage_reopen: bool = False,
        session_id: str = "",
        provider_session_id: str = "",
        name: str = "",
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").start_design_agent(
            context_id,
            allow_stage_reopen=allow_stage_reopen,
            session_id=session_id,
            provider_session_id=provider_session_id,
            name=name,
            agent_binary=agent_binary,
        )

    def restart_design_agent(
        self,
        context_id: str,
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").restart_design_agent(context_id)

    def complete_design_agent(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("software").complete_design_agent(context_id)

    def start_design_review_agent(
        self,
        context_id: str,
        *,
        force: bool = False,
        allow_stage_reopen: bool = False,
        interactive: bool = False,
        session_id: str = "",
        provider_session_id: str = "",
        name: str = "",
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").start_design_review_agent(
            context_id,
            force=force,
            allow_stage_reopen=allow_stage_reopen,
            interactive=interactive,
            session_id=session_id,
            provider_session_id=provider_session_id,
            name=name,
            agent_binary=agent_binary,
        )

    def restart_design_review_agent(
        self,
        context_id: str,
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").restart_design_review_agent(
            context_id
        )

    def start_documentation_agent(
        self,
        context_id: str,
        *,
        interactive: bool = True,
        target: str | None = None,
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").start_documentation_agent(
            context_id,
            interactive=interactive,
            target=target,
            agent_binary=agent_binary,
        )

    def initialize_creative_workspace(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller(
            "creative-writing"
        ).initialize_creative_workspace(context_id)

    def creative_tree(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("creative-writing").creative_tree(context_id)

    def create_creative_folder(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").create_creative_folder(
            context_id,
            relative_path,
        )

    def create_creative_document(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").create_creative_document(
            context_id,
            relative_path,
        )

    def create_creative_corkboard(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").create_creative_corkboard(
            context_id,
            relative_path,
        )

    def rename_creative_entry(
        self,
        context_id: str,
        relative_path: str,
        new_name: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").rename_creative_entry(
            context_id,
            relative_path,
            new_name,
        )

    def delete_creative_entry(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").delete_creative_entry(
            context_id,
            relative_path,
        )

    def move_creative_entry(
        self,
        context_id: str,
        relative_path: str,
        destination_folder: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").move_creative_entry(
            context_id,
            relative_path,
            destination_folder,
        )

    def restore_creative_trash_entry(
        self,
        context_id: str,
        trash_id: str,
    ) -> dict[str, object]:
        return self.workflow_controller(
            "creative-writing"
        ).restore_creative_trash_entry(context_id, trash_id)

    def permanently_delete_creative_trash_entry(
        self,
        context_id: str,
        trash_id: str,
    ) -> dict[str, object]:
        return self.workflow_controller(
            "creative-writing"
        ).permanently_delete_creative_trash_entry(context_id, trash_id)

    def empty_creative_trash(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("creative-writing").empty_creative_trash(
            context_id
        )

    def set_creative_folder_color(
        self,
        context_id: str,
        relative_path: str,
        color: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").set_creative_folder_color(
            context_id,
            relative_path,
            color,
        )

    def creative_scratchpad(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("creative-writing").creative_scratchpad(
            context_id
        )

    def save_creative_scratchpad(
        self,
        context_id: str,
        markdown: str,
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").save_creative_scratchpad(
            context_id,
            markdown,
        )

    def save_creative_corkboard(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").save_creative_corkboard(
            context_id,
            payload,
        )

    def creative_agent_sessions(
        self,
        context_id: str,
        *,
        scope: str = "",
        active_document: str | None = None,
        active_target: dict[str, object] | None = None,
        agent_binary: str = "",
    ) -> dict[str, object]:
        return self.workflow_controller("creative-writing").creative_agent_sessions(
            context_id,
            scope=scope,
            active_document=active_document,
            active_target=active_target,
            agent_binary=agent_binary,
        )

    def start_creative_writing_agent(
        self,
        context_id: str,
        *,
        active_document: str | None = None,
        active_target: dict[str, object] | None = None,
        scope: str = "",
        session_id: str | None = None,
        provider_session_id: str | None = None,
        start_new: bool = True,
        name: str | None = None,
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("creative-writing").start_creative_writing_agent(
            context_id,
            active_document=active_document,
            active_target=active_target,
            scope=scope,
            session_id=session_id,
            provider_session_id=provider_session_id,
            start_new=start_new,
            name=name,
            agent_binary=agent_binary,
        )

    def stop_design_review_agent(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("software").stop_design_review_agent(context_id)

    def complete_design_review_agent(self, context_id: str) -> dict[str, object]:
        return self.workflow_controller("software").complete_design_review_agent(
            context_id
        )

    def approve_design(
        self,
        context_id: str,
        *,
        skip_approval: bool = False,
    ) -> dict[str, object]:
        return self.workflow_controller("software").approve_design(
            context_id,
            skip_approval=skip_approval,
        )

    def start_workflow_stage_agent(
        self,
        context_id: str,
        stage: str,
        *,
        interactive: bool | None = None,
        force: bool = False,
        allow_stage_reopen: bool = False,
        agent_binary: str = "",
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").start_workflow_stage_agent(
            context_id,
            stage,
            interactive=interactive,
            force=force,
            allow_stage_reopen=allow_stage_reopen,
            agent_binary=agent_binary,
        )

    def restart_workflow_stage_agent(
        self,
        context_id: str,
        stage: str,
        *,
        interactive: bool | None = None,
    ) -> tuple[AgentSession, bool]:
        return self.workflow_controller("software").restart_workflow_stage_agent(
            context_id,
            stage,
            interactive=interactive,
        )

    def stop_workflow_stage_agent(self, context_id: str, stage: str) -> dict[str, object]:
        return self.workflow_controller("software").stop_workflow_stage_agent(
            context_id,
            stage,
        )

    def approve_workflow_stage(
        self,
        context_id: str,
        stage: str,
        *,
        skip_approval: bool = False,
    ) -> dict[str, object]:
        return self.workflow_controller("software").approve_workflow_stage(
            context_id,
            stage,
            skip_approval=skip_approval,
        )

    def _mark_generic_stage_completed(
        self,
        context_id: str,
        stage: str,
        returncode: int,
    ) -> None:
        return self.workflow_controller("software")._mark_generic_stage_completed(
            context_id,
            stage,
            returncode,
        )

    def requirements_document_root(self, context_id: str) -> Path:
        with self.lock:
            context = self._context_locked(context_id)
            project_root = context.active_project_root
            if project_root is None:
                raise StateError("activate a project first")
            if (
                context.workflow_stage == "requirements"
                and not context.requirements_started
            ):
                raise AgentSessionError("start requirements first")
            return project_root

    def active_project_root(self, context_id: str) -> Path:
        with self.lock:
            context = self._context_locked(context_id)
            project_root = context.active_project_root
            if project_root is None:
                raise StateError("activate a project first")
            return project_root

    def command_root(self, context_id: str) -> Path:
        with self.lock:
            context = self._context_locked(context_id)
            command_root = self._command_root_locked(context)
            if command_root is None:
                raise StateError("activate a project first")
            return command_root

    def current_requirements_session(self, context_id: str) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            return context.requirements_session

    def current_design_session(self, context_id: str) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            return context.design_session

    def current_design_review_session(self, context_id: str) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            return context.design_review_session

    def current_documentation_session(self, context_id: str) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            selected_session_id = context.selected_session_id
            if selected_session_id:
                for session in context.documentation_sessions.values():
                    if session.session_id == selected_session_id:
                        return session
            for session in reversed(list(context.documentation_sessions.values())):
                if session.is_active():
                    return session
            if context.documentation_sessions:
                return list(context.documentation_sessions.values())[-1]
            return None

    def current_project_shell_session(
        self,
        context_id: str,
        session_id: str = "",
    ) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            if session_id:
                return context.project_shell_sessions.get(session_id)
            return context.project_shell_session

    def project_shell_payloads(self, context_id: str) -> list[dict[str, object]]:
        with self.lock:
            context = self._context_locked(context_id)
            return [
                session.payload(selected=False)
                for session in context.project_shell_sessions.values()
            ]

    def start_project_shell(self, context_id: str) -> tuple[AgentSession, bool]:
        with self.lock:
            context = self._context_locked(context_id)
            project_root = context.active_project_root
            if project_root is None:
                raise AgentSessionError("activate a project first")
            session = AgentSession(
                command=_project_shell_command(),
                cwd=project_root,
                label="project shell",
                kind="project-shell",
                interactive=True,
                echo_input=True,
                controlling_terminal=True,
            )
            session = self._prepare_session_locked(context, session)
            context.project_shell_sessions[session.session_id] = session
        try:
            session.start()
        except Exception:
            with self.lock:
                context = self._context_locked(context_id)
                context.project_shell_sessions.pop(session.session_id, None)
            raise
        return session, True

    def send_project_shell_input(
        self,
        context_id: str,
        data: str,
        session_id: str = "",
    ) -> None:
        session = self.current_project_shell_session(context_id, session_id)
        if session is None:
            raise AgentSessionError("project shell has not been started")
        session.send_raw(data)

    def resize_project_shell(
        self,
        context_id: str,
        columns: int,
        rows: int,
        session_id: str = "",
    ) -> None:
        session = self.current_project_shell_session(context_id, session_id)
        if session is None:
            raise AgentSessionError("project shell has not been started")
        session.resize(columns, rows)

    def stop_project_shell(
        self,
        context_id: str,
        session_id: str = "",
    ) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            session = (
                context.project_shell_sessions.get(session_id)
                if session_id
                else context.project_shell_session
            )
            if session is not None:
                context.project_shell_sessions.pop(session.session_id, None)
            project_root = context.active_project_root
        if session is None:
            raise AgentSessionError("project shell is not running")
        if session.is_active():
            session.terminate(timeout=0.5)
        return {
            **project_payload(
                self.root,
                context,
                project_root,
                state_root=self.state_root,
            ),
            "status": "stopped project shell",
        }

    def session_payload(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            selected_session = self._selected_session_locked(context)
            return {
                "context_id": context.context_id,
                "selected_session_id": (
                    selected_session.session_id if selected_session is not None else None
                ),
                "sessions": _session_payloads(context),
            }

    def session_registry_payload(self) -> dict[str, object]:
        records = _load_service_session_records(self.state_root)
        by_id: dict[str, dict[str, object]] = {}
        for entry in records.get("sessions", []):
            if not isinstance(entry, dict):
                continue
            session_id = str(entry.get("session_id") or "").strip()
            if not session_id:
                continue
            record = dict(entry)
            record["attachable"] = False
            by_id[session_id] = record
        with self.lock:
            for context in self.contexts.values():
                for session in self._context_process_sessions_locked(context):
                    record = _service_session_record(
                        self.state_root,
                        context,
                        session,
                    )
                    record["attachable"] = False
                    by_id[session.session_id] = record
        sessions = sorted(
            by_id.values(),
            key=lambda record: (
                str(record.get("status") or "") == "running",
                str(record.get("updated_at") or ""),
            ),
            reverse=True,
        )
        return {
            "schema_version": 1,
            "sessions": sessions,
        }

    def session_transcript_exists(self, session_id: str) -> bool:
        """Check the service-owned transcript path for an existing session ID."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
            raise AgentSessionError("Invalid service session identifier.")
        path = _service_session_transcript_path(self.state_root, session_id)
        return path.exists() or path.is_symlink()

    def validate_completed_session_records(self, session_ids: list[str]) -> None:
        """Verify inactive records and transcript ownership before deletion."""
        ids = set(session_ids)
        if any(
            not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value)
            for value in ids
        ):
            raise AgentSessionError("Invalid service session identifier.")
        with self.lock:
            record_path = _service_session_records_path(self.state_root)
            if record_path.exists():
                try:
                    raw = json.loads(record_path.read_text(encoding="utf-8"))
                    if not isinstance(raw, dict) or not isinstance(
                        raw.get("sessions"), list
                    ):
                        raise ValueError("invalid session records")
                except (OSError, ValueError) as error:
                    raise AgentSessionError(
                        f"Cannot read session records: {error}"
                    ) from error
            records = _load_service_session_records(self.state_root)
            selected = [
                entry
                for entry in records["sessions"]
                if isinstance(entry, dict) and entry.get("session_id") in ids
            ]
            for context in self.contexts.values():
                for session in self._context_process_sessions_locked(context):
                    if session.session_id in ids and session.is_active():
                        raise AgentSessionError("A session is still running.")
            for record in selected:
                if record.get("status") == "running":
                    raise AgentSessionError("A recorded session is still running.")
                expected = _service_session_transcript_path(
                    self.state_root, record["session_id"]
                )
                recorded = record.get("transcript_path")
                if recorded and Path(str(recorded)).absolute() != expected.absolute():
                    raise AgentSessionError("Session transcript path is unexpected.")

    def purge_completed_session_records(self, session_ids: list[str]) -> None:
        """Remove inactive service records and their owned transcript files."""
        ids = set(session_ids)
        with self.lock:
            self.validate_completed_session_records(session_ids)
            if not ids:
                return
            records = _load_service_session_records(self.state_root)
            for session_id in ids:
                _service_session_transcript_path(self.state_root, session_id).unlink(
                    missing_ok=True
                )
            records["sessions"] = [
                entry
                for entry in records["sessions"]
                if not isinstance(entry, dict) or entry.get("session_id") not in ids
            ]
            _save_service_session_records(self.state_root, records)
            for context in self.contexts.values():
                matches = [
                    session
                    for session in self._context_process_sessions_locked(context)
                    if session.session_id in ids
                ]
                self._clear_sessions_locked(context, matches)

    def select_session(self, context_id: str, session_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            session = self._session_by_id_locked(context, session_id)
            context.selected_session_id = session.session_id
            self._record_session_locked(context, session)
            return {
                "context_id": context.context_id,
                "selected_session_id": session.session_id,
                "sessions": _session_payloads(context),
            }

    def rename_session(
        self,
        context_id: str,
        session_id: str,
        name: str,
    ) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            session = self._session_by_id_locked(context, session_id)
            normalized_name = normalize_session_name(name)
            session.name = normalized_name
            self._record_session_locked(context, session)
            provider_session_id = str(
                (session.metadata or {}).get("provider_session_id") or ""
            )
            kind = str(getattr(session, "kind", ""))
            payload = {
                "context_id": context.context_id,
                "selected_session_id": context.selected_session_id,
                "sessions": _session_payloads(context),
            }
        _rename_workflow_session_title(
            self.state_root,
            kind=kind,
            electroboy_session_id=session_id,
            provider_session_id=provider_session_id,
            title=normalized_name,
        )
        return payload

    def attach_session(self, context_id: str, session_id: str) -> dict[str, object]:
        with self.lock:
            target_context = self._context_locked(context_id)
            session = self._session_by_id_locked(target_context, session_id)
            if session.kind != "project-shell":
                target_context.selected_session_id = session.session_id
                self._record_session_locked(target_context, session)
            project_root = target_context.active_project_root
        return {
            **project_payload(
                self.root,
                target_context,
                project_root,
                state_root=self.state_root,
            ),
            "status": "selected",
            "attached_session_id": session.session_id,
        }

    def selected_session(self, context_id: str) -> AgentSession | None:
        with self.lock:
            context = self._context_locked(context_id)
            return self._selected_session_locked(context)

    def session_by_id(self, context_id: str, session_id: str) -> AgentSession:
        with self.lock:
            context = self._context_locked(context_id)
            return self._session_by_id_locked(context, session_id)

    def terminate_selected_session(self, context_id: str) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            session = self._selected_session_locked(context)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        return self._terminate_context_session(context_id, session)

    def terminate_session(
        self,
        context_id: str,
        session_id: str,
    ) -> dict[str, object]:
        with self.lock:
            context = self._context_locked(context_id)
            session = self._session_by_id_locked(context, session_id)
        return self._terminate_context_session(context_id, session)

    def _terminate_context_session(
        self,
        context_id: str,
        session: AgentSession,
    ) -> dict[str, object]:
        was_active = session.is_active()
        terminated = self._terminate_sessions([session])
        with self.lock:
            context = self._context_locked(context_id)
            self._clear_sessions_locked(context, [session])
            selected_session = self._selected_session_locked(context)
            return {
                "context_id": context.context_id,
                "closed_session_id": session.session_id,
                "closed": True,
                "terminated": terminated,
                "was_active": was_active,
                "selected_session_id": (
                    selected_session.session_id
                    if selected_session is not None
                    else None
                ),
                "sessions": _session_payloads(context),
            }

    def send_selected_session_message(self, context_id: str, message: str) -> None:
        session = self.selected_session(context_id)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send(message)

    def send_session_message(
        self,
        context_id: str,
        session_id: str,
        message: str,
    ) -> None:
        session = self.session_by_id(context_id, session_id)
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send(message)

    def send_selected_session_key(self, context_id: str, key: str) -> None:
        session = self.selected_session(context_id)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send_key(key)

    def send_session_key(
        self,
        context_id: str,
        session_id: str,
        key: str,
    ) -> None:
        session = self.session_by_id(context_id, session_id)
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send_key(key)

    def send_selected_session_raw(self, context_id: str, data: str) -> None:
        session = self.selected_session(context_id)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send_raw(data)

    def send_session_raw(
        self,
        context_id: str,
        session_id: str,
        data: str,
    ) -> None:
        session = self.session_by_id(context_id, session_id)
        if not session.interactive:
            raise AgentSessionError(f"{session.label} does not accept input")
        session.send_raw(data)

    def interrupt_selected_session(self, context_id: str) -> None:
        session = self.selected_session(context_id)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        session.interrupt()

    def interrupt_session(self, context_id: str, session_id: str) -> None:
        session = self.session_by_id(context_id, session_id)
        session.interrupt()

    def resize_selected_session(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None:
        session = self.selected_session(context_id)
        if session is None:
            raise AgentSessionError("no agent session is selected")
        session.resize(columns, rows)

    def resize_session(
        self,
        context_id: str,
        session_id: str,
        columns: int,
        rows: int,
    ) -> None:
        session = self.session_by_id(context_id, session_id)
        session.resize(columns, rows)

    def has_running_progress_agent(self, context_id: str) -> bool:
        with self.lock:
            context = self._context_locked(context_id)
            design_review_session = context.design_review_session
            generic_running = any(
                session.is_active() and not session.interactive
                for session in context.stage_sessions.values()
            )
            return bool(
                (
                    design_review_session is not None
                    and design_review_session.is_active()
                    and not context.design_review_interactive
                )
                or generic_running
            )

    def resize_requirements_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.requirements_session
        if session is None:
            raise AgentSessionError("requirements agent has not been started")
        session.resize(columns, rows)

    def resize_design_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.design_session
        if session is None:
            raise AgentSessionError("design agent has not been started")
        session.resize(columns, rows)

    def resize_design_review_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.design_review_session
        if session is None:
            raise AgentSessionError("design review agent has not been started")
        session.resize(columns, rows)

    def interrupt_requirements_agent(self, context_id: str) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.requirements_session
        if session is None:
            raise AgentSessionError("requirements agent has not been started")
        session.interrupt()

    def interrupt_design_agent(self, context_id: str) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.design_session
        if session is None:
            raise AgentSessionError("design agent has not been started")
        session.interrupt()

    def interrupt_design_review_agent(self, context_id: str) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.design_review_session
        if session is None:
            raise AgentSessionError("design review agent has not been started")
        session.interrupt()

    def _terminate_requirements_session(self, context_id: str) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.requirements_session
        if session is not None and session.is_active():
            session.terminate()
        with self.lock:
            context = self._context_locked(context_id)
            if context.requirements_session is session:
                context.requirements_session = None
            session_id = getattr(session, "session_id", None)
            if session_id is not None and context.selected_session_id == session_id:
                context.selected_session_id = None

    def _terminate_design_session(self, context_id: str) -> None:
        with self.lock:
            context = self._context_locked(context_id)
            session = context.design_session
        if session is not None and session.is_active():
            session.terminate()
        with self.lock:
            context = self._context_locked(context_id)
            if context.design_session is session:
                context.design_session = None
            session_id = getattr(session, "session_id", None)
            if session_id is not None and context.selected_session_id == session_id:
                context.selected_session_id = None

    def _terminate_all_context_sessions(self, context_id: str) -> bool:
        with self.lock:
            context = self._context_locked(context_id)
            sessions = self._context_sessions_locked(context)
        terminated = self._terminate_sessions(sessions)
        with self.lock:
            context = self._context_locked(context_id)
            self._clear_sessions_locked(context, sessions)
        return terminated

    def _terminate_workflow_sessions(self, context_id: str) -> bool:
        with self.lock:
            context = self._context_locked(context_id)
            sessions = [
                session
                for session in [
                    context.requirements_session,
                    context.design_session,
                    context.design_review_session,
                    *context.stage_sessions.values(),
                ]
                if session is not None
            ]
        terminated = self._terminate_sessions(sessions)
        with self.lock:
            context = self._context_locked(context_id)
            self._clear_sessions_locked(context, sessions)
        return terminated

    def terminate_all_sessions(self) -> bool:
        with self.lock:
            sessions = self._all_sessions_locked()
        terminated = self._terminate_sessions(sessions)
        with self.lock:
            for context in self.contexts.values():
                self._clear_sessions_locked(context, sessions)
        return terminated

    def _mark_design_review_completed(
        self,
        context_id: str,
        returncode: int,
    ) -> None:
        if returncode != 0:
            return
        with self.lock:
            try:
                context = self._context_locked(context_id)
            except StateError:
                return
            if context.workflow_stage == "design-review":
                context.design_review_started = True

    def _context_sessions_locked(
        self,
        context: BrowserContext,
    ) -> list[AgentSession]:
        return [
            session
            for session in [
                context.requirements_session,
                context.design_session,
                context.design_review_session,
                *context.stage_sessions.values(),
                *context.documentation_sessions.values(),
                *context.creative_sessions.values(),
                *context.code_learner_sessions.values(),
                *context.ad_hoc_sessions.values(),
                *context.child_sessions.values(),
            ]
            if session is not None
        ]

    def _context_process_sessions_locked(
        self,
        context: BrowserContext,
    ) -> list[AgentSession]:
        return [
            *self._context_sessions_locked(context),
            *context.project_shell_sessions.values(),
        ]

    def _all_sessions_locked(self) -> list[AgentSession]:
        sessions: list[AgentSession] = []
        seen: set[int] = set()
        for context in self.contexts.values():
            for session in self._context_process_sessions_locked(context):
                identifier = id(session)
                if identifier in seen:
                    continue
                seen.add(identifier)
                sessions.append(session)
        return sessions

    def _clear_sessions_locked(
        self,
        context: BrowserContext,
        sessions: list[AgentSession],
    ) -> None:
        for session in sessions:
            context.child_sessions.pop(getattr(session, "session_id", ""), None)
            if context.requirements_session is session:
                context.requirements_session = None
            if context.design_session is session:
                context.design_session = None
            if context.design_review_session is session:
                context.design_review_session = None
                context.design_review_interactive = False
            for stage, stage_session in list(context.stage_sessions.items()):
                if stage_session is session:
                    context.stage_sessions.pop(stage, None)
            for key, documentation_session in list(
                context.documentation_sessions.items()
            ):
                if documentation_session is session:
                    context.documentation_sessions.pop(key, None)
            for key, creative_session in list(context.creative_sessions.items()):
                if creative_session is session:
                    context.creative_sessions.pop(key, None)
            for key, code_learner_session in list(
                context.code_learner_sessions.items()
            ):
                if code_learner_session is session:
                    context.code_learner_sessions.pop(key, None)
            for key, ad_hoc_session in list(context.ad_hoc_sessions.items()):
                if ad_hoc_session is session:
                    context.ad_hoc_sessions.pop(key, None)
            for shell_id, shell_session in list(context.project_shell_sessions.items()):
                if shell_session is session:
                    context.project_shell_sessions.pop(shell_id, None)
            session_id = getattr(session, "session_id", None)
            if session_id is not None and context.selected_session_id == session_id:
                context.selected_session_id = None

    def _terminate_sessions(self, sessions: list[AgentSession]) -> bool:
        with self.lock:
            children = [
                child for context in self.contexts.values()
                for child in context.child_sessions.values()
            ]
            order = termination_order(sessions, children)
            # A tmux process can outlive this service during a partial cascade.
            for child in order:
                if isinstance(child, TmuxAgentSession) and child in children:
                    child.metadata["stop_requested"] = True
                    context = self.contexts.get(child.context_id)
                    if context:
                        self._record_session_locked(context, child)
        return stop_sessions(order)

    def _context_locked(self, context_id: str) -> BrowserContext:
        context_id = context_id.strip()
        if not context_id:
            raise StateError("missing browser context; refresh the page")
        try:
            return self.context_store.require(context_id)
        except KeyError:
            raise StateError("unknown browser context; refresh the page")

    def _session_by_id_locked(
        self,
        context: BrowserContext,
        session_id: str,
    ) -> AgentSession:
        session_id = session_id.strip()
        for session in self._context_sessions_locked(context):
            if session.session_id == session_id:
                return session
        raise AgentSessionError("unknown agent session")

    def _session_by_id_any_context_locked(
        self,
        session_id: str,
    ) -> tuple[BrowserContext, AgentSession]:
        session_id = session_id.strip()
        for context in self.contexts.values():
            for session in self._context_process_sessions_locked(context):
                if session.session_id == session_id:
                    return context, session
        raise AgentSessionError("unknown service session")

    def _attach_session_locked(
        self,
        context: BrowserContext,
        session: AgentSession,
    ) -> None:
        if session.metadata.get("parent_session_id"):
            context.child_sessions[session.session_id] = session
        elif session.kind == "requirements":
            context.requirements_session = session
        elif session.kind == "design":
            context.design_session = session
        elif session.kind == "design-review":
            context.design_review_session = session
        elif session.kind == "documentation":
            session_key = str(session.metadata.get("document_path") or "__default__")
            context.documentation_sessions[session_key] = session
        elif session.kind == "creative-writing":
            context.creative_sessions[session.session_id] = session
        elif session.kind == "code-learner":
            context.code_learner_sessions[session.session_id] = session
        elif session.kind == "ad-hoc":
            context.ad_hoc_sessions[session.session_id] = session
        elif session.kind == "project-shell":
            context.project_shell_sessions[session.session_id] = session
        else:
            workflow = (
                self.workflow_registry.get(context.workflow_id)
                if self.workflow_registry is not None and context.workflow_id
                else None
            )
            stage_ids = (
                {stage.id for stage in workflow.stages}
                if workflow is not None
                else set()
            )
            if session.kind in stage_ids:
                context.stage_sessions[session.kind] = session
            else:
                context.ad_hoc_sessions[session.session_id] = session

    def _selected_session_locked(
        self,
        context: BrowserContext,
    ) -> AgentSession | None:
        selected_session_id = context.selected_session_id
        sessions = self._context_sessions_locked(context)
        if selected_session_id:
            for session in sessions:
                if session.session_id == selected_session_id:
                    return session
        for session in sessions:
            if session.is_active():
                context.selected_session_id = session.session_id
                return session
        if sessions:
            context.selected_session_id = sessions[-1].session_id
            return sessions[-1]
        context.selected_session_id = None
        return None

    def _command_root_locked(self, context: BrowserContext) -> Path | None:
        return context.activation_root or context.active_project_root

    def _require_no_active_agent_locked(self, context: BrowserContext) -> None:
        active_labels = [
            getattr(session, "label", "agent")
            for session in self._context_process_sessions_locked(context)
            if session.is_active()
        ]
        if active_labels:
            raise AgentSessionError(
                "cannot change projects while this context's "
                f"{active_labels[0]} is running"
            )

    def _require_session_locks_available_locked(
        self,
        context: BrowserContext,
        lock_names: frozenset[str],
    ) -> None:
        if not lock_names:
            return
        for session in self._context_sessions_locked(context):
            if not session.is_active():
                continue
            overlap = sorted(
                frozenset(getattr(session, "lock_names", ())).intersection(lock_names)
            )
            if overlap:
                raise AgentSessionError(
                    f"{session.label} is already using {', '.join(overlap)}"
                )

    def _require_requirements_started_locked(self, context: BrowserContext) -> None:
        if not context.requirements_started:
            raise AgentSessionError("start requirements first")


def _close_workflow_controllers(controllers: tuple[Any, ...]) -> None:
    for controller in controllers:
        close = getattr(controller, "close", None)
        if callable(close):
            close()


@dataclass
class ServiceConfig:
    root: Path
    state_root: Path
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    session_backend: str = SESSION_BACKEND_PTY
    module_registry: ModuleRegistry | None = None
    workflow_registry: WorkflowRegistry | None = None


class ElectroBoyHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        bind_and_activate: bool = True,
        service_state: ServiceState | None = None,
    ) -> None:
        self.service_state = service_state
        super().__init__(server_address, RequestHandlerClass, bind_and_activate)

    def server_close(self) -> None:
        if (
            self.service_state is not None
            and self.service_state.session_backend != SESSION_BACKEND_TMUX
        ):
            self.service_state.terminate_all_sessions()
        if self.service_state is not None:
            self.service_state.ide_service.close()
            self.service_state.close_workflow_controllers()
        super().server_close()


def create_server(
    root: Path | str,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    session_backend: str | None = None,
    state_root: Path | str | None = None,
) -> ElectroBoyHTTPServer:
    backend = (
        _session_backend_from_env()
        if session_backend is None
        else _normalize_session_backend(session_backend)
    )
    resolved_root = Path(root).expanduser().resolve()
    resolved_state_root = Path(state_root or resolved_root).expanduser().resolve()
    module_registry = build_module_registry()
    workflow_registry = build_workflow_registry(
        module_registry,
        configured_workflows(resolved_state_root, installed_workflow_factories()),
    )
    config = ServiceConfig(
        root=resolved_root,
        state_root=resolved_state_root,
        host=host,
        port=port,
        session_backend=backend,
        module_registry=module_registry,
        workflow_registry=workflow_registry,
    )
    state = ServiceState(
        root=config.root,
        state_root=config.state_root,
        session_backend=config.session_backend,
        workflow_registry=workflow_registry,
    )
    return ElectroBoyHTTPServer(
        (config.host, config.port),
        _handler_for(config, state),
        service_state=state,
    )


def run_service(
    root: Path | str,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    session_backend: str | None = None,
    state_root: Path | str | None = None,
) -> int:
    server = create_server(
        root,
        host=host,
        port=port,
        session_backend=session_backend,
        state_root=state_root,
    )
    stop_signal: int | None = None
    previous_signal_handlers: dict[int, Any] = {}

    def handle_stop_signal(signum: int, _frame: Any) -> None:
        nonlocal stop_signal
        stop_signal = signum
        raise KeyboardInterrupt

    if threading.current_thread() is threading.main_thread():
        for stop in [signal.SIGTERM, getattr(signal, "SIGHUP", None)]:
            if stop is None:
                continue
            previous_signal_handlers[stop] = signal.getsignal(stop)
            signal.signal(stop, handle_stop_signal)

    address, actual_port = server.server_address[:2]
    display_host = host if address in {"", "0.0.0.0"} else address
    print(
        f"ElectroBoy service listening on http://{display_host}:{actual_port}",
        flush=True,
    )
    print(f"root: {Path(root).expanduser().resolve()}", flush=True)
    print(f"state root: {server.service_state.state_root}", flush=True)
    print(f"session backend: {server.service_state.session_backend}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nElectroBoy service stopped.")
        if stop_signal is not None:
            return 128 + stop_signal
        return 130
    finally:
        for signum, previous_handler in previous_signal_handlers.items():
            signal.signal(signum, previous_handler)
        server.server_close()
    return 0


def health_payload(
    root: Path | str,
    module_registry: ModuleRegistry | None = None,
    workflow_registry: WorkflowRegistry | None = None,
    state_root: Path | str | None = None,
) -> dict[str, object]:
    resolved_state_root = Path(state_root or root).expanduser().resolve()
    payload: dict[str, object] = {
        "status": "connected",
        "service": "electroboy",
        "version": __version__,
        "root": str(Path(root).expanduser().resolve()),
        "state_root": str(resolved_state_root),
    }
    if module_registry is not None:
        modules = module_registry.values()
        payload["modules"] = [module.id for module in modules]
    else:
        modules = ()
    if workflow_registry is not None:
        workflows = workflow_registry.values()
        payload["workflows"] = [workflow.id for workflow in workflows]
    else:
        workflows = ()
    payload["plugins"] = {
        "modules": [
            {
                "id": module.id,
                "provider": module.provider,
                "entry_point": module.entry_point,
            }
            for module in modules
        ],
        "workflows": [
            {
                "id": workflow.id,
                "provider": workflow.provider,
                "entry_point": workflow.entry_point,
            }
            for workflow in workflows
        ],
    }
    payload["workflow_config"] = workflow_config_payload(resolved_state_root)
    payload["frontend_bundles"] = [
        bundle["id"]
        for bundle in frontend_asset_payload(module_registry, workflow_registry)
    ]
    return payload


def splash_image_bytes(resource: str = SPLASH_IMAGE_RESOURCE) -> bytes:
    return (
        resources.files(SPLASH_IMAGE_PACKAGE).joinpath("assets", resource).read_bytes()
    )


def project_payload(
    service_root: Path | str,
    context: BrowserContext,
    active_project_root: Path | str | None = None,
    *,
    state_root: Path | str | None = None,
) -> dict[str, object]:
    service_root = Path(service_root).expanduser().resolve()
    resolved_state_root = Path(state_root or service_root).expanduser().resolve()
    active_root = (
        Path(active_project_root).expanduser().resolve()
        if active_project_root
        else None
    )
    activation_root = (
        Path(context.activation_root).expanduser().resolve()
        if context.activation_root
        else active_root
    )
    documentation_running = bool(
        active_root
        and any(
            session.is_active() for session in context.documentation_sessions.values()
        )
    )
    creative_running = bool(
        active_root
        and any(session.is_active() for session in context.creative_sessions.values())
    )
    ad_hoc_running = bool(
        activation_root
        and any(session.is_active() for session in context.ad_hoc_sessions.values())
    )
    project_shell_running = bool(
        active_root
        and any(
            session.is_active() for session in context.project_shell_sessions.values()
        )
    )
    workflow_stage = context.workflow_stage or "project"
    sessions = _session_payloads(context)
    session_ids = {str(session.get("session_id") or "") for session in sessions}
    selected_session_id = context.selected_session_id
    if selected_session_id not in session_ids:
        selected_session_id = None
    return {
        "context_id": context.context_id,
        "workspace_id": context.context_id,
        "workflow_id": context.workflow_id,
        "service_root": str(service_root),
        "activation_root": str(activation_root) if activation_root else None,
        "project_mode": context.project_mode,
        "active_project_root": str(active_root) if active_root else None,
        "active_repository_name": context.active_repository_name,
        "registered_repositories": context.registered_repositories,
        "editor_context": (
            context.editor_context.payload() if context.editor_context else None
        ),
        "workflow_stage": workflow_stage,
        "documentation_running": documentation_running,
        "creative_writing_running": creative_running,
        "ad_hoc_running": ad_hoc_running,
        "project_shell_running": project_shell_running,
        "activate_command": (
            f"source {activation_root / '.electroboy' / 'bin' / 'activate'}"
            if activation_root and context.project_mode != "creative"
            else None
        ),
        "selected_session_id": selected_session_id,
        "sessions": sessions,
        "recent_projects": _recent_project_entries(resolved_state_root),
        "requirements_started": False,
        "requirements_running": False,
        "requirements_approved": False,
        "design_started": False,
        "design_running": False,
        "design_review_started": False,
        "design_review_running": False,
        "design_review_interactive": False,
        "stage_runs": {},
        "design_approved": False,
        "work_items": {
            "schema_version": 1,
            "active_collection_id": None,
            "active_feature_slug": None,
            "active_bug_slug": None,
            "collections": [],
            "features": [],
            "bugs": [],
        },
    }


def _service_session_records_path(service_root: Path | str) -> Path:
    return (
        Path(service_root).expanduser().resolve()
        / SERVICE_SESSION_RECORDS_RELATIVE_PATH
    )


def _service_session_transcript_path(
    service_root: Path | str,
    session_id: str,
) -> Path:
    safe_session_id = _download_name_part(session_id)
    return (
        Path(service_root).expanduser().resolve()
        / SERVICE_SESSION_TRANSCRIPTS_RELATIVE_DIR
        / f"{safe_session_id}.jsonl"
    )


def _load_service_session_records(service_root: Path | str) -> dict[str, object]:
    path = _service_session_records_path(service_root)
    if not path.exists():
        return {"schema_version": 1, "sessions": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema_version": 1, "sessions": []}
    if not isinstance(data, dict):
        return {"schema_version": 1, "sessions": []}
    if not isinstance(data.get("sessions"), list):
        data["sessions"] = []
    data["schema_version"] = 1
    return data


def _save_service_session_records(
    service_root: Path | str,
    data: dict[str, object],
) -> None:
    path = _service_session_records_path(service_root)
    write_json_atomic(path, data)


def _upsert_service_session_record(
    service_root: Path | str,
    record: dict[str, object],
) -> None:
    session_id = str(record.get("session_id") or "").strip()
    if not session_id:
        return
    workspace_id = str(record.get("workspace_id") or record.get("context_id") or "")
    record_selected = bool(record.get("selected"))
    data = _load_service_session_records(service_root)
    sessions = []
    for entry in data.get("sessions", []):
        if not isinstance(entry, dict):
            continue
        if str(entry.get("session_id") or "") == session_id:
            continue
        entry_workspace_id = str(
            entry.get("workspace_id") or entry.get("context_id") or ""
        )
        if record_selected and workspace_id and entry_workspace_id == workspace_id:
            entry = {**entry, "selected": False}
        sessions.append(entry)
    data["sessions"] = [record, *sessions][:200]
    _save_service_session_records(service_root, data)


def _service_session_record(
    service_root: Path | str,
    context: BrowserContext,
    session: AgentSession,
) -> dict[str, object]:
    payload = session.payload(
        selected=session.session_id == context.selected_session_id
    )
    active_root = context.active_project_root
    activation_root = context.activation_root or active_root
    record = {
        **payload,
        "context_id": context.context_id,
        "workspace_id": context.context_id,
        "active_project_root": str(active_root) if active_root else None,
        "activation_root": str(activation_root) if activation_root else None,
        "project_mode": context.project_mode,
        "active_repository_name": context.active_repository_name,
        "cwd": str(session.cwd),
        "updated_at": utc_now(),
        "transcript_path": (
            str(session.transcript_path)
            if session.transcript_path is not None
            else str(_service_session_transcript_path(service_root, session.session_id))
        ),
    }
    if (payload.get("metadata") or {}).get("parent_session_id"):
        record["owner_pid"] = os.getpid()
    tmux_name = getattr(session, "tmux_name", None)
    if tmux_name:
        record["tmux_session"] = str(tmux_name)
    return record


def _session_payloads(context: BrowserContext) -> list[dict[str, object]]:
    selected_session_id = context.selected_session_id
    payloads: list[dict[str, object]] = []
    for session in [
        context.requirements_session,
        context.design_session,
        context.design_review_session,
        *context.stage_sessions.values(),
        *context.documentation_sessions.values(),
        *context.creative_sessions.values(),
        *context.code_learner_sessions.values(),
        *context.ad_hoc_sessions.values(),
        *context.child_sessions.values(),
    ]:
        if session is None:
            continue
        session_id = str(getattr(session, "session_id", f"legacy-{id(session)}"))
        if hasattr(session, "payload"):
            payloads.append(
                session.payload(selected=session_id == selected_session_id)  # type: ignore[attr-defined]
            )
            continue
        payloads.append(
            {
                "session_id": session_id,
                "kind": getattr(session, "kind", "agent"),
                "label": getattr(session, "label", "agent"),
                "name": getattr(session, "name", ""),
                "status": "running" if session.is_active() else "completed",
                "returncode": getattr(session, "returncode", None),
                "interactive": bool(getattr(session, "interactive", True)),
                "locks": sorted(getattr(session, "lock_names", [])),
                "selected": session_id == selected_session_id,
                "created_at": getattr(session, "created_at", ""),
                "command": list(getattr(session, "command", [])),
                "metadata": dict(getattr(session, "metadata", {}) or {}),
            }
        )
    return payloads


def _session_display_label(session: AgentSession) -> str:
    name = str(getattr(session, "name", "") or "")
    label = str(getattr(session, "label", "") or "")
    kind = str(getattr(session, "kind", "") or "")
    return name or label or kind or "agent"


def _rename_workflow_session_title(
    service_root: Path,
    *,
    kind: str,
    electroboy_session_id: str,
    provider_session_id: str = "",
    title: str = "",
) -> None:
    if kind == "ad-hoc":
        from electroboy.workflows.software.ad_hoc import (
            rename_ad_hoc_session_title,
        )

        rename_ad_hoc_session_title(
            service_root,
            electroboy_session_id=electroboy_session_id,
            provider_session_id=provider_session_id,
            title=title,
        )
    elif kind == "creative-writing":
        from electroboy.workflows.creative_writing.sessions import (
            rename_creative_session_title,
        )

        rename_creative_session_title(
            service_root,
            electroboy_session_id=electroboy_session_id,
            provider_session_id=provider_session_id,
            title=title,
        )


def _limited_session_replay_events(
    events: list[dict[str, object]],
    *,
    limit: int = SESSION_EVENT_REPLAY_LIMIT,
    char_limit: int = SESSION_EVENT_REPLAY_CHAR_LIMIT,
) -> list[dict[str, object]]:
    if (limit <= 0 and char_limit <= 0) or not events:
        return events
    kept_reversed: list[dict[str, object]] = []
    kept_chars = 0
    for event in reversed(events):
        if limit > 0 and len(kept_reversed) >= limit:
            break
        event_chars = _session_replay_event_chars(event)
        if char_limit > 0 and kept_reversed and kept_chars + event_chars > char_limit:
            break
        kept_reversed.append(event)
        kept_chars += event_chars
        if char_limit > 0 and kept_chars >= char_limit:
            break
    kept = list(reversed(kept_reversed))
    if len(kept) == len(events):
        return events
    first_kept_id = int(kept[0].get("id") or 1)
    skipped = len(events) - len(kept)
    notice_id = max(1, first_kept_id - 1)
    notice = {
        "id": notice_id,
        "type": "system",
        "text": (
            f"Skipped {skipped} older terminal events in browser replay. "
            "Export the session for the full transcript."
        ),
    }
    return [notice, *kept]


def _session_replay_event_chars(event: dict[str, object]) -> int:
    text = str(event.get("text") or "")
    terminal = str(event.get("terminal") or "")
    return max(len(text), len(terminal))


def _agent_event_cursor_id(event_ids: dict[str, int]) -> str:
    cursor: dict[str, int] = {}
    for session_id, event_id in event_ids.items():
        normalized_session_id = str(session_id or "").strip()
        if not normalized_session_id:
            continue
        try:
            normalized_event_id = max(0, int(event_id))
        except (TypeError, ValueError):
            continue
        cursor[normalized_session_id] = normalized_event_id
    return json.dumps(cursor, separators=(",", ":"), sort_keys=True)


def _parse_agent_event_cursor(header: str) -> dict[str, int]:
    text = str(header or "").strip()
    if not text:
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    cursor: dict[str, int] = {}
    for session_id, event_id in payload.items():
        normalized_session_id = str(session_id or "").strip()
        if not normalized_session_id:
            continue
        try:
            normalized_event_id = max(0, int(event_id))
        except (TypeError, ValueError):
            continue
        cursor[normalized_session_id] = normalized_event_id
    return cursor


def workflow_payload(
    active_project_root: Path | str | None = None,
    workflow: WorkflowDefinition | None = None,
) -> dict[str, object]:
    if workflow is None:
        factories = installed_workflow_factories()
        factory = factories.get("software") or next(iter(factories.values()), None)
        workflow = factory() if factory is not None else None
    if workflow is None:
        return {"stages": []}
    operations_factory = workflow.stage_operations_factory
    return {
        "stages": [
            {
                "id": stage.id,
                "label": stage.label,
                "operations": (
                    operations_factory(stage.id, active_project_root)
                    if operations_factory is not None
                    else (
                        ["Open", "Create"]
                        if stage.id == "project" and not active_project_root
                        else (
                            ["Open", "Create", "Deactivate"]
                            if stage.id == "project"
                            else []
                        )
                    )
                ),
            }
            for stage in workflow.stages
        ]
    }


def _status_command(root: Path) -> list[str]:
    return _electroboy_command(root, ["status"])


def _project_shell_command() -> list[str]:
    candidates = [
        os.environ.get("SHELL", "").strip(),
        "/bin/bash",
        "/bin/sh",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return [candidate]
    return ["/bin/sh"]


def _electroboy_command(root: Path, args: list[str]) -> list[str]:
    activate_script = root / ".electroboy" / "bin" / "activate"
    command_parts = [
        sys.executable,
        "-m",
        "electroboy",
        "--root",
        str(root),
        *args,
    ]
    command_text = " ".join(shlex.quote(part) for part in command_parts)
    if activate_script.exists():
        module_path = shlex.quote(str(_service_module_search_path()))
        return [
            "/bin/sh",
            "-c",
            f". {shlex.quote(str(activate_script))} >/dev/null && "
            f"PYTHONPATH={module_path}${{PYTHONPATH:+:$PYTHONPATH}} "
            f"{command_text}",
        ]
    return command_parts


def _service_module_search_path() -> Path:
    return Path(__file__).resolve().parents[2]


def _status_snapshot(root: Path | str, timeout: float = 5.0) -> tuple[str, bool]:
    project_root = Path(root).expanduser().resolve()
    try:
        completed = subprocess.run(
            _status_command(project_root),
            cwd=project_root,
            env=_agent_process_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        output = _subprocess_output_text(error.stdout)
        if output and not output.endswith("\n"):
            output += "\n"
        return f"{output}status command timed out\n", False
    output = completed.stdout or ""
    if completed.returncode != 0:
        if output and not output.endswith("\n"):
            output += "\n"
        output += f"status command exited with code {completed.returncode}\n"
        return output, False
    return output or "status: none\n", True


def _download_name_part(value: object) -> str:
    text = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "").strip())
    text = text.strip(".-")
    return text or "export"


def _handler_for(
    config: ServiceConfig,
    state: ServiceState,
) -> type[BaseHTTPRequestHandler]:
    route_services = build_service_services(
        state,
        config.workflow_registry
        or build_workflow_registry(config.module_registry or build_module_registry()),
    )
    route_dispatcher = build_route_dispatcher(
        config.module_registry or build_module_registry(),
        config.workflow_registry,
    )
    route_operations = RouteOperations(
        service_index_factory=lambda: _apply_service_asset_replacements(
            render_service_index(
                INDEX_HTML_TEMPLATE,
                config.module_registry,
                config.workflow_registry,
            )
        ),
        health_payload_factory=lambda: health_payload(
            config.root,
            config.module_registry,
            config.workflow_registry,
            config.state_root,
        ),
        frontend_asset_payload_factory=lambda: frontend_asset_payload(
            config.module_registry,
            config.workflow_registry,
        ),
        file_browser_factory=file_browser_window_html,
    )

    class ElectroBoyRequestHandler(BaseHTTPRequestHandler):
        server_version = "ElectroBoyService/0.1"
        protocol_version = "HTTP/1.1"

        def _record_frontend_debug_response(
            self,
            response: ServiceResponse,
        ) -> None:
            route = getattr(self, "_frontend_debug_route", None)
            if route is None or getattr(
                self,
                "_frontend_debug_response_recorded",
                False,
            ):
                return
            method, path, query, started_at = route
            params = parse_qs(query, keep_blank_values=True)
            page_id = str((params.get("telemetry_page_id") or [""])[0])
            if not page_id:
                return
            status = getattr(response, "status", HTTPStatus.OK)
            query_keys = sorted(
                key
                for key in params
                if key
                not in {
                    "lease_token",
                    "telemetry_page_id",
                    "telemetry_tab_id",
                }
            )
            payload = {
                "reason": "http-response",
                "page_id": page_id,
                "tab_id": str((params.get("telemetry_tab_id") or [""])[0]),
                "workspace_id": str(
                    (params.get("workspace_id") or params.get("context_id") or [""])[0]
                ),
                "request": {
                    "method": method,
                    "path": path,
                    "query_keys": query_keys,
                    "status": int(status),
                    "duration_ms": round(
                        (time.perf_counter() - started_at) * 1000,
                        3,
                    ),
                },
            }
            try:
                append_frontend_debug_payload(config.state_root, payload)
                self._frontend_debug_response_recorded = True
            except OSError:
                return

        def stream_file(self, source, mime: str) -> None:
            with source:
                size = os.fstat(source.fileno()).st_size
                requested = self.headers.get("Range")
                try:
                    start, end = byte_range(requested, size)
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(206 if requested else 200)
                if requested:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                remaining = end - start + 1
                self.send_header("Content-Length", str(remaining))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Type", mime)
                self.send_header("Content-Disposition", "inline")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "sandbox")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                source.seek(start)
                try:
                    while remaining:
                        chunk = source.read(min(remaining, 131072))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def read_json_body(self) -> dict[str, object]:
            return self._read_json_body()

        def stream_session_events(self, session: AgentSession) -> None:
            self._stream_session_events(session)

        def stream_agent_events(self, context_id: str) -> None:
            self._stream_agent_events(context_id)

        def stream_artifact_events(
            self,
            targets: list[tuple[str, Path]],
        ) -> None:
            self._stream_artifact_events(targets)

        def stream_progress_events(
            self,
            context_id: str,
            root: Path,
            snapshot: Callable[[Path], tuple[str, bool]],
        ) -> None:
            self._stream_progress_events(context_id, root, snapshot)

        def emit_response(self, response: ServiceResponse) -> None:
            self._record_frontend_debug_response(response)
            if isinstance(response, JsonResponse):
                self._send_json(response.payload, status=response.status)
                return
            if isinstance(response, HtmlResponse):
                self._send_text(
                    response.body,
                    "text/html; charset=utf-8",
                    status=response.status,
                )
                return
            if isinstance(response, TextResponse):
                self._send_text(
                    response.body,
                    response.content_type,
                    status=response.status,
                )
                return
            if isinstance(response, BinaryResponse):
                if response.filename:
                    self._send_binary_download(
                        response.data,
                        response.filename,
                        response.content_type,
                        status=response.status,
                    )
                    return
                self._send_headers(
                    response.status,
                    response.content_type,
                    len(response.data),
                )
                self.wfile.write(response.data)
                return
            if isinstance(response, StreamResponse):
                response.stream()
                return
            raise TypeError(f"unsupported service response: {type(response)!r}")

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/live":
                self._serve_live_websocket()
                return
            if path.startswith("/ide/"):
                self._proxy_ide_request(path, parsed.query)
                return
            if self._dispatch_registered_route("GET", path, parsed.query):
                return
            if path == SPLASH_IMAGE_ROUTE:
                self._send_splash_image(SPLASH_IMAGE_RESOURCE)
                return
            if path == CREATIVE_SPLASH_IMAGE_ROUTE:
                self._send_splash_image(CREATIVE_SPLASH_IMAGE_RESOURCE)
                return
            if path.startswith(SERVICE_STATIC_ROUTE_PREFIX):
                self._send_service_asset(path)
                return
            if path.startswith("/pane/"):
                self._send_pane_window(path)
                return
            self._send_json(
                {"error": "not found"},
                status=HTTPStatus.NOT_FOUND,
            )

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path.startswith("/ide/"):
                self._proxy_ide_request(path, parsed.query)
                return
            if self._dispatch_registered_route("POST", path, parsed.query):
                return
            self._send_json(
                {"error": "not found"},
                status=HTTPStatus.NOT_FOUND,
            )

        def do_PUT(self) -> None:
            self._proxy_ide_method()

        def do_PATCH(self) -> None:
            self._proxy_ide_method()

        def do_DELETE(self) -> None:
            self._proxy_ide_method()

        def do_OPTIONS(self) -> None:
            self._proxy_ide_method()

        def do_HEAD(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path.startswith("/ide/"):
                self._proxy_ide_request(path, parsed.query)
                return
            if path in {"/", "/index.html"}:
                self._send_headers(
                    HTTPStatus.OK,
                    "text/html; charset=utf-8",
                    len(INDEX_PAGE_HTML.encode("utf-8")),
                )
                return
            if path == SPLASH_IMAGE_ROUTE:
                self._send_splash_image(
                    SPLASH_IMAGE_RESOURCE,
                    headers_only=True,
                )
                return
            if path == CREATIVE_SPLASH_IMAGE_ROUTE:
                self._send_splash_image(
                    CREATIVE_SPLASH_IMAGE_RESOURCE,
                    headers_only=True,
                )
                return
            if path.startswith(SERVICE_STATIC_ROUTE_PREFIX):
                self._send_service_asset(path, headers_only=True)
                return
            if path == "/api/health":
                data = json.dumps(
                    health_payload(
                        config.root,
                        config.module_registry,
                        config.workflow_registry,
                    )
                ).encode("utf-8")
                self._send_headers(
                    HTTPStatus.OK,
                    "application/json; charset=utf-8",
                    len(data),
                )
                return
            self._send_headers(
                HTTPStatus.NOT_FOUND,
                "application/json; charset=utf-8",
                len(b'{"error": "not found"}'),
            )

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _serve_live_websocket(self) -> None:
            if not websocket_upgrade_requested(self.headers):
                self._send_json(
                    {"error": "WebSocket upgrade required"},
                    status=HTTPStatus.UPGRADE_REQUIRED,
                )
                return
            key = self.headers.get("Sec-WebSocket-Key", "").strip()
            version = self.headers.get("Sec-WebSocket-Version", "").strip()
            host = self.headers.get("Host", "").strip()
            origin = self.headers.get("Origin", "").strip()
            try:
                decoded_key = base64.b64decode(key, validate=True)
            except (ValueError, binascii.Error):
                decoded_key = b""
            if len(decoded_key) != 16 or version != "13":
                self._send_json(
                    {"error": "invalid WebSocket handshake"},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            if not validate_websocket_origin(origin, host):
                self._send_json(
                    {"error": "WebSocket origin is not allowed"},
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            accept = websocket_accept_value(key)
            self.wfile.write(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n"
                    "\r\n"
                ).encode("ascii")
            )
            self.wfile.flush()
            configure_websocket_socket(self.connection)
            websocket = WebSocketConnection(self.rfile, self.wfile)
            server_address = websocket_server_address(self.server.server_address)
            session = LiveTransportSession(
                websocket,
                server_address,
                lambda route_path: (
                    route_dispatcher.match("GET", route_path) is not None
                ),
            )
            session.run()

        def _proxy_ide_method(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/ide/"):
                self._send_json(
                    {"error": "not found"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self._proxy_ide_request(parsed.path, parsed.query)

        def _proxy_ide_request(self, path: str, query: str) -> None:
            parts = path.split("/", 3)
            workspace_id = unquote(parts[2]) if len(parts) > 2 else ""
            if not workspace_id:
                self._send_json(
                    {"error": "IDE workspace is required"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            cookie_header = self.headers.get("Cookie", "")
            set_cookie = None
            if not state.ide_service.proxy_sessions.authorize(
                cookie_header,
                workspace_id,
            ):
                params = parse_qs(query)
                requested_workspace = str(
                    (params.get("workspace_id") or params.get("context_id") or [""])[0]
                )
                try:
                    if requested_workspace != workspace_id:
                        raise StateError("IDE workspace does not match its lease")
                    state.workspace_registry.validate(
                        workspace_id,
                        str((params.get("connection_id") or [""])[0]),
                        str((params.get("lease_token") or [""])[0]),
                    )
                    session = state.ide_service.proxy_sessions.create(workspace_id)
                    set_cookie = state.ide_service.proxy_sessions.cookie(
                        session,
                        workspace_id,
                    )
                except Exception as error:
                    self._send_json(
                        {"error": str(error)},
                        status=HTTPStatus.CONFLICT,
                    )
                    return
            try:
                report_path = f"/ide/{workspace_id}/_electroboy/csp-report"
                if path.rstrip("/") == report_path:
                    length = min(
                        int(self.headers.get("Content-Length", "0") or 0),
                        64 * 1024,
                    )
                    raw = self.rfile.read(length) if length else b"{}"
                    try:
                        report = json.loads(raw)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        report = {}
                    payload = state.ide_service.record_csp_violation(
                        report,
                        workspace_id,
                    )
                    self._send_json(payload)
                    return
                endpoint = state.ide_service.proxy_endpoint(workspace_id)
                state.ide_service.proxy.relay(
                    self,
                    endpoint,
                    set_cookie=set_cookie,
                    egress_mode=state.ide_service.proxy_egress_mode(workspace_id),
                    report_uri=report_path,
                )
            except Exception as error:
                self._send_json(
                    {"error": str(error)},
                    status=HTTPStatus.BAD_GATEWAY,
                )

        def _dispatch_registered_route(
            self,
            method: str,
            path: str,
            query: str,
        ) -> bool:
            self._frontend_debug_route = (
                method,
                path,
                query,
                time.perf_counter(),
            )
            self._frontend_debug_response_recorded = False
            try:
                return route_dispatcher.dispatch(
                    RouteRequest(
                        method=method,
                        path=path,
                        query=query,
                        services=route_services,
                        config=config,
                        transport=self,
                        operations=route_operations,
                    )
                )
            finally:
                self._frontend_debug_route = None

        def _send_splash_image(
            self,
            resource: str = SPLASH_IMAGE_RESOURCE,
            *,
            headers_only: bool = False,
        ) -> None:
            try:
                data = splash_image_bytes(resource)
            except FileNotFoundError:
                self._send_json(
                    {"error": "splash image not found"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self._send_headers(HTTPStatus.OK, "image/png", len(data))
            if not headers_only:
                self.wfile.write(data)

        def _send_service_asset(
            self,
            path: str,
            *,
            headers_only: bool = False,
        ) -> None:
            relative_path = path.removeprefix(SERVICE_STATIC_ROUTE_PREFIX)
            try:
                data = read_service_binary_asset(
                    relative_path,
                    config.module_registry,
                    config.workflow_registry,
                )
            except FileNotFoundError:
                self._send_json(
                    {"error": "service asset not found"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            if relative_path.endswith((".html", ".js", ".css")):
                text = data.decode("utf-8")
                text = _apply_service_asset_replacements(text)
                if relative_path.endswith(".html"):
                    text = with_theme_assets(text)
                data = text.encode("utf-8")
            self._send_headers(
                HTTPStatus.OK,
                service_asset_content_type(relative_path),
                len(data),
            )
            if not headers_only:
                self.wfile.write(data)

        def _send_pane_window(self, path: str) -> None:
            kind = path.rsplit("/", 1)[-1].strip()
            if kind not in {
                "agent",
                "agenda",
                "assignments",
                "artifact",
                "calendar",
                "corkboard",
                "code-learner",
                "ide",
                "media",
                "latex",
                "mind-map",
                "progress",
                "scratch",
                "status",
                "input",
                "shell",
            }:
                self._send_json(
                    {"error": "unknown pane"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self._send_text(
                pane_window_html(kind, config.workflow_registry),
                "text/html; charset=utf-8",
            )

        def _stream_session_events(self, session: AgentSession) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            last_event_id = self._last_event_id()
            try:
                while True:
                    events = session.wait_for_events_after(last_event_id, timeout=15)
                    events = _limited_session_replay_events(events)
                    if not events and session.is_active():
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        continue
                    for event in events:
                        event_id = int(event["id"])
                        self.wfile.write(f"id: {event_id}\n".encode("utf-8"))
                        self.wfile.write(b"event: agent-event\n")
                        self.wfile.write(
                            f"data: {json.dumps(event, sort_keys=True)}\n\n".encode(
                                "utf-8"
                            )
                        )
                        self.wfile.flush()
                        last_event_id = event_id
                    if not session.is_active():
                        break
            except (BrokenPipeError, ConnectionError, OSError):
                return

        def _stream_agent_events(self, context_id: str) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            last_event_ids = _parse_agent_event_cursor(
                self.headers.get("Last-Event-ID", "")
            )
            last_keep_alive = time.monotonic()
            try:
                while True:
                    with route_services.contexts.lock:
                        try:
                            context = route_services.contexts.require(context_id)
                        except StateError:
                            return
                        sessions = route_services.sessions.for_context(context)
                        selected_session_id = context.selected_session_id
                    session_ids = {session.session_id for session in sessions}
                    for session_id in last_event_ids.keys() - session_ids:
                        last_event_ids.pop(session_id, None)
                    streamable_sessions = [
                        session
                        for session in sessions
                        if session.is_active()
                        or session.session_id == selected_session_id
                    ]
                    emitted = False
                    for session in streamable_sessions:
                        session_id = session.session_id
                        last_event_id = last_event_ids.get(session_id, 0)
                        events = _limited_session_replay_events(
                            session.events_after(last_event_id)
                        )
                        for event in events:
                            payload = {
                                "session_id": session_id,
                                "event": event,
                            }
                            last_event_ids[session_id] = int(event["id"])
                            cursor_id = _agent_event_cursor_id(last_event_ids)
                            self.wfile.write(f"id: {cursor_id}\n".encode())
                            self.wfile.write(b"event: agent-event\n")
                            self.wfile.write(
                                (
                                    f"data: {json.dumps(payload, sort_keys=True)}\n\n"
                                ).encode("utf-8")
                            )
                            self.wfile.flush()
                            emitted = True
                    now = time.monotonic()
                    if emitted:
                        last_keep_alive = now
                    elif now - last_keep_alive >= 15:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        last_keep_alive = now
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionError, OSError):
                return

        def _stream_artifact_events(
            self,
            targets: list[tuple[str, Path]],
        ) -> None:
            last_signatures: dict[tuple[str, Path], dict[str, object]] = {
                (artifact, document_path): _file_signature(document_path)
                for artifact, document_path in targets
            }
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            event_id = 1
            last_keep_alive = time.monotonic()
            try:
                while True:
                    emitted = False
                    for artifact, document_path in targets:
                        key = (artifact, document_path)
                        signature = _file_signature(document_path)
                        if signature == last_signatures.get(key):
                            continue
                        payload = {
                            "artifact": artifact,
                            "path": str(document_path),
                            "signature": signature,
                        }
                        self.wfile.write(f"id: {event_id}\n".encode("utf-8"))
                        self.wfile.write(b"event: artifact-event\n")
                        self.wfile.write(
                            f"data: {json.dumps(payload, sort_keys=True)}\n\n".encode(
                                "utf-8"
                            )
                        )
                        self.wfile.flush()
                        event_id += 1
                        last_signatures[key] = signature
                        emitted = True
                    now = time.monotonic()
                    if emitted:
                        last_keep_alive = now
                    elif now - last_keep_alive >= 15:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        last_keep_alive = now
                    time.sleep(0.75)
            except (BrokenPipeError, ConnectionError, OSError):
                return

        def _stream_progress_events(
            self,
            context_id: str,
            project_root: Path,
            snapshot_operation: Callable[[Path], tuple[str, bool]],
        ) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            last_snapshot = ""
            emitted_issues: set[tuple[str, str]] = set()
            event_id = 1
            try:
                while True:
                    text, ok = snapshot_operation(project_root)
                    running = state.has_running_progress_agent(context_id)
                    payload = {
                        "type": "snapshot" if ok else "error",
                        "text": text,
                        "running": running,
                    }
                    snapshot = json.dumps(payload, sort_keys=True)
                    if snapshot != last_snapshot:
                        self.wfile.write(f"id: {event_id}\n".encode("utf-8"))
                        self.wfile.write(b"event: progress-event\n")
                        self.wfile.write(f"data: {snapshot}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        event_id += 1
                        last_snapshot = snapshot
                        for issue in progress_issue_events(text):
                            issue_key = (
                                str(issue["severity"]),
                                str(issue["summary"]),
                            )
                            if issue_key in emitted_issues:
                                continue
                            issue_payload = json.dumps(issue, sort_keys=True)
                            self.wfile.write(f"id: {event_id}\n".encode("utf-8"))
                            self.wfile.write(b"event: progress-issue\n")
                            self.wfile.write(
                                f"data: {issue_payload}\n\n".encode("utf-8")
                            )
                            self.wfile.flush()
                            event_id += 1
                            emitted_issues.add(issue_key)
                    else:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    if not running:
                        break
                    time.sleep(1)
            except (BrokenPipeError, ConnectionError, OSError, StateError):
                return

        def _context_id(self, query: str) -> str:
            params = parse_qs(query)
            return str((params.get("context_id") or [""])[0])

        def _read_json_body(self) -> dict[str, object]:
            try:
                content_length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError as error:
                raise ValueError("invalid Content-Length") from error
            if content_length <= 0:
                return {}
            body = self.rfile.read(content_length).decode("utf-8")
            if not body.strip():
                return {}
            try:
                payload = json.loads(body)
            except json.JSONDecodeError as error:
                raise ValueError("request body is not valid JSON") from error
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            return payload

        def _last_event_id(self) -> int:
            header = self.headers.get("Last-Event-ID", "")
            try:
                return int(header)
            except ValueError:
                return 0

        def _send_download(
            self,
            text: str,
            filename: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            data = text.encode("utf-8")
            safe_name = _download_name_part(filename)
            if not safe_name.endswith(".md"):
                safe_name = f"{safe_name}.md"
            self._send_binary_download(
                data,
                safe_name,
                "text/markdown; charset=utf-8",
                status=status,
            )

        def _send_binary_download(
            self,
            data: bytes,
            filename: str,
            content_type: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            safe_name = _download_name_part(filename)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{safe_name}"',
            )
            self.end_headers()
            self.wfile.write(data)

        def _send_text(
            self,
            text: str,
            content_type: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            if content_type.startswith("text/html"):
                text = with_theme_assets(text)
            data = text.encode("utf-8")
            self._send_headers(status, content_type, len(data))
            self.wfile.write(data)

        def _send_json(
            self,
            payload: dict[str, object],
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            data = json.dumps(payload, sort_keys=True).encode("utf-8")
            self._send_headers(
                status,
                "application/json; charset=utf-8",
                len(data),
            )
            self.wfile.write(data)

        def _send_headers(
            self,
            status: HTTPStatus,
            content_type: str,
            content_length: int,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(content_length))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

    return ElectroBoyRequestHandler
