"""File browser capability module declaration."""

from __future__ import annotations

from http import HTTPStatus

from electroboy.service.file_browser import (
    browse_directories,
    browse_files,
    browse_markdown_files,
    create_directory,
)
from electroboy.service.http import HtmlResponse, JsonResponse
from electroboy.service.registry import ServiceModule
from electroboy.service.routes import RouteRequest

from .common import route
from .file_viewer import media


def _window(request: RouteRequest) -> HtmlResponse:
    initial_path = (
        request.params.get("path")
        or [str(request.services.files.service_root)]
    )[0]
    mode = (request.params.get("mode") or ["project"])[0]
    new_extension = (request.params.get("new_extension") or [""])[0]
    return HtmlResponse(
        request.operations.file_browser_window_html(
            initial_path,
            mode,
            new_extension,
        )
    )


def _browse(request: RouteRequest) -> JsonResponse:
    path = (
        request.params.get("path")
        or [str(request.services.files.service_root)]
    )[0]
    mode = (request.params.get("mode") or ["directory"])[0]
    show_hidden = (request.params.get("hidden") or ["0"])[0] == "1"
    try:
        if mode in {"file", "markdown"}:
            browse = browse_files if mode == "file" else browse_markdown_files
            payload = browse(
                path,
                show_hidden=show_hidden,
                offset=int((request.params.get("offset") or ["0"])[0]),
            )
        else:
            payload = browse_directories(path, show_hidden=show_hidden)
    except Exception as error:
        return JsonResponse({"error": str(error)}, status=HTTPStatus.BAD_REQUEST)
    return JsonResponse(payload)


def _create_directory(request: RouteRequest) -> JsonResponse:
    try:
        payload = request.body()
        result = create_directory(
            str(payload.get("parent") or ""),
            str(payload.get("name") or ""),
        )
    except Exception as error:
        return JsonResponse({"error": str(error)}, status=HTTPStatus.CONFLICT)
    return JsonResponse(result, status=HTTPStatus.CREATED)


_HANDLERS = {
    "media": media,
    "window": _window,
    "browse": _browse,
    "create_directory": _create_directory,
}


def module() -> ServiceModule:
    return ServiceModule(
        id="file_browser",
        label="File Browser",
        routes=(
            route("GET", "/api/files/media", "file_browser", "media"),
            route("GET", "/file-browser", "file_browser", "window"),
            route("GET", "/api/files/browse", "file_browser", "browse"),
            route(
                "POST",
                "/api/files/directories",
                "file_browser",
                "create_directory",
            ),
        ),
        handlers=_HANDLERS,
        assets=(
            "js/modules/file-picker.js",
            "js/modules/file-browser.js",
            "js/modules/media-pane.js",
        ),
        asset_package="electroboy.modules",
        capabilities=frozenset({"directory-picker", "file-picker"}),
        state_namespace="file_browser",
    )
