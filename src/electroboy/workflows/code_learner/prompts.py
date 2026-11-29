"""Direct-write prompts for trusted Code Learner generation."""

from __future__ import annotations

from pathlib import Path

from electroboy.instructions import load_instruction


def shared_instructions(raw_knowledge: Path, invocation_id: str) -> str:
    return (
        load_instruction("electroboy.workflows.code_learner", "shared-instructions.md")
        .format(
            raw_knowledge_1=raw_knowledge,
            invocation_id_2=invocation_id,
            invocation_id_3=invocation_id,
        )
        .strip()
    )


def component_discovery_prompt(
    root: Path,
    course_root: Path,
    raw_knowledge: Path,
    components_path: Path,
    invocation_id: str,
) -> str:
    task = (
        load_instruction("electroboy.workflows.code_learner", "component-discovery.md")
        .format(
            root_1=root,
            course_root_2=course_root,
            components_path_3=components_path,
            components_path_4=components_path,
        )
        .strip()
    )
    return f"{shared_instructions(raw_knowledge, invocation_id)}\n\n{task}"


def module_discovery_prompt(
    components_path: Path,
    modules_path: Path,
    raw_knowledge: Path,
    invocation_id: str,
) -> str:
    task = (
        load_instruction("electroboy.workflows.code_learner", "module-discovery.md")
        .format(
            components_path_1=components_path,
            modules_path_2=modules_path,
            modules_path_3=modules_path,
        )
        .strip()
    )
    return f"{shared_instructions(raw_knowledge, invocation_id)}\n\n{task}"


_LESSON_FORMAT = load_instruction(
    "electroboy.workflows.code_learner", "lesson-format.md"
).strip()


def architecture_course_prompt(
    components_path: Path,
    modules_path: Path,
    raw_knowledge: Path,
    output_root: Path,
    invocation_id: str,
) -> str:
    task = (
        load_instruction("electroboy.workflows.code_learner", "architecture-course.md")
        .format(
            components_path_1=components_path,
            modules_path_2=modules_path,
            raw_knowledge_3=raw_knowledge,
            output_root_4=output_root,
            LESSON_FORMAT_5=_LESSON_FORMAT,
            output_root_course_json_6=output_root / "course.json",
            output_root_7=output_root,
        )
        .strip()
    )
    return f"{shared_instructions(raw_knowledge, invocation_id)}\n\n{task}"


def module_course_prompt(
    module_id: str,
    components_path: Path,
    modules_path: Path,
    raw_knowledge: Path,
    output_root: Path,
    invocation_id: str,
) -> str:
    task = (
        load_instruction("electroboy.workflows.code_learner", "module-course.md")
        .format(
            module_id_1=module_id,
            components_path_2=components_path,
            modules_path_3=modules_path,
            module_id_4=module_id,
            output_root_5=output_root,
            LESSON_FORMAT_6=_LESSON_FORMAT,
            output_root_course_json_7=output_root / "course.json",
            module_id_8=module_id,
            output_root_9=output_root,
        )
        .strip()
    )
    return f"{shared_instructions(raw_knowledge, invocation_id)}\n\n{task}"


def function_course_prompt(
    symbol: str,
    components_path: Path,
    modules_path: Path,
    raw_knowledge: Path,
    output_root: Path,
    invocation_id: str,
) -> str:
    task = (
        load_instruction("electroboy.workflows.code_learner", "function-course.md")
        .format(
            symbol_1=symbol,
            components_path_2=components_path,
            modules_path_3=modules_path,
            output_root_4=output_root,
            LESSON_FORMAT_5=_LESSON_FORMAT,
            output_root_course_json_6=output_root / "course.json",
            symbol_7=symbol,
            output_root_8=output_root,
        )
        .strip()
    )
    return f"{shared_instructions(raw_knowledge, invocation_id)}\n\n{task}"
