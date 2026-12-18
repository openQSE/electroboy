# LaTeX workspace and PDF navigation

## Requirements

- Provide a visible control to collapse and expand the left LaTeX project tree, similar to the Build output control.
- Collapsing gives the reclaimed space to the source editor and leaves an accessible control to reopen the tree.
- Restore the previous tree width on expansion and remember the collapsed state in the browser. Keep the existing editor, PDF, file selection, and project state intact.
- Provide an explicit action and a source-editor right-click menu option to jump from the current source cursor line to the corresponding location in the last successful PDF build.
- Make rendered PDF text selectable and copyable while retaining PDF-to-source navigation.
- Report unavailable, stale, or unmapped source/PDF locations clearly, without losing unsaved source edits.
- Preserve the open source file and last successful PDF preview when switching pane types and returning, and when closing and reopening an ElectroBoy or LaTeX project.
- Preserve unsaved editor text during these transitions and surface any conflict with changes on disk rather than silently overwriting either version.

## Design

Add a compact tree toggle at the left edge of the LaTeX workspace, with a plus/minus indicator, descriptive accessible label, `aria-expanded`, and `aria-controls`. Hide the tree and its resize divider while collapsed; keep the toggle visible. Adjust the editor width while collapsed so it gains the released space, and restore the prior editor and tree widths on expansion. Preserve existing per-project width persistence and do not save temporary collapsed dimensions as the project's widths. Use browser storage for the tree visibility, matching Build output behavior, and tolerate unavailable storage. Maintain keyboard operation and avoid losing focus when toggling.

Add a clearly labeled **Show in PDF** action in the editor tools and the source editor's right-click menu that uses the current file and cursor line. Keep the action keyboard accessible and ensure the menu can be dismissed without changing the editor text or selection. Add a service operation using `synctex view` against the current successful build, validating the project-relative source path, line, build identity, and returned page and coordinates. Convert the SyncTeX location through the PDF.js viewport, scroll it into view, and briefly highlight it. If the build is stale, warn that the mapping may be inaccurate; do not save or compile implicitly. Reject responses for a changed build or project and explain when no mapping exists.

Render a PDF.js text layer over each canvas, aligned with the page viewport and regenerated on zoom. Support mouse text selection and copying. Route PDF double-click coordinates through the page container so existing PDF-to-source navigation continues to work with the text layer. Ensure selection, both navigation directions, and overlay positioning work at different zoom levels; document the gesture if needed. Scanned or image-only PDFs may have no selectable text.

Persist the open source path and useful view state per attached ElectroBoy project and LaTeX project, respecting multiple pane instances. Restore the last successful PDF using the existing build metadata, including its stale indicator, and restore the current page and zoom when available. Store unsaved buffers and their base revision as recoverable browser-local drafts before pane or project transitions, without writing to the source file automatically. When restoring, compare the draft's base revision with disk: restore the draft as dirty if the revision matches, or retain the draft and offer explicit conflict resolution if it differs. Clear drafts on save or explicit discard. Handle missing files, missing builds, storage failures, and stale asynchronous restoration without losing a recoverable draft or replacing the wrong pane's state.

## Implementation and validation

1. Implement the toggle, responsive sizing, width restoration, and browser persistence.
2. Implement and test SyncTeX source-to-PDF lookup, stale-build handling, coordinate conversion, the editor action, and the right-click menu.
3. Add and test the PDF text layer while preserving inverse search and zoom behavior.
4. Restore source, draft, and PDF state across pane toggles and project reopen; test project isolation, multiple panes, dirty drafts, external edits, missing files, and missing builds.
5. Add frontend assertions and behavioral tests for collapse, expansion, width persistence, and unavailable storage. Validate both SyncTeX directions with a real compiled document and check text selection and zoom in a browser where available. Run the relevant LaTeX and service regression tests and update documentation.

Requirements, design, and implementation plan approved by the user.
