# LaTeX editor: attached project integration

## Requirements

- After attaching an ElectroBoy project, opening the LaTeX project picker starts at that project's directory, including when a LaTeX project was previously open.
- Associate the last opened LaTeX project with the attached ElectroBoy project, so switching projects does not restore another project's LaTeX workspace.
- If no ElectroBoy project is attached, explain that one must be attached before opening a LaTeX project.
- Preserve the existing unsaved-edit confirmation and LaTeX editor functionality.

## Design

Resolve the current project from the context-aware `/api/project` endpoint using the same active-project/activation-root convention as the existing document picker. Open a blank popup synchronously before fetching the project, then navigate it to the existing file browser with the resolved project root as its initial path. Close the popup and display an error if resolution fails. The initial path is a starting location, not a filesystem access boundary.

Key the last LaTeX project by the resolved ElectroBoy project root, rather than using the existing global key. Do not automatically restore the old global selection, whose association is unknown. Resolve the active project before restoring; verify the project has not changed before accepting a picker selection or restoring a workspace. Handle project changes without silently discarding unsaved edits, using the existing confirmation behavior. Keep pop-out restoration tied to the same project context.

## Implementation phases and validation

1. Connect the picker and project-scoped restoration to the active project; handle absent or changing project context and preserve dirty edits.
2. Add frontend asset assertions and targeted behavioral coverage for picker start, project switching, missing context, and unsaved edits as practical. Run the relevant service and LaTeX tests in the project environment.
3. Review the change and update user-facing documentation where appropriate.

This plan is pending requirements, design, and implementation-plan approval before implementation, as required by AGENTS.md.
