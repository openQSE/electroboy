# File Viewer Design

## Purpose and scope

The file viewer lets a user browse directory contents and open text, images,
and videos. Markdown keeps its rendered document view. Other text opens as
literal text, with an edit mode for the underlying content. Image and video
files open in a separate popup displaying an Image/Video pane.

This design covers browsing and viewing existing files. Creating documents,
project selection, and inserting file links retain their existing workflows.

## Browsing and selection

The document-opening browser uses the existing file listing mode instead of
Markdown-only filtering. It displays directories and files of every extension,
including unsupported formats, and permits selecting any file. Hidden entries
continue to follow the existing Show Hidden control. Directory-only and
purpose-specific pickers retain their selection rules.

The existing listing truncates results at 300 entries. Add pagination to the
file listing contract, with a stable ordering of directories followed by files
and a deterministic name tie-breaker. Return a continuation cursor and show a
Load more control until all entries have been retrieved. Refreshing or changing
hidden-file visibility resets pagination. If a directory changes between
requests, refresh restarts the listing; the interface must not imply that a
partial listing is complete. Directory expansion in the tree uses the same
pagination behavior independently for each expanded directory.

Selecting a file dispatches by its resolved type. Markdown opens through the
existing document target. Text opens in the file pane. Supported media opens in
a new popup. An unsupported or unreadable file produces a clear message with
its name; it is never silently omitted from the listing. A blocked popup also
produces a visible message.

## File classification and text

A reusable file-viewing capability owns classification and read operations.
It identifies Markdown by the existing document type rules. An explicit,
case-insensitive extension and MIME mapping identifies supported media. For
other files, inspect a bounded sample for NUL bytes and valid UTF-8, then decode
the complete file as UTF-8 before presenting it as text. Files that fail this
check are unsupported binary files. UTF-8 without a filename extension works;
non-UTF-8 files receive a clear encoding error rather than lossy conversion.
The generic text viewer accepts up to 8 MiB and reports larger files.

Markdown uses the existing rendered and editing behavior. Other text uses an
escaped, whitespace-preserving display, so HTML and JSON are readable without
executing markup or interpreting ordinary text as Markdown. Edit switches to
the raw text editor. Saving preserves the exact decoded content unless the user
changes it, and uses the existing document save and conflict protections where
they apply. Extend those protections to generic text rather than bypassing them.
Do not create a file merely by opening it. Report external modification, read,
and save failures without discarding unsaved edits.

## Image and video pane

Provide a reusable Image/Video pane registered with the existing pane and popup
composition mechanisms. Opening media from the file browser creates a separate
popup and selects that pane with the chosen file loaded. Each open action uses
an independent popup so viewing a second file does not replace the first.
The popup shows the filename and an accessible loading or error state. Images
fit within the available area while preserving aspect ratio. Videos use native
browser controls and do not autoplay. Browser codec support determines whether
a particular video can play; failures are reported in the pane.

The initial mapping supports SVG, PNG, JPEG, GIF, WebP, and AVIF images,
and MP4, WebM, and Ogg video. Display SVG using the browser image element.
Additional types require an explicit mapping and tests.

The pane appears in the standard pane popup menu and follows the existing pane
layout, lifecycle, resizing, and popup behavior. Selecting it from the menu opens
an empty pane with Open and Open Folder actions. The pane retains open media
in a dropdown and supports Single and Grid views. Closing a file selects a
neighbor and closing the last one clears the pane. See the
[collection and Grid design](media-grid-design.md) for picker, playback,
navigation and pop-out behavior.

## Image and video navigation

The wheel zooms around the pointer, keeping the same point of the image
or video under it. Trackpad scrolling uses the same continuous scale.
The View controls zoom around the center of the pane by a factor of 1.25 and show
the current percentage. Actual size centers the media at 100%. Fit to pane
recenters it and follows pane resizing until the next manual zoom or pan.

Drag with the middle mouse button to pan. Holding Space while dragging with
the primary button provides the same action on a Mac or
trackpad. The cursor becomes a grabbing hand during a drag. A plain secondary
click keeps its normal menu. Releasing the pointer, canceling a gesture or
losing focus ends the drag. Opening or refreshing media in Single restores fit mode.

Verify pointer anchoring and the zoom readout in docked and popup panes.
Exercise both drag gestures, cancellation, fit after resizing, and
normal video playback. Leave the tools shelf scrollable independently.

## Pane tools

The Image/Video pane has the same tool context menu, visual styling, placement,
keyboard behavior, and responsive layout as the File pane. Its File section
provides Open, Open Folder, Close, and Refresh. Its View section provides zoom in, zoom out,
a zoom indicator, and reset or fit to pane. Zoom applies to both image and
video presentation without changing the media file. Disable actions that have
no applicable target. The existing native video controls handle playback.

The shared pane tools controller already provides sections and action buttons,
but File, Corkboard, and Agent each construct similar menus separately. Extend
the shared pane tools API with reusable menu and menu-item primitives using the
File pane's existing classes and behavior. These primitives accept labels,
icons, actions, and enabled or visible state; pane modules supply their own
actions and refresh state. Keep file-specific actions in the file module.
Migrate the File pane to the shared primitives as the reference consumer and
use them for Image/Video. A subsequent implementation phase migrates all existing pane tool context
menus to the shared template. Preserve each pane's actions, state, keyboard
access, and popup behavior during migration.

## Pane tools migration phase

After the shared template and Image/Video pane are established, inventory every
pane tool context menu, including docked and popup variants and optional module
panes. Migrate each to the shared shelf, section, menu, and action primitives
where applicable. The File pane appearance reference below governs their common
look and feel. Pane modules retain ownership of their controls, actions, and
state; the shared template does not introduce dependencies on individual panes.
Pane-specific controls and presentation needed for their function remain
available within the common structure.

Verify every migrated pane in its supported contexts. Check menu opening and
closing, resizing and remembered state, keyboard access, theme behavior, action
availability, and each pane's existing controls. Confirm optional panes remain
discoverable only when their owning modules are enabled. Compare the File pane
before and after migration to ensure its appearance and behavior are preserved.
Future pane implementations use the shared template and contribute their own
controls through its public interface.

## File pane tools appearance reference

The following describes the existing File pane tools as implemented in the
shared pane tools styles and controller and the File pane tools module. It is
the visual and interaction reference for the shared menu and media pane.
Theme variables determine the actual colors.

When closed, a narrow vertical **TOOLS** tab sits on the pane's right edge,
below the pane toolbar. Opening it reveals a right-hand shelf beside the pane
content. The tab disappears while the shelf is open. The shelf has a themed
panel background, a left border, a draggable left edge, and a **TOOLS** header
with an × close button. Its content scrolls vertically. The default width is
280 pixels, adjustable from 210 to 520 pixels, subject to the available viewport.
The open state and width are remembered when storage is available. The N key
toggles the shelf when focus is outside an editable control.

Inside the shelf, uppercase, bold section headings divide the controls with
horizontal borders. Sections expand and collapse in place. In the File pane,
the sections are Navigation, Find, View, and Actions, subject to the current
target. Navigation has side-by-side back and forward icon buttons. Find has a
search field and up/down buttons on one row, a replacement field and Replace
button, and a match-case checkbox with status. View has zoom-out and zoom-in
buttons around a centered percentage, unless a supplied zoom control is used.

Actions contains the applicable Start agent, Pop, and Open in IDE buttons,
followed by expandable File, Mode, and Export menus. File offers Open, New,
Generate Corkboard, Close, and Refresh when applicable. Mode offers Preview and
Edit; Export offers Markdown, PDF, and DOCX. Menu headings have left-aligned
labels and a right-facing chevron that points down when expanded. Their entries
appear indented beneath the heading in the shelf, rather than in a floating
submenu. An action status appears below the menus. Controls vary with the
selected target and available actions.

Buttons are compact, full-width and left-aligned within their rows, with small
line icons, rounded borders, subtle shadows, and theme-matched colors. Hover and
keyboard focus use a raised background and accent border; pressing gives an
inset appearance. The selected Preview or Edit mode has an accent highlight.
Disabled controls are faded. The shelf uses the active theme rather than fixed
colors, and the same appearance and behavior must survive the refactor.

## Service boundary and safety

The file browser module owns directory navigation and selection. A reusable
file-viewing module owns file classification, text operations, and media
routes and assets. The document module retains Markdown rendering and editing.
The frontend invokes these capabilities through registered module actions;
workflow-specific code does not own generic file behavior.

Resolve file paths on the server and enforce the same authorized project and
context boundaries used for document access on every read, save, and media
request. Reject traversal and symlinks resolving outside the authorized root.
Use the active context in popup requests and recheck access on each request.
The generic file browser may navigate outside a project for its other modes;
that does not grant the viewer access outside its authorized root. Explain an
access denial to the user.

Media responses set an allowlisted content type and inline disposition.
They set `X-Content-Type-Options: nosniff` and stream video without loading it
into memory. Support single HTTP byte ranges with correct 206, Content-Range,
Content-Length, and 416 responses so seeking works. Handle missing, changed,
and unreadable files explicitly. Do not serve arbitrary HTML through the media
endpoint or execute file contents in the service origin.

## Validation

Test listing beyond 300 entries, pagination across expanded directories,
hidden-file behavior, and unchanged picker selection rules. Exercise Markdown,
UTF-8 text with and without extensions, HTML shown literally, editing and save
conflicts, invalid encoding, oversized files, and unsupported binaries. Verify
that a selected image or video, including SVG, opens the correct popup and that
popup blocking and playback errors are visible. Verify the pane menu entry,
empty and populated pane states, open, close, refresh, zoom and fit, and native
video controls. Check the shared menu appearance, keyboard behavior, and state
updates in both File and Image/Video panes, including the existing File actions.
Test media types, range requests and seeking,
missing files, access boundaries, traversal, and escaping symlinks. Include
frontend assertions and service behavior tests, plus a browser-level manual
check of image display and video playback where a supported browser is
available.

## Implementation plan

The phases below are sequential. Review and validate each phase before moving
on, preserving review findings, decisions, commands, and results in the feature
artifacts required by the development workflow. Implementation begins after
this plan is approved.

1. **Isolate and establish a baseline.** Create a feature branch and a separate
   worktree so the running instance and its checkout are unaffected. Carry this
   approved design into the worktree. Activate the project environment and record
   the baseline status and focused File pane and file browser test results.
   Identify the running service port and state directory before starting a
   preview. Review the existing pane registry, document save contracts, and
   package manifests to confirm ownership and integration points.
2. **Complete directory browsing.** Add paginated, stable file listings and
   independent pagination for expanded directories. Make the document-opening
   browser list and select all files while preserving the other picker modes.
   Test large directories, hidden entries, refresh, and picker regressions.
3. **Support generic text.** Add reusable classification and text handling.
   Route Markdown to its existing viewer and other UTF-8 text to a literal
   preview and raw editor. Preserve save conflict handling and report unsupported,
   oversized, unreadable, and invalid-encoding files. Test reads, edits, saves,
   conflicts, and existing Markdown behavior.
4. **Establish shared pane menu primitives.** Extract the common menu structure
   into the shared pane tools API and migrate the File pane as the reference.
   Verify its existing layout, themed styling, actions, keyboard behavior,
   docked view, and popup view against the appearance reference above.
5. **Implement the Image/Video pane.** Register the pane in the standard pane
   menu and popup framework. Add the media service, SVG and other supported
   types, streaming and byte-range support, and the shared tool menu with
   Open, Close, Refresh, and view controls. Test access, responses, pane state,
   popup behavior, media loading, zoom, and video seeking.
6. **Migrate all pane tools.** Inventory existing pane tool menus and migrate
   them to the shared template, preserving module ownership and pane-specific
   behavior. Validate docked and popup variants, optional modules, styling,
   themes, shortcuts, state, and actions for every affected pane.
7. **Complete review and preview.** Run the prescribed code review, validation
   test review, validation, and documentation review gates; resolve findings
   and record results. Run focused tests for affected components and the full
   suite as appropriate. Start the branch's service on an unused separate port
   with a separate service state directory and report the address, process,
   and verification results. Exercise the browser workflow manually when a
   browser is available, and report any unverified behavior explicitly.
