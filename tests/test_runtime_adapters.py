from __future__ import annotations

import json
import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from electroboy.adapters.base import AgentInvocation  # noqa: E402
from electroboy.adapters.codex_exec import CodexExecRuntime  # noqa: E402
from electroboy.adapters.generic_cli import GenericCliRuntime  # noqa: E402
from electroboy.adapters.interactive_cli import (  # noqa: E402
    CodexInteractiveRuntime,
    codex_interactive_command,
)
from electroboy.config import RuntimeConfig  # noqa: E402


class RuntimeAdapterTests(unittest.TestCase):
    def test_generic_cli_parses_json_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = GenericCliRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="generic_cli",
                    command=sys.executable,
                    args=[
                        "-c",
                        "import json; print(json.dumps({'final_message': 'ok'}))",
                    ],
                ),
                tmp,
            )

            result = runtime.invoke(AgentInvocation(role="review", prompt="prompt"))

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message, "ok")

    def test_codex_exec_parses_jsonl_final_message(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        result = runtime._parse_stdout(
            '{"type": "turn.completed", "message": "done"}\n'
        )

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message, "done")
        self.assertEqual(result.raw_events[0]["type"], "turn.completed")

    def test_codex_exec_streams_concise_activity_events(self) -> None:
        activities: list[str] = []
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command=sys.executable,
                args=[
                    "-c",
                    (
                        "import json; "
                        "print(json.dumps({'type': 'item.completed', "
                        "'item': {'type': 'agent_message', "
                        "'text': 'Mapping the central conflict.'}}), flush=True); "
                        "print(json.dumps({'type': 'item.completed', "
                        "'item': {'type': 'agent_message', "
                        "'text': '{\\\"cards\\\": []}'}}), flush=True)"
                    ),
                ],
            )
        )

        result = runtime.invoke(
            AgentInvocation(
                role="corkboard_generation",
                prompt="prompt",
                activity_callback=activities.append,
            )
        )

        self.assertTrue(result.ok)
        self.assertEqual(activities, ["Mapping the central conflict."])
        self.assertTrue(result.structured_output)

    def test_codex_exec_extracts_provider_session_from_thread_event(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        result = runtime._parse_stdout(
            '{"type":"thread.started","thread_id":"session-123"}\n'
            '{"type":"turn.completed","message":"done"}\n'
        )

        self.assertEqual(result.provider, "codex")
        self.assertEqual(result.provider_session_id, "session-123")

    def test_codex_exec_builds_resume_and_fork_commands(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        resumed = runtime._command(
            AgentInvocation(
                role="code_learner_analysis",
                prompt="continue",
                provider_session_id="primary-session",
            )
        )
        forked = runtime._command(
            AgentInvocation(
                role="code_learner_course",
                prompt="build",
                fork_provider_session_id="primary-session",
            )
        )

        self.assertEqual(resumed[-3:], ["resume", "primary-session", "-"])
        self.assertEqual(forked[-3:], ["fork", "primary-session", "-"])
        self.assertEqual(resumed[-5:-3], ["--sandbox", "read-only"])

    def test_codex_exec_rejects_resume_and_fork_together(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        with self.assertRaisesRegex(ValueError, "cannot resume and fork"):
            runtime.invoke(
                AgentInvocation(
                    role="code_learner_analysis",
                    prompt="invalid",
                    provider_session_id="one",
                    fork_provider_session_id="two",
                )
            )

    def test_generic_cli_runtime_errors_return_agent_result(self) -> None:
        runtime = GenericCliRuntime(
            RuntimeConfig(
                name="missing",
                adapter="generic_cli",
                command="missing-agent-cli",
            )
        )

        result = runtime.invoke(AgentInvocation(role="review", prompt="prompt"))

        self.assertFalse(result.ok)
        self.assertIsNotNone(result.error)

    def test_codex_exec_adds_role_sandbox(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        review = runtime._command(AgentInvocation(role="code_review", prompt="p"))
        generation = runtime._command(
            AgentInvocation(role="corkboard_generation", prompt="p")
        )
        code_learner = runtime._command(
            AgentInvocation(role="code_learner_initialize", prompt="p")
        )
        code_learner_analysis = runtime._command(
            AgentInvocation(role="code_learner_analysis", prompt="p")
        )
        code_learner_course = runtime._command(
            AgentInvocation(role="code_learner_course", prompt="p")
        )
        coding = runtime._command(AgentInvocation(role="coding", prompt="p"))

        self.assertEqual(review[-2:], ["--sandbox", "read-only"])
        self.assertEqual(generation[-2:], ["--sandbox", "read-only"])
        self.assertIn('model_reasoning_summary="concise"', generation)
        self.assertNotIn('model_reasoning_summary="concise"', review)
        self.assertEqual(code_learner[-2:], ["--sandbox", "read-only"])
        self.assertEqual(code_learner_analysis[-2:], ["--sandbox", "read-only"])
        self.assertEqual(code_learner_course[-2:], ["--sandbox", "read-only"])
        self.assertEqual(coding[-2:], ["--sandbox", "workspace-write"])

    def test_codex_exec_uses_writable_sandbox_for_progress_file(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        command = runtime._command(
            AgentInvocation(
                role="code_review",
                prompt="p",
                progress_path=".electroboy/progress.md",
            )
        )

        self.assertEqual(command[-2:], ["--sandbox", "workspace-write"])

    def test_codex_interactive_strips_exec_args_and_adds_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = CodexInteractiveRuntime(
                RuntimeConfig(
                    name="codex",
                    adapter="codex_interactive",
                    command="codex",
                    args=["exec", "--json"],
                ),
                tmp,
            )

            command = runtime._command(
                AgentInvocation(role="design_author", prompt="p")
            )

        self.assertNotIn("exec", command)
        self.assertNotIn("--json", command)
        self.assertIn("--cd", command)
        self.assertIn("--sandbox", command)
        self.assertEqual(command[-1], "workspace-write")

    def test_codex_exec_uses_interactive_runtime_for_design_author(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            argv_path = root / "argv.json"
            script = (
                "import json, pathlib, sys; "
                f"pathlib.Path({str(argv_path)!r}).write_text("
                "json.dumps(sys.argv[1:]), encoding='utf-8')"
            )
            runtime = CodexExecRuntime(
                RuntimeConfig(
                    name="codex",
                    adapter="codex_exec",
                    command=sys.executable,
                    args=["-c", script, "exec", "--json"],
                    env=["PATH"],
                ),
                root,
            )

            result = runtime.invoke(
                AgentInvocation(role="design_author", prompt="author requirements")
            )
            argv = json.loads(argv_path.read_text(encoding="utf-8"))

        self.assertTrue(result.ok)
        self.assertNotIn("exec", argv)
        self.assertNotIn("--json", argv)
        self.assertIn("--cd", argv)
        self.assertIn("--sandbox", argv)
        self.assertEqual(argv[-1], "author requirements")

    def test_codex_interactive_resumes_provider_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = CodexInteractiveRuntime(
                RuntimeConfig(
                    name="codex",
                    adapter="codex_interactive",
                    command="codex",
                ),
                tmp,
            )

            command = runtime._command(
                AgentInvocation(
                    role="design_author",
                    prompt="p",
                    provider_session_id="019f3cb6-60c3-7320-896b-e5eb9a6a8dd2",
                )
            )

        self.assertIn("resume", command)
        self.assertEqual(command.count("--no-alt-screen"), 1)
        self.assertIn("019f3cb6-60c3-7320-896b-e5eb9a6a8dd2", command)

    def test_codex_interactive_command_preserves_configured_options(self) -> None:
        command = codex_interactive_command(
            "/tmp/project",
            args=[
                "--no-alt-screen", "-C", "/tmp/override",
                "-s", "read-only", "--no-alt-screen",
            ],
        )

        self.assertEqual(command.count("--no-alt-screen"), 1)
        self.assertEqual(command.count("-C"), 1)
        self.assertEqual(command.count("-s"), 1)

    def test_codex_interactive_discovers_new_session_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            root.mkdir()
            codex_home = Path(tmp) / "codex-home"
            session_id = "019f3cb6-60c3-7320-896b-e5eb9a6a8dd2"
            script = textwrap.dedent(
                f"""
                import json
                import os
                import pathlib
                import sys

                root = sys.argv[sys.argv.index("--cd") + 1]
                session = pathlib.Path(os.environ["CODEX_HOME"])
                session = session / "sessions" / "2026" / "07" / "07"
                session.mkdir(parents=True, exist_ok=True)
                path = session / "rollout-2026-07-07T09-13-33-{session_id}.jsonl"
                record = {{
                    "type": "session_meta",
                    "payload": {{
                        "session_id": "{session_id}",
                        "cwd": root,
                    }},
                }}
                path.write_text(json.dumps(record) + "\\n", encoding="utf-8")
                """
            )
            previous_home = os.environ.get("CODEX_HOME")
            os.environ["CODEX_HOME"] = str(codex_home)
            try:
                runtime = CodexInteractiveRuntime(
                    RuntimeConfig(
                        name="codex",
                        adapter="codex_interactive",
                        command=sys.executable,
                        args=["-c", script],
                        env=["PATH", "CODEX_HOME"],
                    ),
                    root,
                )

                result = runtime.invoke(
                    AgentInvocation(role="design_author", prompt="author")
                )
            finally:
                if previous_home is None:
                    os.environ.pop("CODEX_HOME", None)
                else:
                    os.environ["CODEX_HOME"] = previous_home

        self.assertTrue(result.ok)
        self.assertEqual(result.provider, "codex")
        self.assertEqual(result.provider_session_id, session_id)
        self.assertFalse(result.resumed_session)

    def test_codex_exec_extracts_structured_issues(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        result = runtime._parse_stdout(
            '{"message": "done", "issues": [{"issue_id": "CR-1"}]}\n'
        )

        self.assertEqual(result.issues[0]["issue_id"], "CR-1")

    def test_codex_exec_extracts_change_report(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        result = runtime._parse_stdout(
            '{"message": "{\\"ok\\": true, \\"final_message\\": '
            '\\"done\\", \\"changed_files\\": [\\"docs/a.md\\"], '
            '\\"created_files\\": [\\"docs/b.md\\"], '
            '\\"commit_message\\": \\"docs: record review\\"}"}\n'
        )

        self.assertEqual(result.changed_files, ["docs/a.md"])
        self.assertEqual(result.created_files, ["docs/b.md"])
        self.assertEqual(result.commit_message, "docs: record review")

    def test_codex_exec_honors_structured_failure(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )

        result = runtime._parse_stdout(
            '{"message": "{\\"ok\\": false, \\"final_message\\": '
            '\\"blocked\\", \\"error\\": \\"review failed\\"}"}\n'
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.final_message, "blocked")
        self.assertEqual(result.error, "review failed")

    def test_codex_exec_preserves_single_domain_json_object(self) -> None:
        runtime = CodexExecRuntime(
            RuntimeConfig(
                name="codex",
                adapter="codex_exec",
                command="codex",
                args=["exec", "--json"],
            )
        )
        record = {
            "schema_version": 1,
            "record_type": "component_reconciliation",
            "overlap_group_id": "overlap:example",
            "decision": "same",
            "partitions": [{"candidate_ids": ["a", "b"], "reason": "same"}],
        }

        result = runtime._parse_stdout(
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": json.dumps(record),
                    },
                }
            )
        )

        self.assertTrue(result.ok)
        self.assertEqual(json.loads(result.final_message), record)
        self.assertFalse(result.structured_output)

    def test_generic_cli_uses_configured_environment_allowlist(self) -> None:
        os.environ["ELECTROBOY_ALLOWED_TEST"] = "allowed"
        os.environ["ELECTROBOY_BLOCKED_TEST"] = "blocked"
        with tempfile.TemporaryDirectory() as tmp:
            runtime = GenericCliRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="generic_cli",
                    command=sys.executable,
                    args=[
                        "-c",
                        "import os; print(os.getenv('ELECTROBOY_ALLOWED_TEST', '')"
                        " + ':' + os.getenv('ELECTROBOY_BLOCKED_TEST', ''))",
                    ],
                    env=["PATH", "ELECTROBOY_ALLOWED_TEST"],
                ),
                tmp,
            )

            result = runtime.invoke(AgentInvocation(role="review", prompt="prompt"))

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message.strip(), "allowed:")

    def test_generic_cli_progress_monitor_accepts_updated_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            progress = root / "progress.md"
            progress.write_text("start\n", encoding="utf-8")
            runtime = GenericCliRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="generic_cli",
                    command=sys.executable,
                    args=[
                        "-c",
                        (
                            "import json, pathlib, sys; "
                            "pathlib.Path(sys.argv[1]).write_text("
                            "'agent step\\n', encoding='utf-8'); "
                            "print(json.dumps({'final_message': 'done'}))"
                        ),
                        "progress.md",
                    ],
                ),
                root,
            )

            result = runtime.invoke(
                AgentInvocation(
                    role="review",
                    prompt="prompt",
                    progress_path="progress.md",
                )
            )

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message, "done")

    def test_generic_cli_progress_monitor_does_not_fail_when_idle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            progress = root / "progress.md"
            progress.write_text("start\n", encoding="utf-8")
            runtime = GenericCliRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="generic_cli",
                    command=sys.executable,
                    args=[
                        "-c",
                        (
                            "import json, time; "
                            "time.sleep(0.2); "
                            "print(json.dumps({'final_message': 'done'}))"
                        ),
                    ],
                ),
                root,
            )

            result = runtime.invoke(
                AgentInvocation(
                    role="review",
                    prompt="prompt",
                    progress_path="progress.md",
                )
            )

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message, "done")

    def test_generic_cli_cancellation_stops_active_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cancel_event = threading.Event()
            runtime = GenericCliRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="generic_cli",
                    command=sys.executable,
                    args=["-c", "import time; time.sleep(30)"],
                ),
                tmp,
            )
            timer = threading.Timer(0.1, cancel_event.set)
            started = time.monotonic()
            timer.start()
            try:
                result = runtime.invoke(
                    AgentInvocation(
                        role="review",
                        prompt="prompt",
                        cancel_event=cancel_event,
                    )
                )
            finally:
                timer.cancel()

        self.assertLess(time.monotonic() - started, 3)
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "Agent invocation aborted.")

    def test_codex_cli_streams_structured_runtime_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            events: list[dict[str, object]] = []
            runtime = CodexExecRuntime(
                RuntimeConfig(
                    name="test",
                    adapter="codex_exec",
                    command=sys.executable,
                    args=[
                        "-c",
                        (
                            "import json; "
                            "print(json.dumps({'type': 'turn.started'}), flush=True); "
                            "print(json.dumps({'final_message': 'done'}), flush=True)"
                        ),
                        "--sandbox",
                        "read-only",
                    ],
                ),
                tmp,
            )

            result = runtime.invoke(
                AgentInvocation(
                    role="review",
                    prompt="prompt",
                    event_callback=events.append,
                )
            )

        self.assertTrue(result.ok)
        self.assertEqual(result.final_message, "done")
        self.assertEqual(events[0]["stream"], "stdout")
        self.assertEqual(events[0]["event"], {"type": "turn.started"})


if __name__ == "__main__":
    unittest.main()
