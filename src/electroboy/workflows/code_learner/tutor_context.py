"""Compact current-view context for the Code Learner tutor."""

from __future__ import annotations

from pathlib import Path

from electroboy.instructions import load_instruction

from .domain import CodeLearnerError
from .store import LearnerStore

TUTOR_CONTEXT_RELATIVE_PATH = ".electroboy/code-learner/tutor-context.json"
EDITOR_CONTEXT_RELATIVE_PATH = ".electroboy/ide/editor-context.json"


class TutorContextStore:
    """Persist the learner's current course and code view."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()
        self.store = LearnerStore(self.root)
        self.path = self.store.tutor_context_path

    def load(self, *, required: bool = True) -> dict[str, object] | None:
        value = self.store.read_object(self.path)
        if not value and required:
            raise CodeLearnerError(
                f"tutor context is missing: {TUTOR_CONTEXT_RELATIVE_PATH}"
            )
        return value or None

    def write_navigation(
        self,
        navigation: dict[str, object],
        *,
        project_id: str,
        writer_id: str,
    ) -> dict[str, object]:
        current = navigation.get("current")
        current = current if isinstance(current, dict) else {}
        nav = navigation.get("navigation")
        nav = nav if isinstance(nav, dict) else {}
        previous = self.load(required=False) or {}
        payload = {
            "schema_version": 1,
            "context_version": int(previous.get("context_version") or 0) + 1,
            "project_id": project_id,
            "writer_id": writer_id,
            "course": {
                "course_id": str(navigation.get("course_id") or ""),
                "mode": str(navigation.get("mode") or ""),
                "scope_id": str(navigation.get("scope_id") or ""),
                "concept_title": str(current.get("concept_title") or ""),
                "lesson_title": str(current.get("lesson_title") or ""),
                "lesson_path": str(current.get("lesson_path") or ""),
                "section_id": str(current.get("id") or ""),
                "section_title": str(current.get("title") or ""),
            },
            "source": dict(nav.get("code_view") or {}),
            "artifacts": {
                "components": self.store.relative(self.store.components_path),
                "modules": self.store.relative(self.store.modules_path),
                "raw_ai_knowledge": self.store.relative(self.store.raw_knowledge_root),
            },
        }
        self.store.write_state(self.path, payload)
        return payload


def tutor_bootstrap_prompt(root: Path | str, **_options: object) -> str:
    repository = Path(root).expanduser().resolve()
    return (
        load_instruction("electroboy.workflows.code_learner", "tutor-bootstrap.md")
        .format(
            repository_1=repository,
            TUTOR_CONTEXT_RELATIVE_PATH_2=TUTOR_CONTEXT_RELATIVE_PATH,
            EDITOR_CONTEXT_RELATIVE_PATH_3=EDITOR_CONTEXT_RELATIVE_PATH,
        )
        .strip()
    )


def require_repository_read_capability(command: list[str], root: Path | str) -> None:
    repository = str(Path(root).expanduser().resolve())
    rendered = " ".join(command)
    if repository not in rendered or TUTOR_CONTEXT_RELATIVE_PATH not in rendered:
        raise CodeLearnerError("Code Learner tutor command lacks repository context")
