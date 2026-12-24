"""Create independent interactive terminals owned by an existing agent."""

from pathlib import Path
from uuid import uuid4

from electroboy.adapters.codex_sidebar import create_thread, resume_command
from electroboy.models import utc_now
from electroboy.service.http import JsonResponse, ServiceResponse
from electroboy.service.routes import RouteRequest
from electroboy.service.sessions import AgentSession, AgentSessionError

from .common import conflict


def _validate(request: RouteRequest, parent_id: str):
    if not request.params.get("workspace_id"):
        raise ValueError("A workspace lease is required.")
    request.services.workspaces.validate(
        request.workspace_id,
        request.connection_id,
        request.lease_token,
    )
    parent = request.services.sessions.by_id(request.context_id, parent_id)
    if not parent.interactive or parent.stopping or not parent.is_active():
        raise AgentSessionError("The parent terminal is no longer running.")
    return parent


def open_sidebar(request: RouteRequest) -> ServiceResponse:
    try:
        return JsonResponse(_launch(request))
    except Exception as error:
        return conflict(error)


def _launch(request: RouteRequest) -> dict:
    body = request.body()
    mode = body.get("mode")
    focus = body.get("focus", "")
    request_id = body.get("request_id")
    parent_id = str(body.get("parent_session_id") or "")
    if mode not in ("inherit", "summary"):
        raise ValueError("Choose Inherit entire context or Summary.")
    if not isinstance(focus, str) or len(focus.encode()) > 32768:
        raise ValueError("Shorten the terminal selection to 32 KiB or less.")
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 100:
        raise ValueError("Missing or invalid sidebar request ID.")

    services = request.services
    with services.contexts.lock:
        parent = _validate(request, parent_id)
        context = services.contexts.require(request.context_id)
        for previous in context.child_sessions.values():
            if previous.metadata.get("request_id") == request_id:
                if (
                    previous.metadata["parent_session_id"] != parent_id
                    or previous.stopping
                ):
                    raise ValueError("This sidebar request is no longer valid.")
                return {"session_id": previous.session_id}
        meta = parent.metadata
        binary = str(meta.get("provider_binary") or "")
        provider_id = str(meta.get("provider_session_id") or "")
        if not binary or not provider_id or meta.get("provider") != "codex":
            raise ValueError("Sidebar launch requires a saved Codex conversation.")
        selection = services.sessions.resolve_workspace_selection(
            request.context_id,
            binary,
            [meta],
        )
        if (
            Path(selection.executable).resolve()
            != Path(str(meta.get("provider_executable"))).resolve()
        ):
            raise ValueError("The recorded agent executable has changed.")
        pending = context.module("agent_sessions").setdefault("pending_forks", {})
        if request_id in pending:
            raise ValueError("This sidebar is already opening.")
        child_id = uuid4().hex
        pending[request_id] = child_id

    try:
        snapshot = utc_now()
        thread_id = create_thread(
            selection.executable, parent.cwd, provider_id, mode, focus
        )
        child = AgentSession(
            resume_command(selection.executable, parent.cwd, parent.command, thread_id),
            parent.cwd,
            kind="sidebar",
            label="Sidebar",
            name=f"Sidebar {child_id[:6]}",
            session_id=child_id,
            metadata={
                "parent_session_id": parent_id,
                "context_mode": mode,
                "snapshot_at": snapshot,
                "provider_session_id": thread_id,
                "request_id": request_id,
            },
        )
        with services.contexts.lock:
            if _validate(request, parent_id) is not parent:
                raise AgentSessionError("The parent session changed.")
            child = services.sessions.prepare(context, child, selection)
            context.child_sessions[child_id] = child
            try:
                child.start()
            except Exception:
                context.child_sessions.pop(child_id, None)
                child.terminate()
                child.status = "terminated"
                services.sessions.record(context, child)
                raise
        return {"session_id": child_id, "snapshot_at": snapshot}
    finally:
        with services.contexts.lock:
            pending.pop(request_id, None)
