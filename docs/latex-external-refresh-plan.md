# Refresh externally edited LaTeX files

## Requirements

- While a LaTeX source file is open, detect changes made on disk by an agent or another program and refresh the editor automatically when its buffer has no unsaved edits.
- Preserve unsaved editor changes if the disk file changes. Clearly indicate the conflict and offer an explicit reload action with confirmation before discarding local edits. Keep the existing save conflict protection.
- Preserve the current file, caret, selection, and scroll position as far as practical during a clean refresh. Mark the PDF preview as potentially stale.
- Report a missing, renamed, or unreadable file without discarding the editor buffer; recover when it becomes readable again.
- Avoid applying delayed responses to a different project or file, overwriting edits made while a read is in flight, or treating the editor's own save as an external conflict.

## Design

Poll the existing context-aware LaTeX read operation for the currently open source file at a modest interval, without overlapping requests. Compare its revision with the editor's saved revision. On a change, recheck the project, file, revision, buffer, and pending save state before applying the response. If the buffer is clean, update its text, encoding, line endings, and revision while retaining selection and scroll position. If dirty, show a persistent conflict message and keep both the local buffer and original save revision; use the existing refresh action with explicit discard confirmation to reload from disk. Do not repeatedly prompt during polling.

Coordinate polling with open, save, reload, project switches, and disposal using request identities and in-flight state. Handle transient read failures without clearing text, and resume polling after errors. Mark a changed file's preview stale whether the buffer was refreshed or a conflict was detected. File-tree synchronization and automatic PDF compilation are outside this change.

## Implementation and validation

1. Implement lifecycle-managed external change monitoring and safe clean-buffer refresh, including race handling and preview staleness.
2. Add conflict and missing-file feedback with an explicit safe reload path; preserve current optimistic save checks.
3. Add behavioral coverage for external edits, dirty buffers, save/open races, missing files, and cleanup, plus required frontend assertions. Run the relevant LaTeX and service tests in the project environment and update the LaTeX documentation.

Requirements, design, and implementation plan approved by the user.
