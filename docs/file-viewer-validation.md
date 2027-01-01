# File viewer validation

The feature branch starts at 42254f9. The separate preview uses port 9001.
The original service continued to listen on port 8765 during validation.

## Review findings and decisions

- The old Markdown picker reserved space for documents after many folders.
  Retain that behavior for New and page the complete list for Open.
- Open carries the selected path verbatim instead of converting a root-level
  name to a Markdown document name. Generic text is limited to 8 MiB.
  A content revision prevents overwriting external edits.
- The File, Agent, Corkboard and LaTeX menus use shared disclosure controls.
  Mind Map keeps its own icons. Code Learner and IDE reuse the common buttons.
  Agenda already uses the common controller and action buttons.
- The shared HTTP transport handles ranges. The file module owns MIME types
  and verifies that media resolves to a regular file inside the project.
- Review found missing shared scripts in standalone browser fixtures.
  The Agent and Mind Map fixtures load the same tools as the application.
  The LaTeX fixture also supplies its spellchecker and project picker contract.

## Checks and results

Run from the worktree after activating the project environment.

```bash
export PYTHONPATH="$PWD/src"
python3 -m pytest tests/test_service.py tests/test_file_viewer.py tests/test_ide_pane_assets.py tests/test_browser_smoke.py -k 'not test_browser_smoke or agent_context or agent_launch or agent_termination or latex_folder or file_preview_position or document_navigation_controller or pane_workspace_split or launch_choosers' -q --tb=line
python3 -m pytest tests/test_browser_smoke.py -k 'mind_map_open_picker or mind_map_picker_loads or latex_folder or agent_context or agent_launch or agent_termination' -q
git diff --check 42254f9 HEAD
```

The first command passed 292 tests and two subtests. All six selected
browser tests in the second command passed, including both corrected Mind
Map fixtures. The two selections overlap. Git reported no whitespace errors.

Chromium opened JPEG, PNG, SVG and WebM from the picker in separate windows.
The checks covered zoom, close, WebM seeking, byte ranges, blocked popups,
opening and refreshing from an empty pane, raw HTML editing and saving,
Markdown rendering and opening an extensionless file. A directory with 303
files and an expanded child with 303 more loaded both final entries.
The expanded File shelf produced byte-identical screenshots on the baseline
and feature branch in the same Chromium fixture. The N shortcut worked on
both. Other codecs and every combination of theme and pane were not exercised.

## Wider suite

Two IDE sandbox tests stalled in provider cleanup on both revisions. The
remaining suite was compared with the system PATH to avoid invoking a live
Codex backend from tests. This also removes local provider and Node tooling
from the usual environment, so these counts are specific to this comparison.

```bash
env PATH=/usr/local/bin:/usr/bin:/bin PYTHONPATH="$PWD/src" python3 -m pytest -q --tb=line -k 'not test_audit_and_allowlist_modes_start_and_cleanup and not test_deny_mode_blocks_spawned_child_and_keeps_unix_control'
```

The baseline recorded 764 passes and 136 failures. The branch comparison
recorded 777 passes and 136 failures. Both runs skipped two tests and
excluded the two hangs. Of the failures, 134 were common. The two additional
failures on the branch were the Mind Map fixtures fixed and rerun above.
The comparison preceded the final HTTP endpoint test and fixture fixes.
The full suite is not green.
