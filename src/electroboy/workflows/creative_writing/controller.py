"""Creative-writing browser workflow controller."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from electroboy.adapters.codex_sessions import CodexSessionSummary, codex_session_paths
from electroboy.artifact_types import (
    markdown_document_header,
    strip_document_type_header,
)
from electroboy.modules.creative_workspace import (
    CREATIVE_SCRATCHPAD_PATH,
    _create_creative_document,
    _create_creative_folder,
    _creative_agent_target,
    _creative_tree_payload,
    _creative_writing_command,
    _document_target_path,
    _empty_creative_trash,
    _ensure_creative_workspace,
    _existing_creative_project_root,
    _move_creative_entry,
    _permanently_delete_creative_trash_entry,
    _rename_creative_entry,
    _restore_creative_trash_entry,
    _set_creative_folder_color,
    _trash_creative_entry,
)
from electroboy.modules.session_history import (
    HiddenSessionHistory, clear_session_history, visible_session_history,
)
from electroboy.service.recent_projects import (
    remember_recent_project as _remember_recent_project,
)
from electroboy.service.services import ServiceServices
from electroboy.service.sessions import (
    AgentSession,
    AgentSessionError,
    normalize_session_name,
)
from electroboy.service.workflow_controller import BoundWorkflowController
from electroboy.service.agent_backend import resume_agent_binary

from .corkboard_provider import CreativeWritingCorkboardProvider
from .sessions import (
    CREATIVE_DOCUMENT_SCOPE,
    CREATIVE_GENERAL_SCOPE,
    CREATIVE_GENERAL_SCOPE_KEY,
    creative_catalog_tree,
    creative_document_scope_key,
    creative_session_history,
    recorded_agent_session,
    remember_creative_session,
    remove_creative_catalog_sessions,
    resumable_creative_session,
    start_creative_session_tracking,
    upgrade_agent_history,
)


def _resolve_project_path(path: str) -> Path:
    return Path(path).expanduser().resolve()


class CreativeWritingWorkflowController(BoundWorkflowController):
    """Own creative project, binder, corkboard, and agent behavior."""

    workflow_id = "creative-writing"

    def upgrade_agent_history(self, project_root: Path) -> None:
        upgrade_agent_history(self.services.files.state_root, project_root)

    def __init__(self, services: ServiceServices) -> None:
        super().__init__(services)
        self.corkboard_provider = CreativeWritingCorkboardProvider(self.services)

    def get_corkboard_provider(self) -> CreativeWritingCorkboardProvider:
        return self.corkboard_provider

    def _reserve_project_workspace(
        self,
        context_id: str,
        project_root: Path,
    ) -> tuple[str, bool]:
        with self.services.contexts.lock:
            current = self.services.contexts.require(context_id)
            self.services.contexts.require_no_active_agent(current)
        workspace, resumed = self.services.workspaces.reserve_project(
            context_id,
            workflow_id=self.workflow_id,
            project_kind="creative-writing",
            project_identity=str(project_root),
            name=project_root.name,
        )
        return workspace.context_id, resumed

    def open_creative_project(self, context_id: str, path: str) -> dict[str, object]:
        project_root = _existing_creative_project_root(path)
        context_id, resumed = self._reserve_project_workspace(
            context_id,
            project_root,
        )
        if resumed:
            return {
                **self.services.contexts.project_payload(context_id),
                "status": "resumed",
            }
        _ensure_creative_workspace(project_root)
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            context.reset_project(
                workflow_id=self.workflow_id,
                project_mode="creative",
                activation_root=project_root,
                active_project_root=project_root,
                workflow_stage="project",
            )
            self.services.workspaces.persist(context_id)
        _remember_recent_project(
            self.services.files.state_root,
            project_root,
            "creative",
        )
        return {
            **self.services.contexts.project_payload(context_id),
            "status": "opened",
        }

    def create_creative_project(self, context_id: str, path: str) -> dict[str, object]:
        project_root = _resolve_project_path(path)
        context_id, resumed = self._reserve_project_workspace(
            context_id,
            project_root,
        )
        if resumed:
            return {
                **self.services.contexts.project_payload(context_id),
                "status": "resumed",
            }
        project_root.mkdir(parents=True, exist_ok=True)
        _ensure_creative_workspace(project_root)
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            context.reset_project(
                workflow_id=self.workflow_id,
                project_mode="creative",
                activation_root=project_root,
                active_project_root=project_root,
                workflow_stage="project",
            )
            self.services.workspaces.persist(context_id)
        _remember_recent_project(
            self.services.files.state_root,
            project_root,
            "creative",
        )
        return {
            **self.services.contexts.project_payload(context_id),
            "status": "created",
        }

    def initialize_creative_workspace(self, context_id: str) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        _ensure_creative_workspace(project_root)
        return self.creative_tree(context_id)

    def creative_tree(self, context_id: str) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        return _creative_tree_payload(project_root)

    def create_creative_folder(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        path = _create_creative_folder(project_root, relative_path)
        return {
            "status": "created",
            "path": path,
        }

    def create_creative_document(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        path = _create_creative_document(project_root, relative_path)
        return {
            "status": "created",
            "path": path,
        }

    def create_creative_corkboard(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        return self.corkboard_provider.create_board(context_id, relative_path)

    def rename_creative_entry(
        self,
        context_id: str,
        relative_path: str,
        new_name: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        old_path, new_path = _rename_creative_entry(
            project_root,
            relative_path,
            new_name,
        )
        return {
            "status": "renamed",
            "old_path": old_path,
            "path": new_path,
        }

    def delete_creative_entry(
        self,
        context_id: str,
        relative_path: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        return _trash_creative_entry(project_root, relative_path)

    def move_creative_entry(
        self,
        context_id: str,
        relative_path: str,
        destination_folder: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        old_path, new_path = _move_creative_entry(
            project_root,
            relative_path,
            destination_folder,
        )
        return {"status": "moved", "old_path": old_path, "path": new_path}

    def restore_creative_trash_entry(
        self,
        context_id: str,
        trash_id: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        return _restore_creative_trash_entry(project_root, trash_id)

    def permanently_delete_creative_trash_entry(
        self,
        context_id: str,
        trash_id: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        return _permanently_delete_creative_trash_entry(project_root, trash_id)

    def empty_creative_trash(self, context_id: str) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        return _empty_creative_trash(project_root)

    def set_creative_folder_color(
        self,
        context_id: str,
        relative_path: str,
        color: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        path, color_id = _set_creative_folder_color(
            project_root,
            relative_path,
            color,
        )
        return {
            "status": "updated",
            "path": path,
            "color": color_id,
        }

    def creative_scratchpad(self, context_id: str) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        relative_path, path = _document_target_path(project_root, CREATIVE_SCRATCHPAD_PATH)
        return {
            "path": relative_path,
            "markdown": (
                strip_document_type_header(path.read_text(encoding="utf-8"))
                if path.exists() else ""
            ),
        }

    def save_creative_scratchpad(
        self,
        context_id: str,
        markdown: str,
    ) -> dict[str, object]:
        project_root = self.services.contexts.active_project_root(context_id)
        relative_path, path = _document_target_path(project_root, CREATIVE_SCRATCHPAD_PATH)
        content = strip_document_type_header(markdown)
        if path.exists() or content.strip():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{markdown_document_header()}{content}", encoding="utf-8")
        return {
            "status": "saved",
            "path": relative_path,
        }

    def save_creative_corkboard(
        self,
        context_id: str,
        payload: dict[str, object],
    ) -> dict[str, object]:
        return self.corkboard_provider.apply_operation(context_id, payload)

    def _creative_agent_scope(
        self,
        project_root: Path,
        *,
        scope: str = "",
        active_document: str | None = None,
        active_target: dict[str, object] | None = None,
    ) -> tuple[str, str, str, dict[str, str] | None]:
        requested_scope = scope.strip()
        target = _creative_agent_target(
            project_root,
            active_target=active_target,
            active_document=active_document,
        )
        document_path = ""
        if requested_scope == CREATIVE_DOCUMENT_SCOPE or (
            target is not None and target.get("type") == "document"
        ):
            if target is not None and target.get("type") == "document":
                document_path = target.get("path", "")
            elif active_document:
                document_path = _document_target_path(project_root, active_document)[0]
            if not document_path:
                raise AgentSessionError("select a document first")
            return (
                CREATIVE_DOCUMENT_SCOPE,
                creative_document_scope_key(document_path),
                document_path,
                {"type": "document", "path": document_path},
            )
        return CREATIVE_GENERAL_SCOPE, CREATIVE_GENERAL_SCOPE_KEY, "", target

    def _creative_session_matches_scope(
        self,
        session: AgentSession,
        *,
        scope_key: str,
    ) -> bool:
        metadata = session.metadata or {}
        session_scope_key = str(
            metadata.get("creative_scope_key") or CREATIVE_GENERAL_SCOPE_KEY
        )
        return session_scope_key == scope_key

    def _creative_session_from_request(
        self,
        context_id: str,
        session_id: str,
        *,
        scope_key: str,
        match_service_id: bool = True,
        match_provider_id: bool = True,
        require_active_provider: bool = False,
    ) -> AgentSession | None:
        requested_id = session_id.strip()
        if not requested_id:
            return None
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            for session in context.creative_sessions.values():
                provider_session_id = str(
                    session.metadata.get("provider_session_id") or ""
                )
                if (
                    (
                        match_service_id
                        and session.session_id == requested_id
                    )
                    or (
                        match_provider_id
                        and provider_session_id.lower() == requested_id.lower()
                        and (
                            not require_active_provider
                            or session.is_active()
                        )
                    )
                ) and self._creative_session_matches_scope(
                    session,
                    scope_key=scope_key,
                ):
                    context.selected_session_id = session.session_id
                    self.services.sessions.record(context, session)
                    return session
        return None

    def _creative_session_payload(
        self,
        session: AgentSession,
        *,
        selected_session_id: str | None,
    ) -> dict[str, object]:
        payload = session.payload(selected=session.session_id == selected_session_id)
        metadata = dict(payload.get("metadata") or {})
        payload["electroboy_session_id"] = session.session_id
        payload["provider_session_id"] = str(metadata.get("provider_session_id") or "")
        payload["provider_binary"] = metadata.get("provider_binary", "")
        payload["provider_executable"] = metadata.get("provider_executable", "")
        payload["scope"] = str(metadata.get("creative_scope") or CREATIVE_GENERAL_SCOPE)
        payload["scope_key"] = str(
            metadata.get("creative_scope_key") or CREATIVE_GENERAL_SCOPE_KEY
        )
        payload["document_path"] = str(metadata.get("document_path") or "")
        payload["target_type"] = str(metadata.get("target_type") or "")
        payload["target_path"] = str(metadata.get("target_path") or "")
        payload["title"] = str(session.name or metadata.get("title") or session.label)
        payload["resumable"] = bool(metadata.get("provider_session_id"))
        return payload

    def creative_agent_sessions(
        self,
        context_id: str,
        *,
        scope: str = "",
        active_document: str | None = None,
        active_target: dict[str, object] | None = None,
        agent_binary: str = "",
    ) -> dict[str, object]:
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            project_root = context.active_project_root
            if project_root is None:
                raise AgentSessionError("activate a project first")
        scope_name, scope_key, document_path, target = self._creative_agent_scope(
            project_root,
            scope=scope,
            active_document=active_document,
            active_target=active_target,
        )
        selection = self.services.sessions.resolve_workspace_selection(
            context_id, agent_binary,
        )
        history = (
            creative_session_history(
                self.services.files.state_root,
                project_root,
                scope=scope_name,
                scope_key=scope_key,
                executable=selection.executable,
                agent_binary=selection.binary,
            )
            if selection.provider == "codex"
            else self.services.sessions.provider_history(
                project_root, "creative-writing", scope_key, provider=selection.provider
            )
        )
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            selected_session_id = context.selected_session_id
            current = [
                self._creative_session_payload(
                    session,
                    selected_session_id=selected_session_id,
                )
                for session in context.creative_sessions.values()
                if session.metadata.get("provider", "codex")
                == selection.provider
                and str(session.metadata.get("provider_binary") or selection.binary)
                == selection.binary
                and self._creative_session_matches_scope(session, scope_key=scope_key)
            ]
        store = HiddenSessionHistory(
            self.services.files.state_root, kind="creative-writing", scope=scope_key,
        )
        running = [entry for entry in current if entry.get("status") == "running"]
        other = [
            entry for entry in current
            if entry.get("status") != "running" and not entry.get("provider_session_id")
        ]
        with self.services.contexts.lock:
            history = visible_session_history(
                [entry for entry in [*current, *history] if entry.get("provider_session_id")],
                selection,
                {str(entry["provider_session_id"]).lower() for entry in running},
                store.hidden(project_root, selection.provider, selection.binary),
                store.pending(project_root, selection.provider, selection.binary),
            )
        seen: set[tuple[str, str]] = set()
        sessions: list[dict[str, object]] = []
        for entry in [*running, *other, *history]:
            provider_id = str(entry.get("provider_session_id") or "")
            electroboy_id = str(entry.get("electroboy_session_id") or "")
            key = (provider_id, electroboy_id)
            if key in seen:
                continue
            seen.add(key)
            sessions.append(entry)
        return {
            "project_root": str(project_root),
            "scope": scope_name,
            "scope_key": scope_key,
            "document_path": document_path,
            "target": target or {},
            "sessions": sessions,
        }

    def clear_creative_agent_sessions(
        self, context_id: str, binary: str, session_ids: list[str], delete_history: bool,
        *, scope: str = "", active_document: str | None = None,
        active_target: dict[str, object] | None = None,
    ) -> dict[str, object]:
        with self.services.contexts.lock:
            selection = self.services.sessions.resolve_workspace_selection(context_id, binary)
            history = self.creative_agent_sessions(
                context_id, scope=scope, active_document=active_document,
                active_target=active_target, agent_binary=selection.binary,
            )
            root = Path(history["project_root"])
            scope_key = str(history["scope_key"])
            state_root = self.services.files.state_root
            return clear_session_history(
                self.services.sessions, root, selection,
                HiddenSessionHistory(state_root, kind="creative-writing", scope=scope_key),
                [entry for entry in history["sessions"] if entry.get("status") != "running"],
                session_ids, delete_history,
                in_scope=lambda item: item.get("kind") == "creative-writing" and (
                    (item["metadata"].get("creative_scope_key") or CREATIVE_GENERAL_SCOPE_KEY)
                    == scope_key
                ),
                catalog_tree=lambda tree: creative_catalog_tree(state_root, root, scope_key, tree),
                remove_catalog_sessions=lambda tree: remove_creative_catalog_sessions(
                    state_root, root, scope_key, tree, selection.binary,
                ),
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
        requested_session_id = str(session_id or "").strip()
        requested_provider_session_id = str(provider_session_id or "").strip()
        requested_name = normalize_session_name(name)
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            project_root = context.active_project_root
            if project_root is None:
                raise AgentSessionError("activate a project first")
        scope_name, scope_key, document_path, target = self._creative_agent_scope(
            project_root,
            scope=scope,
            active_document=active_document,
            active_target=active_target,
        )
        resume_id = requested_provider_session_id or requested_session_id
        if resume_id:
            with self.services.contexts.lock:
                context = self.services.contexts.require(context_id)
                for active in context.creative_sessions.values():
                    metadata = active.metadata or {}
                    matches = resume_id.lower() in {
                        active.session_id.lower(),
                        str(metadata.get("provider_session_id") or "").lower(),
                    }
                    if not matches or not active.is_active() or not self._creative_session_matches_scope(
                        active, scope_key=scope_key,
                    ):
                        continue
                    existing_binary = str(metadata.get("provider_binary") or "")
                    if agent_binary and existing_binary and agent_binary != existing_binary:
                        raise AgentSessionError("Agent session uses a different executable.")
                    if agent_binary and not existing_binary:
                        resume_agent_binary([metadata], agent_binary)
                    if requested_name:
                        active.name = requested_name
                    context.selected_session_id = active.session_id
                    self.services.sessions.record(context, active)
                    return active, False
            service_record = self.services.sessions.resume_record(
                project_root, "creative-writing", resume_id, scope_key,
            )
            catalog_record = recorded_agent_session(
                self.services.files.state_root, project_root, scope_key, resume_id,
            )
            agent_binary = resume_agent_binary([service_record, catalog_record], agent_binary)
        selection = self.services.sessions.resolve_workspace_selection(
            context_id, agent_binary, [service_record, catalog_record] if resume_id else (),
        )
        if requested_session_id:
            existing = self._creative_session_from_request(
                context_id,
                requested_session_id,
                scope_key=scope_key,
                require_active_provider=True,
            )
            if existing is not None:
                existing_binary = str(existing.metadata.get("provider_binary") or "")
                if existing_binary and existing_binary != selection.binary:
                    raise AgentSessionError("Agent session uses a different executable.")
                existing_provider_id = str(
                    existing.metadata.get("provider_session_id") or ""
                )
                if (
                    existing.session_id == requested_session_id
                    and existing_provider_id
                    and not existing.is_active()
                ):
                    requested_provider_session_id = existing_provider_id
                else:
                    if requested_name:
                        with self.services.contexts.lock:
                            context = self.services.contexts.require(context_id)
                            existing.name = requested_name
                            self.services.sessions.record(context, existing)
                    return existing, False
            requested_provider_session_id = (
                requested_provider_session_id or requested_session_id
            )
        elif requested_provider_session_id:
            existing = self._creative_session_from_request(
                context_id,
                requested_provider_session_id,
                scope_key=scope_key,
                match_service_id=False,
                require_active_provider=True,
            )
            if existing is not None:
                existing_binary = str(existing.metadata.get("provider_binary") or "")
                if existing_binary and existing_binary != selection.binary:
                    raise AgentSessionError("Agent session uses a different executable.")
                if requested_name:
                    with self.services.contexts.lock:
                        context = self.services.contexts.require(context_id)
                        existing.name = requested_name
                        self.services.sessions.record(context, existing)
                return existing, False
        elif not start_new:
            with self.services.contexts.lock:
                context = self.services.contexts.require(context_id)
                for session in reversed(list(context.creative_sessions.values())):
                    if (
                        session.is_active()
                        and session.metadata.get("provider_binary") == selection.binary
                        and session.metadata.get("provider") == selection.provider
                        and self._creative_session_matches_scope(
                            session,
                            scope_key=scope_key,
                        )
                    ):
                        if requested_name:
                            session.name = requested_name
                        context.selected_session_id = session.session_id
                        self.services.sessions.record(context, session)
                        return session, False

        history_store = HiddenSessionHistory(
            self.services.files.state_root, kind="creative-writing", scope=scope_key,
        )
        backend = selection.provider
        if backend == "opencode":
            with self.services.contexts.lock:
                history_store.require_resumable(
                    project_root, selection, requested_provider_session_id,
                )
                history = self.services.sessions.provider_history(
                    project_root, "creative-writing", scope_key, provider=backend
                )
                if requested_provider_session_id and not any(
                    entry["provider_session_id"] == requested_provider_session_id
                    for entry in history
                ):
                    raise AgentSessionError(
                        "OpenCode session was not found for this project and scope."
                    )
                provider_id = requested_provider_session_id or "ses_" + uuid4().hex
                context = self.services.contexts.require(context_id)
                if context.active_project_root != project_root:
                    raise AgentSessionError(
                        "Active project changed while starting agent."
                    )
                session = AgentSession(
                    command=_creative_writing_command(
                        project_root, target, provider_id, backend=backend
                    ),
                    cwd=project_root,
                    label="creative writing agent",
                    name=requested_name,
                    kind="creative-writing",
                    metadata={
                        "provider": backend,
                        "provider_session_id": provider_id,
                        "resumed_session": bool(requested_provider_session_id),
                        "creative_scope": scope_name,
                        "creative_scope_key": scope_key,
                        "document_path": document_path,
                        "target_type": str((target or {}).get("type") or ""),
                        "target_path": str((target or {}).get("path") or ""),
                    },
                )
                session = self.services.sessions.prepare(context, session, selection)
                context.creative_sessions[session.session_id] = session
                context.selected_session_id = session.session_id
                self.services.sessions.record(context, session)
                session.start()
                if requested_provider_session_id:
                    history_store.unhide(project_root, backend, selection.binary, provider_id)
                return session, True

        provider_session = None
        provider_catalog_entry: dict[str, object] | None = None
        known_provider_paths: frozenset[Path] = frozenset()
        executable = selection.executable
        if requested_provider_session_id:
            provider_session = resumable_creative_session(
                self.services.files.state_root,
                requested_provider_session_id,
                project_root,
                scope_key=scope_key,
                allow_unscoped_codex=True,
                executable=executable,
            )
            if provider_session is None:
                raise AgentSessionError(
                    "Codex session was not found in ElectroBoy history or "
                    f"local Codex sessions: {requested_provider_session_id}"
                )
            provider_catalog_entry = remember_creative_session(
                self.services.files.state_root,
                provider_session,
                project_root=project_root,
                scope=scope_name,
                scope_key=scope_key,
                document_path=document_path,
                target_type=str((target or {}).get("type") or ""),
                target_path=str((target or {}).get("path") or ""),
                title=requested_name or None,
            )
        else:
            known_provider_paths = codex_session_paths(
                executable=executable, root=project_root
            )

        metadata: dict[str, object] = {
            "provider": "codex",
            "creative_scope": scope_name,
            "creative_scope_key": scope_key,
            "document_path": document_path,
            "target_type": str((target or {}).get("type") or ""),
            "target_path": str((target or {}).get("path") or ""),
        }
        if provider_session is not None:
            metadata.update(
                {
                    "provider_session_id": provider_session.session_id,
                    "resumed_session": True,
                }
            )
            if provider_catalog_entry:
                metadata["title"] = str(
                    requested_name
                    or provider_catalog_entry.get("title")
                    or "Creative session"
                )
        with self.services.contexts.lock:
            context = self.services.contexts.require(context_id)
            if context.active_project_root != project_root:
                raise AgentSessionError("active project changed while starting agent")
            history_store.require_resumable(
                project_root, selection, requested_provider_session_id,
            )
            session = AgentSession(
                command=_creative_writing_command(
                    project_root,
                    target,
                    provider_session.session_id if provider_session else None,
                ),
                cwd=project_root,
                label="creative writing agent",
                name=requested_name,
                kind="creative-writing",
                interactive=True,
                metadata=metadata,
            )
            session = self.services.sessions.prepare(context, session, selection)
            context.creative_sessions[session.session_id] = session
            context.selected_session_id = session.session_id
            self.services.sessions.record(context, session)
        try:
            session.start()
        except Exception:
            with self.services.contexts.lock:
                context = self.services.contexts.require(context_id)
                context.creative_sessions.pop(session.session_id, None)
                if context.selected_session_id == session.session_id:
                    context.selected_session_id = None
            raise
        if provider_session is not None:
            with self.services.contexts.lock:
                history_store.unhide(
                    project_root, backend, selection.binary, provider_session.session_id,
                )
            remember_creative_session(
                self.services.files.state_root,
                provider_session,
                project_root=project_root,
                scope=scope_name,
                scope_key=scope_key,
                document_path=document_path,
                target_type=str((target or {}).get("type") or ""),
                target_path=str((target or {}).get("path") or ""),
                electroboy_session_id=session.session_id,
                title=requested_name or None,
            )
        else:

            def registered(provider: CodexSessionSummary) -> None:
                provider_id = provider.session_id
                if provider_id:
                    with self.services.contexts.lock:
                        session.metadata["provider_session_id"] = provider_id
                        session.metadata["resumed_session"] = False
                        self.services.sessions.record(context, session)

            start_creative_session_tracking(
                self.services.files.state_root,
                project_root,
                session.session_id,
                known_provider_paths,
                session.is_active,
                scope=scope_name,
                scope_key=scope_key,
                document_path=document_path,
                target_type=str((target or {}).get("type") or ""),
                target_path=str((target or {}).get("path") or ""),
                title=requested_name or None,
                on_registered=registered,
                executable=str(
                    session.metadata.get("provider_executable") or executable
                ),
            )
        return session, True
