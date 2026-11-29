"""Configured agent harnesses and immutable launch selections."""

from __future__ import annotations

import json
import os
from importlib.resources import files
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from electroboy.adapters.base import AgentRuntime
from electroboy.runtime import backend_config, runtime_for_role

from .sessions import AgentSession, AgentSessionError

DEFAULT_HARNESSES = {
    "codex": {"command": ["codex", "codex-ornl", "codex-atoz"]},
    "opencode": {"command": ["opencode", "ai-opencode"]},
}


def load_harnesses(path: Path) -> dict[str, str]:
    """Load configured commands, indexed by their full selection identity."""
    import yaml

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as output:
                yaml.safe_dump(DEFAULT_HARNESSES, output, sort_keys=False)
        except FileExistsError:
            pass
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ValueError(
            f"Cannot read harness configuration {path}: {error}"
        ) from error
    if not isinstance(data, dict) or set(data) - {"codex", "opencode"}:
        raise ValueError(f"Invalid harness providers in {path}")
    commands: dict[str, str] = {}
    for provider, entry in data.items():
        if (
            not isinstance(entry, dict)
            or set(entry) != {"command"}
            or not isinstance(entry["command"], list)
        ):
            raise ValueError(f"Invalid {provider} command list in {path}")
        for command in entry["command"]:
            if (not isinstance(command, str) or not command or "\0" in command
                    or ("/" in command and not Path(command).is_absolute())):
                raise ValueError(f"Invalid harness command in {path}: {command!r}")
            if command in commands:
                raise ValueError(f"Duplicate harness command in {path}: {command}")
            commands[command] = provider
    return commands


def _legacy_provider(binary: str) -> str:
    # Historical records may predate configuration. Do not use this for discovery.
    if binary == "opencode" or binary == "ai-opencode":
        return "opencode"
    if binary == "codex" or binary.startswith("codex-"):
        return "codex"
    raise ValueError("Unknown backend binary.")


@dataclass(frozen=True)
class AgentSelection:
    """Immutable selection captured for an agent or background job."""

    binary: str
    provider: str
    executable: str


def migrate_agent_selection(metadata: dict[str, object]) -> dict[str, object]:
    """Normalize recorded executable identity without guessing missing values."""
    result = dict(metadata)
    binary = str(result.get("provider_binary") or "")
    if not binary:
        binary = Path(str(result.get("provider_executable") or "")).name
    provider = str(result.get("provider") or "")
    try:
        derived = (
            provider if provider in {"codex", "opencode"} else _legacy_provider(binary)
        )
        if not binary:
            raise ValueError("Missing executable")
    except ValueError:
        result["provider_binary"] = ""
        result["selection_status"] = "unresolved"
    else:
        result["provider"] = derived
        result["provider_binary"] = binary
        result["selection_status"] = "resolved"
    return result


def resume_agent_binary(
    records: Iterable[dict[str, object] | None], requested: str,
) -> str:
    """Choose a recorded executable or require an explicit legacy choice."""
    binaries: set[str] = set()
    providers: set[str] = set()
    unresolved = False
    for record in records:
        if not record:
            continue
        metadata = record.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else record
        provider = str(metadata.get("provider") or "")
        if provider:
            providers.add(provider)
        binary = str(metadata.get("provider_binary") or "")
        if binary:
            binaries.add(binary)
        elif metadata.get("selection_status") == "unresolved":
            unresolved = True
    if len(binaries) > 1:
        raise AgentSessionError("Session records disagree about the executable.")
    if binaries:
        binary = next(iter(binaries))
        if requested and requested != binary:
            raise AgentSessionError("Agent session uses a different executable.")
        return binary
    if unresolved and not requested:
        raise AgentSessionError(
            "Select the executable used by this session before resuming."
        )
    return requested


class AgentBackend:
    """Resolve configured agent executables and prepare selections."""

    def __init__(
        self,
        lock,
        roots: Callable[[], Iterable[Path]],
        state_path: Path | None = None,
        config_path: Path | None = None,
    ) -> None:
        self.lock = lock
        self.roots = roots
        self.config_path = config_path or (
            next(iter(roots()), Path(".")) / "config/harness.yaml"
        )
        self.binary = "codex"
        if state_path and state_path.exists():
            try:
                saved = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    binary = saved.get("binary")
                    if isinstance(binary, str):
                        self.binary = binary
            except (OSError, ValueError, TypeError):
                pass

    def payload(self, root: Path | None = None, binary: str = "") -> dict[str, object]:
        commands = load_harnesses(self.config_path)
        available = {command: provider for command, provider in commands.items()
                     if shutil.which(command) is not None}
        selected = binary or self.binary
        if selected not in available:
            selected = next(iter(available), "")
        return {
            "backend": selected,
            "provider": available.get(selected, ""),
            "backends": list(available),
            "availability": {command: True for command in available},
        }

    def resolve(self, binary: str, root: Path) -> AgentSelection:
        """Validate and capture a selection independently of other agents."""
        commands = load_harnesses(self.config_path)
        provider = commands.get(binary) if isinstance(binary, str) else None
        if not provider:
            raise AgentSessionError(f"Harness is not configured: {binary}")
        executable = shutil.which(binary)
        if executable is None:
            raise AgentSessionError(f"Backend executable is unavailable: {binary}")
        return AgentSelection(binary, provider, executable)

    def resolve_recorded(
        self, binary: str, records: Iterable[dict[str, object] | None]
    ) -> AgentSelection:
        """Resume using recorded identity even if the configuration has changed."""
        providers = set()
        for record in records:
            if not record:
                continue
            metadata = record.get("metadata")
            metadata = metadata if isinstance(metadata, dict) else record
            if metadata.get("provider_binary") == binary and metadata.get("provider"):
                providers.add(metadata["provider"])
        if len(providers) != 1 or not providers <= {"codex", "opencode"}:
            raise AgentSessionError("Session provider is unresolved or inconsistent.")
        executable = shutil.which(binary)
        if executable is None:
            raise AgentSessionError(f"Backend executable is unavailable: {binary}")
        return AgentSelection(binary, providers.pop(), executable)

    def _opencode_cli_config(self) -> str:
        path = self.config_path.parent / "opencode.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            defaults = files("electroboy").joinpath(
                "assets/service/opencode-defaults.json"
            ).read_text(encoding="utf-8")
            try:
                with path.open("x", encoding="utf-8") as output:
                    output.write(defaults)
            except FileExistsError:
                pass
        try:
            configured = json.loads(path.read_text(encoding="utf-8"))
            inherited = json.loads(os.environ.get("OPENCODE_CLI_CONFIG_CONTENT") or "{}")
            if not isinstance(configured, dict) or not isinstance(inherited, dict):
                raise ValueError("settings must be JSON objects")
        except (OSError, ValueError) as error:
            raise AgentSessionError(f"Invalid OpenCode CLI settings: {error}") from error

        def merge(base, overrides):
            for key, value in overrides.items():
                if isinstance(value, dict) and isinstance(base.get(key), dict):
                    merge(base[key], value)
                else:
                    base[key] = value
            return base

        return json.dumps(merge(inherited, configured))

    def prepare_selection(self, session: AgentSession, selection: AgentSelection) -> None:
        """Prepare a session without binding it to later default changes."""
        session.metadata["provider"] = selection.provider
        session.metadata["provider_binary"] = selection.binary
        session.metadata["provider_executable"] = selection.executable
        session.metadata["selection_status"] = "resolved"
        if selection.provider == "opencode":
            session.environment["OPENCODE_CLI_CONFIG_CONTENT"] = self._opencode_cli_config()
        session.environment["ELECTROBOY_AGENT_BACKEND"] = selection.provider
        session.environment["ELECTROBOY_AGENT_EXECUTABLE"] = selection.binary
        command = backend_config(selection.provider, session.cwd, interactive=True).command
        if session.command and session.command[0] == command:
            session.command = [selection.binary, *session.command[1:]]

    def selected_runtime_factory(self, selection: AgentSelection):
        """Capture a selection for the lifetime of a background job."""
        def factory(role: str, root: Path) -> AgentRuntime:
            return runtime_for_role(
                role, root, backend=selection.provider,
                executable=selection.binary,
            )

        return factory
