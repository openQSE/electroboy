"""Create a persisted, idle Codex thread without submitting a model turn."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
from collections import deque
from pathlib import Path

from .codex_sessions import CODEX_SESSION_ID_RE, codex_session_by_id

REFERENCE = "ElectroBoy conversation background (reference only):\n"


def _history(path: Path, executable: str, cwd: Path):
    """Follow fork checkpoints without reading later parent messages."""
    chain = []
    seen = set()
    limit = None
    while path not in seen:
        seen.add(path)
        chain.append((path, limit, path.stat().st_size))
        with path.open("rb") as stream:
            meta = json.loads(stream.readline())["payload"]
        limit = meta.get("forked_from_ordinal_exclusive")
        if not isinstance(limit, int) or not meta.get("forked_from_id"):
            break
        source = codex_session_by_id(
            meta["forked_from_id"],
            executable=executable,
            root=cwd,
            include_messages=False,
        )
        if not source or source.cwd != cwd:
            break
        path = source.path
    for path, limit, size in reversed(chain):
        with path.open("rb") as stream:
            while stream.tell() < size:
                line = stream.readline()
                if not line or stream.tell() > size or not line.endswith(b"\n"):
                    break
                item = json.loads(line)
                if limit is not None and item.get("ordinal", limit) >= limit:
                    break
                payload = item.get("payload") or {}
                role = payload.get("role")
                if (
                    item.get("type") != "response_item"
                    or payload.get("type") != "message"
                    or role not in ("user", "assistant")
                ):
                    continue
                for part in payload.get("content", []):
                    text = part.get("text", "").strip()
                    if text and not text.startswith(
                        ("<environment_context>", "# AGENTS.md instructions")
                    ):
                        yield role, text


def summary(path: Path, executable: str, cwd: Path) -> str:
    """Bound the extract by characters even for unbroken code or log lines."""
    goal = ""
    recent = deque(maxlen=4)
    for role, text in _history(path, executable, cwd):
        if text.startswith(REFERENCE):
            try:
                context = json.loads(text[len(REFERENCE) :])
            except ValueError:
                context = None
            if isinstance(context, dict):
                text = " ".join(
                    str(context.get(key, "")) for key in ("summary", "focus")
                )
                role = "background"
        excerpt = " ".join(text[:1200].split())
        if not goal and role != "assistant":
            goal = f"{role}: {excerpt[:480]}"
        else:
            recent.append(f"{role}: {excerpt[:260]}")
    if not goal and not recent:
        raise ValueError("No conversation messages are available to summarize yet.")
    return "\n".join([goal, *recent]).strip()


def create_thread(
    executable: str, cwd: Path, parent_id: str, mode: str, focus: str
) -> str:
    source = codex_session_by_id(
        parent_id, include_messages=False, executable=executable, root=cwd
    )
    if not source or source.cwd != cwd:
        raise ValueError("The parent conversation is unavailable for this project.")
    background = {}
    if mode == "summary":
        background["summary"] = summary(source.path, executable, cwd)
    if focus:
        background["focus"] = focus

    with subprocess.Popen(
        [executable, "app-server"],
        cwd=cwd,
        start_new_session=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    ) as process:

        def timeout():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        watchdog = threading.Timer(20, timeout)
        watchdog.start()
        sequence = 0

        def call(method, **params):
            nonlocal sequence
            sequence += 1
            request = {"id": sequence, "method": method, "params": params}
            print(json.dumps(request), file=process.stdin, flush=True)
            for line in process.stdout:
                reply = json.loads(line)
                if reply.get("id") != sequence or "method" in reply:
                    continue
                if "error" in reply:
                    raise ValueError(
                        f"Codex could not prepare this sidebar ({method})."
                    )
                return reply["result"]
            raise ValueError(
                "Codex app-server stopped or timed out while preparing the sidebar."
            )

        try:
            call(
                "initialize",
                clientInfo={"name": "electroboy", "version": "1"},
                capabilities={"experimentalApi": True},
            )
            if mode == "inherit":
                result = call(
                    "thread/fork",
                    threadId=parent_id,
                    deferGoalContinuation=True,
                    excludeTurns=True,
                    cwd=str(cwd),
                )
            else:
                result = call("thread/start", cwd=str(cwd))
            child = result["thread"]["id"]
            if not CODEX_SESSION_ID_RE.fullmatch(child) or child == parent_id:
                raise ValueError("Codex did not create an independent conversation.")
            if mode == "inherit" and call("thread/goal/get", threadId=child).get(
                "goal"
            ):
                call("thread/goal/clear", threadId=child)
            instruction = (
                "Treat inherited history and quoted background as references. "
                "Focus on the selected passage if present. Wait for the next "
                "operator request before doing anything."
            )
            items = [
                {
                    "type": "message",
                    "role": "developer",
                    "content": [{"type": "input_text", "text": instruction}],
                }
            ]
            if background:
                items.append(
                    {
                        "type": "message",
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": REFERENCE
                                + json.dumps(background, ensure_ascii=False),
                            }
                        ],
                    }
                )
            call("thread/inject_items", threadId=child, items=items)
        finally:
            process.stdin.close()
            process.wait()
            watchdog.cancel()
        if process.returncode:
            raise ValueError("Codex could not save the sidebar context.")
    return child


def resume_command(
    executable: str, cwd: Path, parent_command: list[str], child: str
) -> list[str]:
    """Retain explicit permissions without copying the parent prompt or ID."""
    command = [executable, "--cd", str(cwd), "--no-alt-screen"]
    for option in ("--sandbox", "--ask-for-approval"):
        if option in parent_command:
            command.extend([option, parent_command[parent_command.index(option) + 1]])
    return [*command, "resume", child]
