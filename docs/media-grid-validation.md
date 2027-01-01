# Image/Video collection validation

The operator approved the [design and six phases](media-grid-design.md).
Validation used the working tree based on `5cd65a8`, temporary projects
and isolated browser profiles. The service ran on loopback port 19041.

## Review and results by phase

1. **Picker.** The shared helper lives in the file browser module and
   loads in the workspace and pane windows. The Node test rejected wrong
   origins, sources, channels and modes, then checked cancellation, blocked
   popups, launch failures and cleanup. In Chromium, Scratch and Image/Video
   opened concurrent pickers and received their own selections. Both the
   current and highlighted directory worked. Cancel returned no selection.
2. **Collection.** Opened two SVGs with the same filename in different
   directories. Their full paths distinguished them. Selecting the same
   path twice retained one entry. Closing selected the neighbor. The browser
   regression also closes the last file and verifies the empty state.
3. **Grid.** Used two WebM videos and SVGs. Verified image and video title
   activation, keyboard playback, pause on starting a second video, native
   seek and mute, fullscreen, and saved positions after switching views.
   Playback continued when the playing tile moved offscreen.
4. **Gestures.** Checked pointer anchoring numerically, both drag gestures,
   Fit and Actual size, and a Single round trip. Review found that a mouse
   click on native controls could consume the next Space key. Returning
   mouse focus to the grid fixed Space-drag. Retested keyboard playback
   separately and confirmed that a native seek leaves the grid stationary
   even at 125% zoom.
5. **Folders.** Imported a folder containing 310 text files, 30 SVG images
   including an uppercase extension and two WebM videos. One earlier file
   outside the folder remained open. Repeating the import left 33 entries.
   Checked lazy preview loading and empty folder handling. The browser test
   simulates a second-page failure, skipped directories and duplicate files.
6. **Pop-out.** Exercised the Pop action and opened a workspace popup with
   the source pane identifier. Verified the restored collection, selection,
   transform and playback time. Checked Open Folder from an independent
   popup, a second pane with its own collection, a 390-pixel viewport and
   the Light and ElectroBoy Dark themes. In the main workspace, opened a
   32-item folder, fit the grid, zoomed in and used Pop. The popup retained
   all tiles and the same transform. Dock closed the popup. Changes made
   inside a popup are local to it. The handoff occurs when popping out.

## Reproduction

Use the activated project environment and the repository Python environment.
Chromium installed through Snap needs a visible temporary directory for
file-based browser fixtures. Use a fresh directory for each pytest run.

```bash
source .electroboy/bin/activate
export PATH="$PWD/venv/bin:$PATH" PYTHONPATH="$PWD/src"
python -m pytest tests/test_browser_smoke.py tests/test_service.py tests/test_file_viewer.py -q -k 'media_ or shared_picker or shared_pane_picker or file_browser or test_file_viewer'
CODEX_HOME="$(mktemp -d)" python -m pytest --basetemp="$(mktemp -d "$HOME/gridtestXXXX")" -q --tb=line
node --check src/electroboy/modules/assets/file-picker.js
node --check src/electroboy/modules/assets/media-pane.js
node --check src/electroboy/assets/service/js/core/runtime.js
git diff --check
```

All 33 focused tests passed. The live browser checks used Playwright with
a Chromium-based browser and generated media fixtures. Other browser engines
and codec combinations were not exercised.


## Full suite and baseline comparison

The final run passed 911 tests and 18 subtests, skipped 9 tests, reported
3 warnings and failed 5 tests. Each failure reproduced with the same
assertion on an archive of `5cd65a8` using the same local harness config
and pre-existing root test scripts. The comparison used the five failing
test IDs with the pytest command above. No media or picker tests failed.

| Test | Baseline finding |
| --- | --- |
| `test_interactive_command` | The local OpenCode test expects `run` and receives `mini`. |
| `test_browser_corkboard_uses_provider_default_grid_layout` | The expected Corkboard Grid option is absent. |
| `test_browser_editable_mind_map_adds_child_and_zooms` | The Mind Map editing and zoom probe differs from its expected result. |
| `test_browser_editable_mind_map_drag_preserves_and_reparents` | The Mind Map drag probe differs from its expected result. |
| `test_new_reuses_existing_git_worktree` | The project environment assertion fails on both revisions. |

An earlier run using a restricted executable search path passed 880 tests
and failed 36. That path omitted local agent providers and `nft`. Restoring
the activated environment resolved those additional failures. The final run
used a temporary Codex home. Two warnings came from tests returning
values in `test_config_args.py`. The third was a tarfile deprecation
warning in the LaTeX runtime tests.
