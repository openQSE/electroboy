"""HTTP endpoints owned by the creative-writing workflow."""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus

from electroboy.modules.agent_sessions import session_history_request
from electroboy.service.http import JsonResponse, ServiceResponse
from electroboy.service.registry import RouteDefinition, RouteHandler
from electroboy.service.routes import RouteRequest

from .controller import CreativeWritingWorkflowController


def _route(method: str, path: str, name: str) -> RouteDefinition:
    return RouteDefinition(method, path, "creative-writing", name)


def _error(error: Exception) -> JsonResponse:
    return JsonResponse({"error": str(error)}, status=HTTPStatus.CONFLICT)


def _controller(request: RouteRequest) -> CreativeWritingWorkflowController:
    return request.services.workflows.controller(
        "creative-writing",
        CreativeWritingWorkflowController,
    )


def _project_action(
    request: RouteRequest,
    action: Callable[[str, str], dict[str, object]],
) -> ServiceResponse:
    try:
        payload = request.body()
        result = action(
            request.context_id,
            str(payload.get("path") or ""),
        )
    except Exception as error:
        return _error(error)
    return JsonResponse(result)


def _open_project(request: RouteRequest) -> ServiceResponse:
    return _project_action(request, _controller(request).open_creative_project)


def _create_project(request: RouteRequest) -> ServiceResponse:
    return _project_action(request, _controller(request).create_creative_project)


def _initialize(request: RouteRequest) -> ServiceResponse:
    try:
        payload = _controller(request).initialize_creative_workspace(
            request.context_id
        )
    except Exception as error:
        return _error(error)
    return JsonResponse(payload)


def _scratch(request: RouteRequest) -> ServiceResponse:
    try:
        payload = _controller(request).creative_scratchpad(request.context_id)
    except Exception as error:
        return _error(error)
    return JsonResponse(payload)


def _save_scratch(request: RouteRequest) -> ServiceResponse:
    try:
        body = request.body()
        payload = _controller(request).save_creative_scratchpad(
            request.context_id,
            str(body.get("markdown") or ""),
        )
    except Exception as error:
        return _error(error)
    return JsonResponse(payload)


def _start_agent(request: RouteRequest) -> ServiceResponse:
    try:
        payload = request.body()
        active_target = payload.get("active_target")
        session, started = _controller(request).start_creative_writing_agent(
            request.context_id,
            active_document=str(payload.get("active_document") or ""),
            active_target=(
                active_target if isinstance(active_target, dict) else None
            ),
            scope=str(payload.get("scope") or ""),
            session_id=str(payload.get("session_id") or ""),
            provider_session_id=str(payload.get("provider_session_id") or ""),
            start_new=bool(payload.get("start_new", True)),
            name=str(payload.get("name") or ""),
            agent_binary=str(payload.get("agent_binary") or ""),
        )
        result = {
            **request.services.contexts.project_payload(request.context_id),
            "status": "started" if started else session.status,
            "command": session.command,
            "session_id": session.session_id,
        }
    except OSError as error:
        return JsonResponse(
            {"error": f"could not start creative writing agent: {error}"},
            status=HTTPStatus.INTERNAL_SERVER_ERROR,
        )
    except Exception as error:
        return _error(error)
    return JsonResponse(result)


def _agent_sessions(request: RouteRequest) -> ServiceResponse:
    try:
        active_target = None
        target_type = str((request.params.get("target_type") or [""])[0])
        target_path = str((request.params.get("target_path") or [""])[0])
        if target_type or target_path:
            active_target = {
                "type": target_type,
                "path": target_path,
            }
        payload = _controller(request).creative_agent_sessions(
            request.context_id,
            scope=str((request.params.get("scope") or [""])[0]),
            active_document=str((request.params.get("active_document") or [""])[0]),
            active_target=active_target,
            agent_binary=str((request.params.get("agent_binary") or [""])[0]),
        )
    except Exception as error:
        return _error(error)
    return JsonResponse(payload)


def _clear_agent_sessions(request: RouteRequest) -> ServiceResponse:
    try:
        payload, binary = session_history_request(request)
        active_target = payload.get("active_target")
        return JsonResponse(_controller(request).clear_creative_agent_sessions(
            request.context_id, binary, payload.get("session_ids"), payload.get("delete_history"),
            scope=str(payload.get("scope") or ""),
            active_document=str(payload.get("active_document") or ""),
            active_target=active_target if isinstance(active_target, dict) else None,
        ))
    except Exception as error:
        return _error(error)


ROUTES = (
    _route("POST", "/api/creative/project/open", "open_project"),
    _route("POST", "/api/creative/project/new", "create_project"),
    _route("POST", "/api/creative/init", "initialize"),
    _route("GET", "/api/creative/scratch", "scratch"),
    _route("POST", "/api/creative/scratch", "save_scratch"),
    _route("GET", "/api/creative/agent/sessions", "agent_sessions"),
    _route("POST", "/api/creative/agent/sessions/clear", "clear_agent_sessions"),
    _route("POST", "/api/creative/agent/start", "start_agent"),
)

HANDLERS: dict[str, RouteHandler] = {
    "open_project": _open_project,
    "create_project": _create_project,
    "initialize": _initialize,
    "scratch": _scratch,
    "save_scratch": _save_scratch,
    "agent_sessions": _agent_sessions,
    "clear_agent_sessions": _clear_agent_sessions,
    "start_agent": _start_agent,
}
