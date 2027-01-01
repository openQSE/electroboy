# Image/Video collections and Grid view

## Requirements

Each Image/Video pane owns an ordered list of open files. Open adds a file
and shows it in Single view. Reopening a path selects it once. A dropdown
in the pane header lists open files and selects one in Single view. Use full
paths to distinguish identical names.

Open and Open Folder both use ElectroBoy's built-in file browser. Any pane
can request a file or folder through the same shared picker module, whether
docked or in a separate window. Choosing a folder leaves the active project
unchanged. Cancelling either action leaves the pane unchanged.

Open Folder adds supported images and videos directly inside the selected
folder in browser order, preserves earlier opens and switches to Grid.
Grid shows the same collection even when files were opened individually.
Click an image or a video's title to open that file in Single. Both targets
support keyboard activation. Returning to Grid restores its zoom and position.

Videos have native controls in both views. In Grid, users can play, pause,
seek, adjust volume and enter fullscreen directly on a video. Interacting
with the video keeps Grid active. Exiting fullscreen returns to the same
grid position and scale. Starting a video pauses any other playing video
in that pane. Each video retains its playback position across view changes.

Both views support wheel zoom anchored at the pointer, middle-button drag
and Space + left drag to pan. Zooming and panning move the entire grid
without interrupting playback. A pan gesture starting on a tile must never
open it or toggle playback. Keep the zoom buttons,
percentage, Fit to pane and Actual size available in both views.

## Design

Keep the collection, current path and view in media-pane.js. Use the existing
pane header for the dropdown and Single/Grid switch. Retain shared pane tools
for File actions and zoom. Close removes the current item and selects a
neighbor. Refresh reloads the current view.

### Video playback and selection

Give each video tile a native `<video controls>` element and a separate
title button. Bind the Single action only to the title button. Leave clicks,
keyboard commands and slider drags on the player to the browser. Use a
button for each image so keyboard users can open it directly.

Track the playing video per pane. On a video's `play` event, pause the
previous player. Keep the playing element mounted during grid transforms,
even when it moves outside the visible area. Before removing a player,
pause it and save its current time by file path. Restore the saved time
once metadata loads in either view. Closing a file clears its saved time.

### Zoom and pan

Share the existing zoom calculations and pointer capture handlers between
views. Keep Grid's scale and offsets separate from Single so inspecting a
file cannot move the grid. End a drag on pointer cancellation, lost capture,
window blur or view change. Keep keyboard tile activation available without
triggering it on release of Space after a pan.

Treat the whole grid as one zoom target. Scale the tiles, labels and gaps
together without changing the column count during zoom. At 100% use the
default tile size. Fit to pane centers the complete grid. Allow the user
to reach every row by panning and bring keyboard-focused tiles into view.
Use the same wheel direction, sensitivity and pointer anchor as Single.

### Shared ElectroBoy picker

Extend the existing `file_browser` module. Publish a shared picker helper
for the workspace and standalone pane windows. It must work without the
workspace's project panel or a dependency on any pane. Expose
`pickFile(options)` and `pickFolder(options)`. The caller supplies a starting
directory and its context URL builder. Both operations return a promise
that resolves to the selected path or `null` on cancellation. Report a
blocked popup or launch failure to the caller.

Pane code can call `await window.ElectroBoyFilePicker.pickFolder({ path, contextUrl })`
or use `pickFile` with the same options. Supply a path string or an async
function that resolves the starting path. The helper reserves the popup
during the click before waiting for the function.

Reuse `/file-browser` and `file-browser.html` for both operations. Keep
`file-open` for files. Add `folder-open` to the accepted modes in
`file_browser_window_html` and reuse the existing directory navigation,
hidden-file toggle and keyboard controls. Allow selection of the current
folder or a highlighted directory. Label the confirmation button **Open
Folder**. Keep project activation, document, link and creation modes intact.

The helper owns popup creation, URL construction and message handling.
Give each request a unique selection channel. Check the origin, source
window, message type, mode and channel before accepting a result. Clean up
listeners and close detection on completion, cancellation or failure.
Concurrent requests from different panes must resolve independently.

Replace the private picker popup and message listener in `media-pane.js`
with calls to this helper. Keep media filtering, collection updates and
view changes in the Image/Video pane.

### Folder loading and pop-out

After folder selection, read all pages of `/api/files/browse` in file
mode using `next_offset`. Skip directories and unsupported files. Commit the
batch only after success. Report empty folders and errors without discarding
open files. Use `/api/files/media` for previews, loading near-visible tiles on
demand. Load video metadata without autoplay. A failed preview retains a
selectable label.

Keep `media_path` as the current item in the URL. Transfer the collection,
selection and mode through the existing pop-out handoff. Independent media
windows opened by the document browser still start with their own file.

## Implementation phase plan

The operator approved the design and all six implementation phases. See
[validation results](media-grid-validation.md) for the implementation checks. Work in
order, with one reviewable change per phase. Include static asset checks in
`tests/test_service.py` and browser behavior in `tests/test_browser_smoke.py`
as each feature lands. Record the commands, results and review decisions
for each phase before moving on.

### Phase 1. Share the file and folder picker

Paths: src/electroboy/service/app.py, src/electroboy/assets/service/file-browser.html, src/electroboy/modules/file_browser.py, src/electroboy/modules/assets/file-picker.js, src/electroboy/service/frontend.py, src/electroboy/assets/service/pane-window.html

Add `folder-open` to the service and browser. Expose `pickFile` and
`pickFolder` to workspace and standalone pane callers. Centralize popup
creation, context propagation, request routing, cancellation and cleanup.

#### Exit criteria

Two independent pane fixtures can pick files and folders concurrently.
Each receives only its own result. Verify current and highlighted folders,
blocked popups, cancellation, mismatched messages and listener cleanup.
Folder selection leaves the project unchanged. Existing project, document,
link and creation workflows pass their regression checks.

### Phase 2. Manage open media in Single view

Paths: src/electroboy/modules/assets/media-pane.js, src/electroboy/assets/service/pane-window.html

Replace the private picker with Phase 1's file operation. Add the ordered
collection and header dropdown. Route initial URL selection, Open, Close
and Refresh through the same selection logic. Keep the current path in
`media_path` and release the previous player when changing files.

#### Exit criteria

Open two files with identical names from different folders, distinguish
them in the dropdown and reopen one without duplicating it. Verify neighbor
selection on close, the empty state after the last close, cancellation and
independent pane collections. Existing Single zoom, pan and playback work.

### Phase 3. Browse the collection in Grid

Paths: src/electroboy/modules/assets/media-pane.js, src/electroboy/assets/service/pane-window.html

Build Grid from Phase 2's collection. Add the Single/Grid switch, accessible
image buttons, native video players and separate video title buttons.
Load previews near the viewport. Preserve a selectable label on failure.
Track playback time by path and coordinate playback within each pane.

#### Exit criteria

Individually opened files appear in Grid in dropdown order. Image clicks,
video titles and keyboard activation open the correct item in Single.
Play, pause, seek, volume and fullscreen leave Grid active. Starting another
video pauses the first. Check both playback positions after switching views
and verify that closing a file releases its player and saved time.

### Phase 4. Zoom and pan the whole grid

Paths: src/electroboy/modules/assets/media-pane.js

Share Single's gesture handling with the Grid surface. Keep separate view
transforms. Apply the Grid transform to all tiles together, preserving
layout and the playing video element. Distinguish pan gestures from tile
activation and native player interactions.

#### Exit criteria

Check off-center wheel anchoring, both drag gestures, zoom buttons, percentage,
Fit and Actual size in both views. Panning across a tile never opens it.
Dragging the seek bar leaves Grid stationary. Play a video, pan it offscreen
and back, then enter and exit fullscreen. Verify uninterrupted playback and
unchanged Grid scale. Open an image, zoom in Single and return to the same
Grid position and scale. Keyboard navigation brings offscreen tiles into view.

### Phase 5. Open a folder into Grid

Paths: src/electroboy/modules/assets/media-pane.js, tests/test_file_viewer.py

Connect Open Folder to Phase 1's folder operation. Follow every listing
page, filter supported files in browser order and merge unique paths into
the collection only after the last successful page. Show Grid on success.

#### Exit criteria

Use a mixed folder with more than 300 entries and supported files on the
last page. Verify ordering, case-insensitive extensions, skipped subfolders,
duplicate suppression and preservation of previous opens. Repeat the import.
Cancel, try an empty folder and simulate a later page failing. In each case
verify the previous view and collection remain intact.

### Phase 6. Verify pop-out and complete review

Paths: src/electroboy/modules/assets/media-pane.js, src/electroboy/assets/service/pane-window.html, tests/test_service.py, tests/test_browser_smoke.py, src/electroboy/assets/service/js/core/runtime.js, docs/media-grid-design.md

Extend the pop-out handoff to carry the collection, selection, mode, Grid
transform and playback positions. Exercise the complete workflow in docked
and popup panes. Check that opening media independently from the document
browser starts a separate collection.

#### Exit criteria

Pop out a zoomed grid containing images and videos. Verify its state,
switch views, open another folder and confirm the original picker and
playback rules still hold. Repeat with two independent panes. Check narrow
layouts, themes and keyboard focus. Run the focused suites and full suite
from the activated project environment.

```bash
python -m pytest tests/test_service.py tests/test_file_viewer.py tests/test_browser_smoke.py -q
python -m pytest -q
git diff --check
```

Complete code review, validation test review, validation and documentation
review. Record browser results, unresolved failures and any untested cases
alongside the review decisions.
