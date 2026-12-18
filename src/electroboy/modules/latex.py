"""Service routes for LaTeX project workspaces."""

from __future__ import annotations

import base64
import codecs
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from electroboy.service.http import BinaryResponse, JsonResponse, ServiceResponse
from electroboy.service.registry import ServiceModule
from electroboy.service.routes import RouteRequest

from .common import conflict, route
from .latex_build import (check_tools, compile_project, current_pdf, forward_search,
                          inverse_search, project_signature)
from .latex_project import LatexProject
from .latex_runtime import install_package, install_runtime, managed_bin
from .latex_spellcheck import check_prose


def _action(request: RouteRequest) -> ServiceResponse:
    try:
        body = request.body()
        action = str(body.get("action") or "")
        tool_dir = managed_bin(request.config.state_root)
        if action == "check":
            return JsonResponse({"tools": check_tools(tool_dir),
                                 "managed": (tool_dir / "tlmgr").is_file()})
        if action == "install":
            available = check_tools(tool_dir)
            if all(available.values()) and not body.get("managed"):
                return JsonResponse({"status": "installed", "tools": available})
            result = install_runtime(request.config.state_root)
            result["tools"] = check_tools(tool_dir)
            return JsonResponse(result)
        if action == "install-package":
            return JsonResponse(install_package(request.config.state_root, str(body.get("package") or "")))
        if action == "spellcheck":
            return JsonResponse({"misspellings": check_prose(str(body.get("text") or ""))})
        project = LatexProject(str(body.get("root") or ""))
        path = str(body.get("path") or "")
        if action == "open":
            result = {"root": str(project.root), "candidates": project.main_candidates()}
            try:
                build_id, pdf = current_pdf(project.root)
            except FileNotFoundError:
                pass
            else:
                signature = pdf.parent / "source-signature"
                result["build_id"] = build_id
                result["stale"] = (not signature.is_file() or
                                   signature.read_text(encoding="ascii") != project_signature(project))
        elif action == "list":
            result = {"entries": project.list_entries(path)}
        elif action == "create":
            project.create(path, directory=bool(body.get("directory")))
            result = {"ok": True}
        elif action == "rename":
            project.rename(path, str(body.get("destination") or ""))
            result = {"ok": True}
        elif action == "delete":
            project.delete(path)
            result = {"ok": True}
        elif action == "read":
            data = project.path(path).read_bytes()
            if data.startswith(codecs.BOM_UTF8):
                encoding = "utf-8-sig"
            elif data.startswith(codecs.BOM_UTF16_LE):
                encoding = "utf-16-le-bom"
            elif data.startswith(codecs.BOM_UTF16_BE):
                encoding = "utf-16-be-bom"
            else:
                try:
                    data.decode("utf-8")
                    encoding = "utf-8"
                except UnicodeDecodeError:
                    encoding = "latin-1"
            text = (data[2:].decode(encoding.removesuffix("-bom"))
                    if encoding.endswith("-bom") else data.decode(encoding))
            if "\x00" in text:
                raise ValueError("binary files cannot be opened in the text editor")
            line_ending = "\r\n" if "\r\n" in text else "\n"
            result = {"text": text.replace("\r\n", "\n"), "encoding": encoding,
                      "line_ending": line_ending, "revision": hashlib.sha256(data).hexdigest()}
        elif action == "save":
            target = project.path(path)
            current = target.read_bytes()
            if hashlib.sha256(current).hexdigest() != body.get("revision"):
                raise ValueError("file changed on disk; reload or resolve the conflict")
            encoding = str(body.get("encoding") or "utf-8")
            if encoding not in {"utf-8", "utf-8-sig", "utf-16-le-bom", "utf-16-be-bom", "latin-1"}:
                raise ValueError("unsupported text encoding")
            line_ending = str(body.get("line_ending") or "\n")
            if line_ending not in {"\n", "\r\n"}:
                raise ValueError("unsupported line ending")
            text = str(body.get("text") or "").replace("\n", line_ending)
            if encoding.endswith("-bom"):
                bom = codecs.BOM_UTF16_LE if encoding == "utf-16-le-bom" else codecs.BOM_UTF16_BE
                data = bom + text.encode(encoding.removesuffix("-bom"))
            else:
                data = text.encode(encoding)
            mode = target.stat().st_mode
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".latex-save-", delete=False) as output:
                    temporary = Path(output.name)
                    output.write(data)
                os.chmod(temporary, mode)
                os.replace(temporary, target)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            result = {"revision": hashlib.sha256(data).hexdigest()}
        elif action == "import":
            data = base64.b64decode(str(body.get("data") or ""), validate=True)
            with project.path(path).open("xb") as output:
                output.write(data)
            result = {"ok": True}
        elif action == "view-image":
            target = project.path(path)
            if target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff"}:
                raise ValueError("unsupported image type")
            command = ["open" if sys.platform == "darwin" else "xdg-open", str(target)]
            if os.name == "nt":
                os.startfile(str(target))  # type: ignore[attr-defined]
            else:
                process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                try:
                    _, error = process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    pass  # The viewer is still running.
                else:
                    if process.returncode:
                        raise RuntimeError(error.decode(errors="replace").strip() or "image viewer failed")
            result = {"ok": True}
        elif action == "compile":
            result = compile_project(project.root, str(body.get("main") or ""), tool_dir=tool_dir)
        elif action == "inverse-search":
            result = inverse_search(project.root, str(body.get("build_id") or ""),
                                    int(body.get("page") or 0), float(body.get("x") or 0),
                                    float(body.get("y") or 0), tool_dir=tool_dir)
        elif action == "forward-search":
            result = forward_search(project.root, str(body.get("build_id") or ""), path,
                                    int(body.get("line") or 0), tool_dir=tool_dir)
        else:
            raise ValueError("unknown LaTeX operation")
        return JsonResponse(result)
    except Exception as error:
        return conflict(error)


def _pdf(request: RouteRequest) -> ServiceResponse:
    try:
        root = (request.params.get("root") or [""])[0]
        build_id = (request.params.get("build_id") or [""])[0]
        current, pdf = current_pdf(root)
        if current != build_id:
            raise ValueError("preview has changed")
        return BinaryResponse(pdf.read_bytes(), "application/pdf")
    except Exception as error:
        return conflict(error)


def module() -> ServiceModule:
    return ServiceModule(
        id="latex", label="LaTeX",
        routes=(route("POST", "/api/latex", "latex", "action"),
                route("GET", "/api/latex/pdf", "latex", "pdf")),
        handlers={"action": _action, "pdf": _pdf},
        assets=("js/modules/latex-spellcheck.js", "js/modules/latex.js", "js/modules/latex-pdf.mjs", "css/latex.css",
                "js/modules/pdf.min.mjs", "js/modules/pdf.worker.min.mjs"),
        asset_package="electroboy.modules",
        capabilities=frozenset({"latex"}), state_namespace="latex",
    )
