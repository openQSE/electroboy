"""Stable service interfaces exposed to workflow and module plugins."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Protocol, TypeVar

from .agent_backend import AgentBackend, AgentSelection
from .context import BrowserContext, ContextStore
from .registry import WorkflowRegistry
from .sessions import AgentSession, AgentSessionError
from .workspaces import WorkspaceRegistry

ControllerT = TypeVar("ControllerT")


class ServiceLock(Protocol):
    """Context-manager surface required for synchronized service state."""

    def __enter__(self) -> object: ...

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None: ...


class ContextServices(Protocol):
    """Browser context and active-project operations available to plugins."""

    @property
    def lock(self) -> ServiceLock: ...

    def require(self, context_id: str) -> BrowserContext: ...

    def require_no_active_agent(self, context: BrowserContext) -> None: ...

    def command_root(self, context: BrowserContext) -> Path | None: ...

    def active_project_root(self, context_id: str) -> Path: ...

    def project_payload(self, context_id: str) -> dict[str, object]: ...

    def create(
        self,
        connection_id: str = "",
        workflow_id: str = "",
    ) -> dict[str, object]: ...

    def project_mode(self, context_id: str) -> str: ...

    def project_status_payload(self, context_id: str) -> dict[str, object]: ...

    def workflow_payload(self, context_id: str) -> dict[str, object]: ...

    def deactivate_project(
        self,
        context_id: str,
        *,
        terminate_agents: bool = False,
    ) -> dict[str, object]: ...

    def requirements_document_root(self, context_id: str) -> Path: ...

    def command_root_for(self, context_id: str) -> Path: ...


class WorkspaceServices(Protocol):
    """Durable workspace lifecycle exposed to workflows and modules."""

    @property
    def lock(self) -> ServiceLock: ...

    def reserve_project(
        self,
        current_workspace_id: str,
        *,
        workflow_id: str,
        project_kind: str,
        project_identity: str,
        name: str,
    ) -> tuple[BrowserContext, bool]: ...

    def persist(self, workspace_id: str) -> None: ...

    def resolve_shared_singleton(
        self,
        current_workspace_id: str,
        *,
        workflow_id: str,
        owner_key: str,
        name: str,
        connection_id: str,
    ) -> tuple[BrowserContext, str, bool]: ...

    def metadata(self, workspace_id: str) -> dict[str, object]: ...

    def payload(self, workflow_id: str = "") -> dict[str, object]: ...

    def clear(
        self,
        workflow_id: str,
        workspace_ids: list[str] | None = None,
    ) -> dict[str, object]: ...

    def attach(
        self,
        current_workspace_id: str,
        target_workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def detach(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def close(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> None: ...

    def heartbeat(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def validate(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> None: ...

    def save_client_state(
        self,
        workspace_id: str,
        state: dict[str, object],
    ) -> dict[str, object]: ...

    def connection_state(
        self,
        workspace_id: str,
        connection_id: str,
        namespace: str,
    ) -> dict[str, object]: ...


class SessionServices(Protocol):
    """Agent-session lifecycle operations available to plugins."""

    def workspace_backend_payload(self, workspace_id: str) -> dict[str, object]: ...

    def set_workspace_backend(self, workspace_id: str, binary: str) -> dict[str, object]: ...

    def workspace_agent_sessions(self, workspace_id: str) -> list[dict[str, object]]: ...

    def resume_record(
        self, root: Path, kind: str, session_id: str, scope_key: str = "",
    ) -> dict[str, object] | None: ...

    def resolve_workspace_selection(
        self, workspace_id: str, binary: str = "",
        records: Iterable[dict[str, object] | None] = (),
    ) -> AgentSelection: ...

    def all_records(self) -> list[dict[str, object]]: ...

    def transcript_exists(self, session_id: str) -> bool: ...

    def validate_completed_records(self, session_ids: list[str]) -> None: ...

    def purge_completed_records(self, session_ids: list[str]) -> None: ...

    def provider_history(
        self, root: Path, kind: str, scope_key: str = "", *, provider: str = ""
    ) -> list[dict[str, object]]: ...

    def runtime_factory(self, workspace_id: str): ...

    def prepare(
        self,
        context: BrowserContext,
        session: AgentSession,
        selection: AgentSelection | None = None,
    ) -> AgentSession: ...

    def record(self, context: BrowserContext, session: AgentSession) -> None: ...

    def for_context(self, context: BrowserContext) -> list[AgentSession]: ...

    def require_locks_available(
        self,
        context: BrowserContext,
        requested_locks: frozenset[str],
    ) -> None: ...

    def terminate(self, sessions: list[AgentSession]) -> bool: ...

    def clear(
        self,
        context: BrowserContext,
        sessions: list[AgentSession],
    ) -> None: ...

    def terminate_workflow(self, context_id: str) -> bool: ...

    def terminate_kind(self, context_id: str, kind: str) -> None: ...

    def terminate_session(self, context_id: str, session_id: str) -> dict[str, object]: ...

    def terminate_selected(self, context_id: str) -> dict[str, object]: ...

    def payload(self, context_id: str) -> dict[str, object]: ...

    def select(self, context_id: str, session_id: str) -> dict[str, object]: ...

    def rename(
        self,
        context_id: str,
        session_id: str,
        name: str,
    ) -> dict[str, object]: ...

    def selected(self, context_id: str) -> AgentSession | None: ...

    def by_id(self, context_id: str, session_id: str) -> AgentSession: ...

    def current(
        self,
        context_id: str,
        kind: str,
        session_id: str = "",
    ) -> AgentSession | None: ...

    def attach(self, context_id: str, session_id: str) -> dict[str, object]: ...

    def send_message(
        self,
        context_id: str,
        session_id: str,
        message: str,
    ) -> None: ...

    def send_selected_message(self, context_id: str, message: str) -> None: ...

    def send_key(self, context_id: str, session_id: str, key: str) -> None: ...

    def send_selected_key(self, context_id: str, key: str) -> None: ...

    def send_raw(self, context_id: str, session_id: str, data: str) -> None: ...

    def send_selected_raw(self, context_id: str, data: str) -> None: ...

    def interrupt(self, context_id: str, session_id: str) -> None: ...

    def interrupt_selected(self, context_id: str) -> None: ...

    def interrupt_kind(self, context_id: str, kind: str) -> None: ...

    def resize_selected(self, context_id: str, columns: int, rows: int) -> None: ...

    def resize(
        self,
        context_id: str,
        session_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def resize_kind(
        self,
        context_id: str,
        kind: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def start_project_shell(
        self,
        context_id: str,
    ) -> tuple[AgentSession, bool]: ...

    def project_shells(self, context_id: str) -> list[dict[str, object]]: ...

    def send_project_shell_input(
        self,
        context_id: str,
        data: str,
        session_id: str = "",
    ) -> None: ...

    def resize_project_shell(
        self,
        context_id: str,
        columns: int,
        rows: int,
        session_id: str = "",
    ) -> None: ...

    def stop_project_shell(
        self,
        context_id: str,
        session_id: str = "",
    ) -> dict[str, object]: ...

class ProjectFileServices(Protocol):
    """Filesystem roots exposed to plugins without the service runtime."""

    @property
    def service_root(self) -> Path: ...

    @property
    def state_root(self) -> Path: ...


class WorkflowServices(Protocol):
    """Registered workflow metadata exposed to plugins."""

    @property
    def registry(self) -> WorkflowRegistry: ...

    def controller(
        self,
        workflow_id: str,
        expected_type: type[ControllerT],
    ) -> ControllerT: ...

    def select_stage(
        self,
        context_id: str,
        stage: str,
    ) -> dict[str, object]: ...

    def bind_registry(self, registry: WorkflowRegistry) -> None: ...


class IDEServices(Protocol):
    """Workspace-scoped IDE operations exposed to capability modules."""

    def runtime_status(self) -> dict[str, object]: ...

    def install(self) -> dict[str, object]: ...

    def set_color_scheme(
        self, context_id: str, theme: dict[str, object]
    ) -> dict[str, object]: ...

    def start(self, context_id: str) -> dict[str, object]: ...

    def status(self, context_id: str) -> dict[str, object]: ...

    def stop(self, context_id: str, reason: str = "requested") -> dict[str, object]: ...

    def open_location(
        self,
        context_id: str,
        location: dict[str, object],
    ) -> dict[str, object]: ...

    def diagnostics(self, context_id: str) -> dict[str, object]: ...

    def record_input_event(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]: ...

    def configuration(self, context_id: str) -> dict[str, object]: ...

    def configure(
        self,
        context_id: str,
        values: dict[str, object],
    ) -> dict[str, object]: ...

    def network_status(self, context_id: str) -> dict[str, object]: ...

    def configure_network(
        self,
        context_id: str,
        *,
        mode: str,
        rules: object,
        temporary_rules: object,
        audit_acknowledged: bool,
    ) -> dict[str, object]: ...

    def clear_network_events(self, context_id: str) -> dict[str, object]: ...

    def editor_context(self, context_id: str) -> dict[str, object] | None: ...

    def neovim_status(self, context_id: str) -> dict[str, object]: ...

    def launch_neovim(self, context_id: str) -> dict[str, object]: ...

    def configure_neovim(
        self,
        context_id: str,
        *,
        enabled: bool,
        executable: str,
    ) -> dict[str, object]: ...

    def record_csp_violation(
        self,
        context_id: str,
        payload: object,
    ) -> dict[str, object]: ...

    def attach_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]: ...

    def detach_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]: ...


@dataclass(frozen=True)
class ServiceServices:
    """The complete, typed dependency surface passed to plugins."""

    contexts: ContextServices
    workspaces: WorkspaceServices
    sessions: SessionServices
    files: ProjectFileServices
    workflows: WorkflowServices
    ide: IDEServices


class ServiceRuntimeBackend(Protocol):
    """Internal runtime surface used only by core service adapters."""

    root: Path
    state_root: Path
    context_store: ContextStore
    agent_backend: AgentBackend
    workspace_registry: WorkspaceRegistry
    lock: ServiceLock

    def provider_history(
        self, root: Path, kind: str, scope_key: str = "", *, provider: str = ""
    ) -> list[dict[str, object]]: ...

    def _context_locked(self, context_id: str) -> BrowserContext: ...

    def _require_no_active_agent_locked(self, context: BrowserContext) -> None: ...

    def _command_root_locked(self, context: BrowserContext) -> Path | None: ...

    def active_project_root(self, context_id: str) -> Path: ...

    def project_payload(self, context_id: str) -> dict[str, object]: ...

    def create_context(
        self,
        connection_id: str = "",
        workflow_id: str = "",
    ) -> dict[str, object]: ...

    def workspace_payload(self, workflow_id: str = "") -> dict[str, object]: ...

    def clear_workspaces(
        self,
        workflow_id: str,
        workspace_ids: list[str] | None = None,
    ) -> dict[str, object]: ...

    def attach_workspace(
        self,
        current_workspace_id: str,
        target_workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def detach_workspace(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def heartbeat_workspace(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]: ...

    def project_mode(self, context_id: str) -> str: ...

    def project_status_payload(self, context_id: str) -> dict[str, object]: ...

    def workflow_payload(self, context_id: str) -> dict[str, object]: ...

    def deactivate_project(
        self,
        context_id: str,
        *,
        terminate_agents: bool = False,
    ) -> dict[str, object]: ...

    def requirements_document_root(self, context_id: str) -> Path: ...

    def command_root(self, context_id: str) -> Path: ...

    def _prepare_session_locked(
        self,
        context: BrowserContext,
        session: AgentSession,
        selection: AgentSelection | None = None,
    ) -> AgentSession: ...

    def _context_sessions_locked(
        self,
        context: BrowserContext,
    ) -> list[AgentSession]: ...

    def _require_session_locks_available_locked(
        self,
        context: BrowserContext,
        requested_locks: frozenset[str],
    ) -> None: ...

    def _terminate_sessions(self, sessions: list[AgentSession]) -> bool: ...

    def _clear_sessions_locked(
        self,
        context: BrowserContext,
        sessions: list[AgentSession],
    ) -> None: ...

    def _terminate_workflow_sessions(self, context_id: str) -> bool: ...

    def _terminate_requirements_session(self, context_id: str) -> None: ...

    def _terminate_design_session(self, context_id: str) -> None: ...

    def terminate_session(
        self,
        context_id: str,
        session_id: str,
    ) -> dict[str, object]: ...

    def terminate_selected_session(self, context_id: str) -> dict[str, object]: ...

    def session_payload(self, context_id: str) -> dict[str, object]: ...

    def session_registry_payload(self) -> dict[str, object]: ...

    def session_transcript_exists(self, session_id: str) -> bool: ...

    def validate_completed_session_records(self, session_ids: list[str]) -> None: ...

    def purge_completed_session_records(self, session_ids: list[str]) -> None: ...

    def select_session(
        self,
        context_id: str,
        session_id: str,
    ) -> dict[str, object]: ...

    def rename_session(
        self,
        context_id: str,
        session_id: str,
        name: str,
    ) -> dict[str, object]: ...

    def selected_session(self, context_id: str) -> AgentSession | None: ...

    def session_by_id(self, context_id: str, session_id: str) -> AgentSession: ...

    def attach_session(
        self,
        context_id: str,
        session_id: str,
    ) -> dict[str, object]: ...

    def send_session_message(
        self,
        context_id: str,
        session_id: str,
        message: str,
    ) -> None: ...

    def send_selected_session_message(
        self,
        context_id: str,
        message: str,
    ) -> None: ...

    def send_selected_session_key(self, context_id: str, key: str) -> None: ...

    def send_session_key(
        self,
        context_id: str,
        session_id: str,
        key: str,
    ) -> None: ...

    def send_selected_session_raw(self, context_id: str, data: str) -> None: ...

    def send_session_raw(
        self,
        context_id: str,
        session_id: str,
        data: str,
    ) -> None: ...

    def interrupt_selected_session(self, context_id: str) -> None: ...

    def interrupt_session(self, context_id: str, session_id: str) -> None: ...

    def resize_selected_session(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def resize_session(
        self,
        context_id: str,
        session_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def current_requirements_session(
        self,
        context_id: str,
    ) -> AgentSession | None: ...

    def current_design_session(self, context_id: str) -> AgentSession | None: ...

    def current_design_review_session(
        self,
        context_id: str,
    ) -> AgentSession | None: ...

    def current_documentation_session(
        self,
        context_id: str,
    ) -> AgentSession | None: ...

    def current_project_shell_session(
        self,
        context_id: str,
        session_id: str = "",
    ) -> AgentSession | None: ...

    def interrupt_requirements_agent(self, context_id: str) -> None: ...

    def interrupt_design_agent(self, context_id: str) -> None: ...

    def interrupt_design_review_agent(self, context_id: str) -> None: ...

    def resize_requirements_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def resize_design_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def resize_design_review_agent(
        self,
        context_id: str,
        columns: int,
        rows: int,
    ) -> None: ...

    def project_shell_payloads(
        self,
        context_id: str,
    ) -> list[dict[str, object]]: ...

    def start_project_shell(
        self,
        context_id: str,
    ) -> tuple[AgentSession, bool]: ...

    def send_project_shell_input(
        self,
        context_id: str,
        data: str,
        session_id: str = "",
    ) -> None: ...

    def resize_project_shell(
        self,
        context_id: str,
        columns: int,
        rows: int,
        session_id: str = "",
    ) -> None: ...

    def stop_project_shell(
        self,
        context_id: str,
        session_id: str = "",
    ) -> dict[str, object]: ...

    def workflow_controller(self, workflow_id: str) -> object: ...

    def select_workflow_stage(
        self,
        context_id: str,
        stage: str,
    ) -> dict[str, object]: ...

    def bind_workflow_registry(self, registry: WorkflowRegistry) -> None: ...

    def ide_runtime_status(self) -> dict[str, object]: ...

    def install_ide_runtime(self) -> dict[str, object]: ...

    def start_ide(self, context_id: str) -> dict[str, object]: ...

    def ide_status(self, context_id: str) -> dict[str, object]: ...

    def stop_ide(
        self,
        context_id: str,
        reason: str = "requested",
    ) -> dict[str, object]: ...

    def open_ide_location(
        self,
        context_id: str,
        location: dict[str, object],
    ) -> dict[str, object]: ...

    def ide_diagnostics(self, context_id: str) -> dict[str, object]: ...

    def record_ide_input_event(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]: ...

    def ide_configuration(self, context_id: str) -> dict[str, object]: ...

    def set_ide_color_scheme(
        self, context_id: str, theme: dict[str, object]
    ) -> dict[str, object]: ...

    def configure_ide(
        self,
        context_id: str,
        values: dict[str, object],
    ) -> dict[str, object]: ...

    def ide_network_status(self, context_id: str) -> dict[str, object]: ...

    def configure_ide_network(
        self,
        context_id: str,
        *,
        mode: str,
        rules: object,
        temporary_rules: object,
        audit_acknowledged: bool,
    ) -> dict[str, object]: ...

    def clear_ide_network_events(self, context_id: str) -> dict[str, object]: ...

    def record_ide_csp_violation(
        self,
        context_id: str,
        payload: object,
    ) -> dict[str, object]: ...

    def ide_editor_context(self, context_id: str) -> dict[str, object] | None: ...

    def ide_neovim_status(self, context_id: str) -> dict[str, object]: ...

    def launch_ide_neovim(self, context_id: str) -> dict[str, object]: ...

    def configure_ide_neovim(
        self,
        context_id: str,
        *,
        enabled: bool,
        executable: str,
    ) -> dict[str, object]: ...

    def attach_ide_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]: ...

    def detach_ide_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]: ...


@dataclass(frozen=True)
class RuntimeContextServices:
    runtime: ServiceRuntimeBackend

    @property
    def lock(self) -> ServiceLock:
        return self.runtime.context_store.lock

    def require(self, context_id: str) -> BrowserContext:
        return self.runtime._context_locked(context_id)

    def require_no_active_agent(self, context: BrowserContext) -> None:
        self.runtime._require_no_active_agent_locked(context)

    def command_root(self, context: BrowserContext) -> Path | None:
        return self.runtime._command_root_locked(context)

    def active_project_root(self, context_id: str) -> Path:
        return self.runtime.active_project_root(context_id)

    def project_payload(self, context_id: str) -> dict[str, object]:
        return self.runtime.project_payload(context_id)

    def create(
        self,
        connection_id: str = "",
        workflow_id: str = "",
    ) -> dict[str, object]:
        return self.runtime.create_context(connection_id, workflow_id)

    def project_mode(self, context_id: str) -> str:
        return self.runtime.project_mode(context_id)

    def project_status_payload(self, context_id: str) -> dict[str, object]:
        return self.runtime.project_status_payload(context_id)

    def workflow_payload(self, context_id: str) -> dict[str, object]:
        return self.runtime.workflow_payload(context_id)

    def deactivate_project(
        self,
        context_id: str,
        *,
        terminate_agents: bool = False,
    ) -> dict[str, object]:
        return self.runtime.deactivate_project(
            context_id,
            terminate_agents=terminate_agents,
        )

    def requirements_document_root(self, context_id: str) -> Path:
        return self.runtime.requirements_document_root(context_id)

    def command_root_for(self, context_id: str) -> Path:
        return self.runtime.command_root(context_id)


@dataclass(frozen=True)
class RuntimeWorkspaceServices:
    runtime: ServiceRuntimeBackend

    @property
    def lock(self) -> ServiceLock:
        return self.runtime.workspace_registry.lock

    def reserve_project(
        self,
        current_workspace_id: str,
        *,
        workflow_id: str,
        project_kind: str,
        project_identity: str,
        name: str,
    ) -> tuple[BrowserContext, bool]:
        return self.runtime.workspace_registry.reserve_project(
            current_workspace_id,
            workflow_id=workflow_id,
            project_kind=project_kind,
            project_identity=project_identity,
            name=name,
        )

    def persist(self, workspace_id: str) -> None:
        self.runtime.workspace_registry.persist(workspace_id)

    def resolve_shared_singleton(
        self,
        current_workspace_id: str,
        *,
        workflow_id: str,
        owner_key: str,
        name: str,
        connection_id: str,
    ) -> tuple[BrowserContext, str, bool]:
        return self.runtime.workspace_registry.resolve_shared_singleton(
            current_workspace_id,
            workflow_id=workflow_id,
            owner_key=owner_key,
            name=name,
            connection_id=connection_id,
        )

    def metadata(self, workspace_id: str) -> dict[str, object]:
        return self.runtime.workspace_registry.metadata(workspace_id)

    def payload(self, workflow_id: str = "") -> dict[str, object]:
        return self.runtime.workspace_payload(workflow_id=workflow_id)

    def clear(
        self,
        workflow_id: str,
        workspace_ids: list[str] | None = None,
    ) -> dict[str, object]:
        return self.runtime.clear_workspaces(workflow_id, workspace_ids)

    def attach(
        self,
        current_workspace_id: str,
        target_workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        return self.runtime.attach_workspace(
            current_workspace_id,
            target_workspace_id,
            connection_id,
            lease_token,
        )

    def detach(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        return self.runtime.detach_workspace(
            workspace_id,
            connection_id,
            lease_token,
        )

    def close(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> None:
        self.runtime.workspace_registry.close(
            workspace_id,
            connection_id,
            lease_token,
        )

    def heartbeat(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> dict[str, object]:
        return self.runtime.heartbeat_workspace(
            workspace_id,
            connection_id,
            lease_token,
        )

    def validate(
        self,
        workspace_id: str,
        connection_id: str,
        lease_token: str,
    ) -> None:
        self.runtime.workspace_registry.validate(
            workspace_id,
            connection_id,
            lease_token,
        )

    def save_client_state(
        self,
        workspace_id: str,
        state: dict[str, object],
    ) -> dict[str, object]:
        return self.runtime.workspace_registry.save_client_state(
            workspace_id,
            state,
        )

    def connection_state(
        self,
        workspace_id: str,
        connection_id: str,
        namespace: str,
    ) -> dict[str, object]:
        return self.runtime.workspace_registry.connection_state(
            workspace_id,
            connection_id,
            namespace,
        )


@dataclass(frozen=True)
class RuntimeSessionServices:
    runtime: ServiceRuntimeBackend

    def workspace_backend_payload(self, workspace_id: str) -> dict[str, object]:
        backend = self.runtime.agent_backend
        binary = self.runtime.workspace_registry.agent_default(workspace_id, backend.binary)
        context = self.runtime.context_store.require(workspace_id)
        root = context.active_project_root or self.runtime.root
        return backend.payload(root, binary)

    def set_workspace_backend(self, workspace_id: str, binary: str) -> dict[str, object]:
        context = self.runtime.context_store.require(workspace_id)
        root = context.active_project_root or self.runtime.root
        self.runtime.agent_backend.resolve(binary, root)
        self.runtime.workspace_registry.set_agent_default(workspace_id, binary)
        return self.workspace_backend_payload(workspace_id)

    def workspace_agent_sessions(self, workspace_id: str) -> list[dict[str, object]]:
        self.runtime.context_store.require(workspace_id)
        result = []
        for entry in self.runtime.session_registry_payload().get("sessions", []):
            if not isinstance(entry, dict) or entry.get("workspace_id") != workspace_id:
                continue
            metadata = entry.get("metadata") or {}
            if not isinstance(metadata, dict) or entry.get("kind") == "project-shell":
                continue
            result.append({
                "session_id": entry.get("session_id"),
                "name": entry.get("name") or entry.get("label"),
                "status": entry.get("status"),
                "provider": metadata.get("provider"),
                "provider_binary": metadata.get("provider_binary"),
                "provider_executable": metadata.get("provider_executable"),
                "selection_status": metadata.get("selection_status"),
                "provider_session_id": metadata.get("provider_session_id"),
                "project_root": entry.get("active_project_root"),
                "workspace_id": workspace_id,
            })
        return result

    def resume_record(
        self, root: Path, kind: str, session_id: str, scope_key: str = "",
    ) -> dict[str, object] | None:
        requested = session_id.strip().lower()
        if not requested:
            return None
        for entry in self.runtime.session_registry_payload().get("sessions", []):
            if not isinstance(entry, dict) or entry.get("kind") != kind:
                continue
            if Path(str(entry.get("cwd") or ".")).resolve() != root.resolve():
                continue
            metadata = entry.get("metadata")
            if not isinstance(metadata, dict):
                continue
            if scope_key and metadata.get("creative_scope_key") != scope_key:
                continue
            if requested in {
                str(metadata.get("provider_session_id") or "").lower(),
                str(entry.get("session_id") or "").lower(),
            }:
                return entry
        return None

    def resolve_workspace_selection(
        self, workspace_id: str, binary: str = "",
        records: Iterable[dict[str, object] | None] = (),
    ) -> AgentSelection:
        with self.runtime.lock:
            context = self.runtime.context_store.require(workspace_id)
            root = context.active_project_root or self.runtime.root
            selected = binary or self.runtime.workspace_registry.agent_default(
                workspace_id, self.runtime.agent_backend.binary,
            )
            if records and selected:
                recorded = [
                    r for r in records
                    if r and (r.get("metadata") or r).get("provider_binary") == selected
                ]
                if recorded:
                    return self.runtime.agent_backend.resolve_recorded(selected, recorded)
            if not selected or (
                not binary
                and selected not in self.runtime.agent_backend.payload(root)["backends"]
            ):
                selected = str(self.runtime.agent_backend.payload(root)["backend"])
            selection = self.runtime.agent_backend.resolve(selected, root)
            for record in records:
                if not record:
                    continue
                metadata = record.get("metadata") or record
                provider = metadata.get("provider")
                if provider and provider != selection.provider:
                    raise AgentSessionError("Agent session uses a different provider.")
            return selection

    def all_records(self) -> list[dict[str, object]]:
        return self.runtime.session_registry_payload().get("sessions", [])

    def transcript_exists(self, session_id: str) -> bool:
        return self.runtime.session_transcript_exists(session_id)

    def validate_completed_records(self, session_ids: list[str]) -> None:
        self.runtime.validate_completed_session_records(session_ids)

    def purge_completed_records(self, session_ids: list[str]) -> None:
        self.runtime.purge_completed_session_records(session_ids)

    def provider_history(
        self, root: Path, kind: str, scope_key: str = "", *, provider: str = ""
    ) -> list[dict[str, object]]:
        return self.runtime.provider_history(root, kind, scope_key, provider=provider)

    def runtime_factory(self, workspace_id: str):
        selection = self.resolve_workspace_selection(workspace_id)
        return self.runtime.agent_backend.selected_runtime_factory(selection)

    def prepare(
        self,
        context: BrowserContext,
        session: AgentSession,
        selection: AgentSelection | None = None,
    ) -> AgentSession:
        if selection is None and session.kind != "project-shell":
            selection = self.resolve_workspace_selection(
                context.context_id, str(session.metadata.get("provider_binary") or ""),
            )
        return self.runtime._prepare_session_locked(context, session, selection=selection)

    def record(self, context: BrowserContext, session: AgentSession) -> None:
        self.runtime._record_session_locked(context, session)

    def for_context(self, context: BrowserContext) -> list[AgentSession]:
        return self.runtime._context_sessions_locked(context)

    def require_locks_available(
        self,
        context: BrowserContext,
        requested_locks: frozenset[str],
    ) -> None:
        self.runtime._require_session_locks_available_locked(
            context,
            requested_locks,
        )

    def terminate(self, sessions: list[AgentSession]) -> bool:
        return self.runtime._terminate_sessions(sessions)

    def clear(
        self,
        context: BrowserContext,
        sessions: list[AgentSession],
    ) -> None:
        self.runtime._clear_sessions_locked(context, sessions)

    def terminate_workflow(self, context_id: str) -> bool:
        return self.runtime._terminate_workflow_sessions(context_id)

    def terminate_kind(self, context_id: str, kind: str) -> None:
        if kind == "requirements":
            self.runtime._terminate_requirements_session(context_id)
            return
        if kind == "design":
            self.runtime._terminate_design_session(context_id)
            return
        raise ValueError(f"unsupported workflow session kind: {kind}")

    def terminate_session(
        self,
        context_id: str,
        session_id: str,
    ) -> dict[str, object]:
        return self.runtime.terminate_session(context_id, session_id)

    def terminate_selected(self, context_id: str) -> dict[str, object]:
        return self.runtime.terminate_selected_session(context_id)

    def payload(self, context_id: str) -> dict[str, object]:
        return self.runtime.session_payload(context_id)

    def select(self, context_id: str, session_id: str) -> dict[str, object]:
        return self.runtime.select_session(context_id, session_id)

    def rename(
        self,
        context_id: str,
        session_id: str,
        name: str,
    ) -> dict[str, object]:
        return self.runtime.rename_session(context_id, session_id, name)

    def selected(self, context_id: str) -> AgentSession | None:
        return self.runtime.selected_session(context_id)

    def by_id(self, context_id: str, session_id: str) -> AgentSession:
        return self.runtime.session_by_id(context_id, session_id)

    def current(
        self,
        context_id: str,
        kind: str,
        session_id: str = "",
    ) -> AgentSession | None:
        if kind == "project-shell":
            return self.runtime.current_project_shell_session(
                context_id,
                session_id,
            )
        methods = {
            "requirements": self.runtime.current_requirements_session,
            "design": self.runtime.current_design_session,
            "design-review": self.runtime.current_design_review_session,
            "documentation": self.runtime.current_documentation_session,
        }
        try:
            method = methods[kind]
        except KeyError as error:
            raise ValueError(f"unsupported session kind: {kind}") from error
        return method(context_id)

    def attach(self, context_id: str, session_id: str) -> dict[str, object]:
        return self.runtime.attach_session(context_id, session_id)

    def send_message(
        self,
        context_id: str,
        session_id: str,
        message: str,
    ) -> None:
        self.runtime.send_session_message(context_id, session_id, message)

    def send_selected_message(self, context_id: str, message: str) -> None:
        self.runtime.send_selected_session_message(context_id, message)

    def send_selected_key(self, context_id: str, key: str) -> None:
        self.runtime.send_selected_session_key(context_id, key)

    def send_key(self, context_id: str, session_id: str, key: str) -> None:
        self.runtime.send_session_key(context_id, session_id, key)

    def send_selected_raw(self, context_id: str, data: str) -> None:
        self.runtime.send_selected_session_raw(context_id, data)

    def send_raw(self, context_id: str, session_id: str, data: str) -> None:
        self.runtime.send_session_raw(context_id, session_id, data)

    def interrupt_selected(self, context_id: str) -> None:
        self.runtime.interrupt_selected_session(context_id)

    def interrupt(self, context_id: str, session_id: str) -> None:
        self.runtime.interrupt_session(context_id, session_id)

    def interrupt_kind(self, context_id: str, kind: str) -> None:
        methods = {
            "requirements": self.runtime.interrupt_requirements_agent,
            "design": self.runtime.interrupt_design_agent,
            "design-review": self.runtime.interrupt_design_review_agent,
        }
        try:
            method = methods[kind]
        except KeyError as error:
            raise ValueError(
                f"unsupported interrupt session kind: {kind}"
            ) from error
        method(context_id)

    def resize_selected(self, context_id: str, columns: int, rows: int) -> None:
        self.runtime.resize_selected_session(context_id, columns, rows)

    def resize(
        self,
        context_id: str,
        session_id: str,
        columns: int,
        rows: int,
    ) -> None:
        self.runtime.resize_session(context_id, session_id, columns, rows)

    def resize_kind(
        self,
        context_id: str,
        kind: str,
        columns: int,
        rows: int,
    ) -> None:
        methods = {
            "requirements": self.runtime.resize_requirements_agent,
            "design": self.runtime.resize_design_agent,
            "design-review": self.runtime.resize_design_review_agent,
        }
        try:
            method = methods[kind]
        except KeyError as error:
            raise ValueError(
                f"unsupported resize session kind: {kind}"
            ) from error
        method(context_id, columns, rows)

    def start_project_shell(self, context_id: str) -> tuple[AgentSession, bool]:
        return self.runtime.start_project_shell(context_id)

    def project_shells(self, context_id: str) -> list[dict[str, object]]:
        return self.runtime.project_shell_payloads(context_id)

    def send_project_shell_input(
        self,
        context_id: str,
        data: str,
        session_id: str = "",
    ) -> None:
        self.runtime.send_project_shell_input(context_id, data, session_id)

    def resize_project_shell(
        self,
        context_id: str,
        columns: int,
        rows: int,
        session_id: str = "",
    ) -> None:
        self.runtime.resize_project_shell(
            context_id,
            columns,
            rows,
            session_id,
        )

    def stop_project_shell(
        self,
        context_id: str,
        session_id: str = "",
    ) -> dict[str, object]:
        return self.runtime.stop_project_shell(context_id, session_id)

@dataclass(frozen=True)
class RuntimeProjectFileServices:
    runtime: ServiceRuntimeBackend

    @property
    def service_root(self) -> Path:
        return self.runtime.root

    @property
    def state_root(self) -> Path:
        return self.runtime.state_root


@dataclass
class RuntimeWorkflowServices:
    runtime: ServiceRuntimeBackend
    _registry: WorkflowRegistry

    @property
    def registry(self) -> WorkflowRegistry:
        return self._registry

    def controller(
        self,
        workflow_id: str,
        expected_type: type[ControllerT],
    ) -> ControllerT:
        controller = self.runtime.workflow_controller(workflow_id)
        if not isinstance(controller, expected_type):
            raise TypeError(
                f"workflow controller has unexpected type: {workflow_id}"
            )
        return controller

    def select_stage(
        self,
        context_id: str,
        stage: str,
    ) -> dict[str, object]:
        return self.runtime.select_workflow_stage(context_id, stage)

    def bind_registry(self, registry: WorkflowRegistry) -> None:
        self.runtime.bind_workflow_registry(registry)
        self._registry = registry


@dataclass(frozen=True)
class RuntimeIDEServices:
    runtime: ServiceRuntimeBackend

    def runtime_status(self) -> dict[str, object]:
        return self.runtime.ide_runtime_status()

    def install(self) -> dict[str, object]:
        return self.runtime.install_ide_runtime()

    def set_color_scheme(
        self, context_id: str, theme: dict[str, object]
    ) -> dict[str, object]:
        return self.runtime.set_ide_color_scheme(context_id, theme)

    def start(self, context_id: str) -> dict[str, object]:
        return self.runtime.start_ide(context_id)

    def status(self, context_id: str) -> dict[str, object]:
        return self.runtime.ide_status(context_id)

    def stop(self, context_id: str, reason: str = "requested") -> dict[str, object]:
        return self.runtime.stop_ide(context_id, reason)

    def open_location(
        self,
        context_id: str,
        location: dict[str, object],
    ) -> dict[str, object]:
        return self.runtime.open_ide_location(context_id, location)

    def diagnostics(self, context_id: str) -> dict[str, object]:
        return self.runtime.ide_diagnostics(context_id)

    def record_input_event(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        return self.runtime.record_ide_input_event(context_id, payload)

    def configuration(self, context_id: str) -> dict[str, object]:
        return self.runtime.ide_configuration(context_id)

    def configure(
        self,
        context_id: str,
        values: dict[str, object],
    ) -> dict[str, object]:
        return self.runtime.configure_ide(context_id, values)

    def network_status(self, context_id: str) -> dict[str, object]:
        return self.runtime.ide_network_status(context_id)

    def configure_network(
        self,
        context_id: str,
        *,
        mode: str,
        rules: object,
        temporary_rules: object,
        audit_acknowledged: bool,
    ) -> dict[str, object]:
        return self.runtime.configure_ide_network(
            context_id,
            mode=mode,
            rules=rules,
            temporary_rules=temporary_rules,
            audit_acknowledged=audit_acknowledged,
        )

    def clear_network_events(self, context_id: str) -> dict[str, object]:
        return self.runtime.clear_ide_network_events(context_id)

    def editor_context(self, context_id: str) -> dict[str, object] | None:
        return self.runtime.ide_editor_context(context_id)

    def neovim_status(self, context_id: str) -> dict[str, object]:
        return self.runtime.ide_neovim_status(context_id)

    def launch_neovim(self, context_id: str) -> dict[str, object]:
        return self.runtime.launch_ide_neovim(context_id)

    def configure_neovim(
        self,
        context_id: str,
        *,
        enabled: bool,
        executable: str,
    ) -> dict[str, object]:
        return self.runtime.configure_ide_neovim(
            context_id,
            enabled=enabled,
            executable=executable,
        )

    def record_csp_violation(
        self,
        context_id: str,
        payload: object,
    ) -> dict[str, object]:
        return self.runtime.record_ide_csp_violation(context_id, payload)

    def attach_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]:
        return self.runtime.attach_ide_view(context_id, view_id)

    def detach_view(
        self,
        context_id: str,
        view_id: str,
    ) -> dict[str, object]:
        return self.runtime.detach_ide_view(context_id, view_id)


def build_service_services(
    runtime: ServiceRuntimeBackend,
    workflow_registry: WorkflowRegistry,
) -> ServiceServices:
    """Bind the core runtime to the public plugin service interfaces."""

    return ServiceServices(
        contexts=RuntimeContextServices(runtime),
        workspaces=RuntimeWorkspaceServices(runtime),
        sessions=RuntimeSessionServices(runtime),
        files=RuntimeProjectFileServices(runtime),
        workflows=RuntimeWorkflowServices(runtime, workflow_registry),
        ide=RuntimeIDEServices(runtime),
    )
