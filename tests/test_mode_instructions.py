"""The extracted instruction files must preserve the existing prompt output."""

import hashlib
import inspect
import json
from pathlib import Path

from electroboy.modules import corkboard_generation, creative_workspace
from electroboy.state_store import StateStore
from electroboy.workflows.code_learner import prompts
from electroboy.workflows.software import ad_hoc, cli


def _digest(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def test_creative_and_corkboard_prompt_parity():
    targets = [None] + [
        {"type": kind, "path": "project/example"}
        for kind in ("document", "freeform-corkboard", "folder-corkboard", "mind-map")
    ]
    creative = [
        creative_workspace._creative_writing_prompt(target) for target in targets
    ]
    corkboard = [
        corkboard_generation._prompt(
            workflow,
            {"type": scope, "path": "README.md"},
            {"id": mode, "label": "Example"},
            ["README.md", "src/main.py"],
        )
        for workflow in ("software", "creative-writing")
        for scope in ("file", "project")
        for mode in (
            "story-scenes",
            "characters",
            "events-timeline",
            "architecture-components",
            "dependencies-data-flow",
            "requirements-tasks",
            "save-the-cat",
        )
    ]
    assert (
        _digest(creative)
        == "6fe7b80193456661c07c5732c76efe759aadfae533db2df41e15d2803589eac0"
    )
    assert (
        _digest(corkboard)
        == "c39c76e4a2fd969d77b28d36661ea1854d2823c1fb54c68dabac3cfbf240e71b"
    )


def test_code_learner_prompt_parity():
    names = (
        "shared_instructions",
        "component_discovery_prompt",
        "module_discovery_prompt",
        "architecture_course_prompt",
        "module_course_prompt",
        "function_course_prompt",
    )
    outputs = []
    for name in names:
        function = getattr(prompts, name)
        arguments = {
            key: "example"
            if key in {"module_id", "symbol", "invocation_id"}
            else Path("/example/path")
            for key in inspect.signature(function).parameters
        }
        outputs.append(function(**arguments))
    assert (
        _digest(outputs)
        == "d7933f40336ccc01f7487268e5c28ce126b7775e5c4d94b317eb32f03145a379"
    )


def test_software_prompt_parity(tmp_path):
    store = StateStore(tmp_path)
    store.init_run(run_id="prompt-parity")
    outputs = [
        ad_hoc.ad_hoc_agent_prompt(".electroboy/local/agent-rules/software.md"),
        *[
            cli._authoring_prompt(store, stage)
            for stage in ("requirements", "design", "implementation-plan", "test-plan")
        ],
        cli._design_review_prompt(store, 1),
        cli._design_review_prompt(store, 2),
        cli._prompt_with_agent_progress("prompt", "progress.json"),
        cli._prompt_with_output_contract("prompt"),
        cli._documentation_sidecar_prompt(),
    ]
    outputs = [value.replace(str(tmp_path), "<root>") for value in outputs]
    assert (
        _digest(outputs)
        == "8b7a9069ea81b09ec13553bc667eb24013c3530f5bad87baa7c9985e6e815fe2"
    )
