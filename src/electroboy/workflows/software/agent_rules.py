"""Agent document rules owned by the software-engineering workflow."""

from __future__ import annotations

from pathlib import Path

from electroboy.instructions import load_instruction
from electroboy.service.agent_rules import materialize_workflow_agent_rules
from electroboy.service.registry import AgentRuleDefinition

SOFTWARE_AGENT_RULES = (
    AgentRuleDefinition(
        id="software.structured-artifacts",
        label="Software Workflow Artifacts",
        priority=30,
        content=load_instruction(
            "electroboy.workflows.software", "structured-artifacts.md"
        ),
    ),
    AgentRuleDefinition(
        id="software.general-documents",
        label="Software Documentation",
        priority=40,
        content=load_instruction(
            "electroboy.workflows.software", "general-documents.md"
        ),
    ),
    AgentRuleDefinition(
        id="software.editor-context",
        label="Current IDE Editor Context",
        priority=50,
        content=load_instruction("electroboy.workflows.software", "editor-context.md"),
    ),
)


def materialize_software_agent_rules(root: Path) -> str:
    """Materialize the effective rules for a software project."""

    return materialize_workflow_agent_rules(root, "software")


def prompt_with_software_agent_rules(prompt: str, rules_path: str) -> str:
    """Add the invariant document-rule instruction to an agent prompt."""

    reminder = load_instruction(
        "electroboy.workflows.software", "document-rule-reminder.md"
    ).format(rules_path=rules_path)
    return f"{prompt.rstrip()}\n\n{reminder.rstrip()}\n"
