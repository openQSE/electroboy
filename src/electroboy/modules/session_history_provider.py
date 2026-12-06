"""Provider-owned session history inspection and deletion."""

from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from pathlib import Path
from collections.abc import Callable

from electroboy.service.sessions import AgentSessionError


class ProviderSessionMissing(AgentSessionError):
    """The provider explicitly reports that a session no longer exists."""


def _command(executable: str, root: Path, *args: str) -> object:
    try:
        result = subprocess.run(
            [executable, *args],
            cwd=root,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AgentSessionError(
            f"Provider command failed: {type(error).__name__}"
        ) from error
    if result.returncode:
        try:
            failure = json.loads(result.stdout)
        except json.JSONDecodeError:
            failure = None
        if isinstance(failure, dict) and failure.get("_tag") == "SessionNotFoundError":
            raise ProviderSessionMissing("OpenCode session no longer exists.")
        raise AgentSessionError(f"Provider command failed (exit {result.returncode}).")
    try:
        return json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError as error:
        raise AgentSessionError("Provider returned invalid JSON.") from error


def opencode_tree(executable: str, root: Path, session_id: str) -> set[str]:
    """Read the full child tree and refuse to delete a running session."""
    active_reply = _command(executable, root, "api", "session.active")
    active = active_reply.get("data") if isinstance(active_reply, dict) else None
    if not isinstance(active, dict):
        raise AgentSessionError("Could not verify OpenCode's active sessions.")
    selected = _command(
        executable, root, "api", "session.get", "--param", f"sessionID={session_id}"
    )
    details = selected.get("data") if isinstance(selected, dict) else None
    if not isinstance(details, dict) or details.get("id") != session_id:
        raise AgentSessionError("OpenCode could not verify the selected session.")
    location = details.get("location")
    if (
        not isinstance(location, dict)
        or Path(str(location.get("directory") or ".")).resolve() != root.resolve()
    ):
        raise AgentSessionError("OpenCode session belongs to a different project.")
    tree = {session_id}
    pending = [session_id]
    while pending:
        parent = pending.pop()
        if parent in active:
            raise AgentSessionError("An OpenCode session in this history is running.")
        cursor = ""
        seen_cursors: set[str] = set()
        while True:
            args = [
                "api",
                "session.list",
                "--param",
                f"parentID={parent}",
                "--param",
                "limit=100",
            ]
            if cursor:
                args.extend(["--param", f"cursor={cursor}"])
            reply = _command(executable, root, *args)
            if not isinstance(reply, dict) or not isinstance(reply.get("data"), list):
                raise AgentSessionError("Could not verify OpenCode child sessions.")
            for child in reply["data"]:
                if not isinstance(child, dict) or not isinstance(child.get("id"), str):
                    raise AgentSessionError(
                        "OpenCode returned an invalid child session."
                    )
                child_id = child["id"]
                if child_id not in tree:
                    tree.add(child_id)
                    pending.append(child_id)
            pagination = reply.get("cursor") or {}
            cursor = pagination.get("next") if isinstance(pagination, dict) else ""
            if not cursor:
                break
            if cursor in seen_cursors:
                raise AgentSessionError("OpenCode returned a repeated history cursor.")
            seen_cursors.add(cursor)
    return tree


def delete_opencode(executable: str, root: Path, session_id: str) -> None:
    try:
        result = subprocess.run(
            [executable, "session", "delete", session_id],
            cwd=root,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AgentSessionError(
            f"OpenCode deletion failed: {type(error).__name__}"
        ) from error
    if result.returncode:
        raise AgentSessionError(f"OpenCode deletion failed (exit {result.returncode}).")


def codex_tree_and_delete(
    executable: str,
    root: Path,
    session_id: str,
    protected: set[str],
    before_delete: Callable[[set[str]], None],
) -> set[str]:
    """Inspect a Codex thread tree and delete it through the same account."""
    messages: queue.Queue[dict[str, object]] = queue.Queue()
    try:
        process = subprocess.Popen(
            [executable, "app-server"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
    except OSError as error:
        raise AgentSessionError(f"Cannot start Codex app server: {error}") from error

    def read() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                messages.put(value)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    sequence = 0

    def request(method: str, params: dict[str, object]) -> dict:
        nonlocal sequence
        sequence += 1
        assert process.stdin is not None
        try:
            process.stdin.write(
                json.dumps({"id": sequence, "method": method, "params": params}) + "\n"
            )
            process.stdin.flush()
        except OSError as error:
            raise AgentSessionError("Codex app server closed unexpectedly.") from error
        end = time.monotonic() + 20
        while time.monotonic() < end:
            try:
                reply = messages.get(
                    timeout=max(0.001, min(0.25, end - time.monotonic()))
                )
            except queue.Empty:
                if process.poll() is not None:
                    raise AgentSessionError("Codex app server exited unexpectedly.")
                continue
            if reply.get("id") != sequence:
                continue
            if "error" in reply:
                error = reply.get("error")
                message = (
                    str(error.get("message") or "") if isinstance(error, dict) else ""
                )
                if method == "thread/read" and (
                    "no rollout found for thread id" in message.lower()
                    or "thread not found" in message.lower()
                ):
                    raise ProviderSessionMissing("Codex session no longer exists.")
                raise AgentSessionError(f"Codex could not complete {method}.")
            result = reply.get("result")
            if not isinstance(result, dict):
                raise AgentSessionError("Codex returned an invalid response.")
            return result
        raise AgentSessionError(f"Codex {method} timed out.")

    try:
        request(
            "initialize",
            {
                "clientInfo": {"name": "electroboy", "version": "0.1"},
                "capabilities": {"experimentalApi": True},
            },
        )
        assert process.stdin is not None
        process.stdin.write(json.dumps({"method": "initialized", "params": {}}) + "\n")
        process.stdin.flush()
        parent = request(
            "thread/read", {"threadId": session_id, "includeTurns": False}
        ).get("thread")
        if not isinstance(parent, dict) or parent.get("id") != session_id:
            raise AgentSessionError("Codex could not verify the selected session.")
        if Path(str(parent.get("cwd") or ".")).resolve() != root.resolve():
            raise AgentSessionError("Codex session belongs to a different project.")
        threads = [parent]
        for archived in (False, True):
            cursor = None
            seen_cursors = set()
            while True:
                params = {
                    "ancestorThreadId": session_id,
                    "archived": archived,
                    "sourceKinds": [
                        "cli",
                        "vscode",
                        "exec",
                        "appServer",
                        "subAgent",
                        "subAgentReview",
                        "subAgentCompact",
                        "subAgentThreadSpawn",
                        "subAgentOther",
                        "unknown",
                    ],
                    "limit": 100,
                    "cursor": cursor,
                }
                page = request("thread/list", params)
                if not isinstance(page.get("data"), list):
                    raise AgentSessionError("Could not verify Codex child sessions.")
                threads.extend(page["data"])
                cursor = page.get("nextCursor")
                if not cursor:
                    break
                if cursor in seen_cursors:
                    raise AgentSessionError("Codex returned a repeated history cursor.")
                seen_cursors.add(cursor)
        ids = set()
        for thread in threads:
            if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
                raise AgentSessionError("Codex returned an invalid thread.")
            ident = thread["id"]
            status = thread.get("status")
            if not isinstance(status, dict) or status.get("type") not in {
                "idle",
                "notLoaded",
            }:
                raise AgentSessionError(
                    "A Codex session in this history is running or unknown."
                )
            if ident in protected:
                raise AgentSessionError(
                    "A session in this history is active or used elsewhere."
                )
            ids.add(ident)
        before_delete(ids)
        request("thread/delete", {"threadId": session_id})
        return ids
    finally:
        if process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        reader.join(timeout=3)
        if process.stdout:
            process.stdout.close()
