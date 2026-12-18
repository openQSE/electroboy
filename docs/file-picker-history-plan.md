# File picker directory history

## Requirements

- When reopening a file picker from a file, mind map, corkboard, or other file-opening pane, start in the directory of the last successfully selected file.
- Keep history separate for each attached ElectroBoy project and share it among file-opening panes in that project. Use the active project directory when there is no usable history.
- Keep project attachment and LaTeX project directory pickers using their existing starting locations.
- Remember a directory only after a successful selection, not when a picker is cancelled. If the saved directory no longer exists or cannot be browsed, fall back to the original starting path.

## Design

The file browser page is shared by the document, generic file, mind map, and corkboard pickers. Give file-opening and file-creation callers an explicit project identity parameter, separate from the initial path. In the shared browser, use that identity to retrieve a browser-local last-directory entry. On successful selection, store the selected file's parent directory; for file creation, store the selected destination directory. Do not apply history to project-selection, LaTeX directory-selection, or link-insertion modes. Catch storage errors and retry the original initial path if browsing the remembered directory fails. Preserve existing popup selection channels and path validation.

## Implementation and validation

1. Pass project identity from all relevant pane and shell file-picker entry points, including popped-out panes.
2. Implement history and fallback in the shared browser; preserve current picker semantics and project isolation.
3. Add static service assertions and behavioral tests for cross-pane reuse, isolation, cancellation, stale paths, and both existing and new files. Run relevant service tests in the project environment and review documentation.

Pending approval of requirements, design, and implementation plan under AGENTS.md.
