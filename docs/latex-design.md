# LaTeX project workspace design

## Purpose and scope

The LaTeX workspace opens a local project, including an extracted Overleaf
source export, and provides source editing and a compiled PDF preview. Its
distinctive interaction is inverse search. Double-clicking the PDF opens the
corresponding source file and highlights the mapped line.

The workspace has three resizable vertical panes. The left pane contains the
project tree, the middle pane contains the source editor and Compile button,
and the right pane contains the PDF preview. The source files remain the
authoritative project content.

This design covers local directories. Users extract an Overleaf ZIP before
opening it. Direct ZIP import, Overleaf synchronization, HTML rendering,
collaboration, and forward search are outside this scope.

## Workspace and interaction

The LaTeX tab offers an Open Project action using the existing directory
selection mechanism. Attach an ElectroBoy project first; the directory picker
starts at its root. A LaTeX project is a directory with a user-selected main `.tex`
file. Detect likely main files from `\\documentclass` and suggest a choice;
ask the user to choose when the selection is ambiguous or detection fails.
Allow the main file to be changed without reopening the project.
Remember this choice and pane widths in browser local storage under a LaTeX
namespace, keyed by project identity. The last LaTeX project is remembered
separately for each attached ElectroBoy project in the same browser. Reopening
a missing project gives a useful error. The picker may navigate outside its
initial directory.

Use the plus/minus control beside the project tree to collapse or expand it.
The editor remembers its open file, PDF view, and unsaved draft in browser
storage for the attached project and pane. Reopening checks the draft against
the current file and preserves it if the file changed externally.

The tree displays directories and files, expands directories on demand, and
supports creating files and directories, renaming, and deleting entries. An
Add Images action accepts one or more local image files and copies their bytes
into a selected project directory. Preserve the original filenames and image
data. Report collisions and let the user choose a different name or cancel;
do not silently overwrite files. Refresh the destination tree after import.
Ask for confirmation before deletion, including recursive directory deletion.
Reject collisions and invalid paths, and refresh affected tree entries after
each operation. Rename or deletion of the open file or main file updates the
workspace selection; a deleted main file must be selected again before a
build. Images and other binary files remain visible in the tree; opening them
must not decode or overwrite them as text.

The editor opens text files from the tree, including `.tex`, `.bib`, `.sty`,
and `.cls` files. Preserve their contents and encoding on ordinary edits.
Use the active pane colors for the source editor. A bottom Build output panel
shows the compiler log and diagnostics. Its tab expands or collapses the panel,
and a horizontal divider resizes it. Remember the panel's size and visibility.
Open it automatically when compilation fails so diagnostics remain visible.
Soft-wrap source lines without changing the saved text, and scroll to the
highlighted source location using the wrapped layout. Use the standard pane
toolbar style for the editor and PDF controls.
Provide the applicable controls of the existing Markdown **source** editor,
including save, font size, and find and replace, using shared mechanisms where
practical. Markdown-specific rich formatting must not rewrite LaTeX source.
Identify any other existing source-editor controls during implementation and
preserve their applicable behavior. Show the active path, dirty state, save
status, and errors. Protect unsaved edits when switching files, reopening a
project, renaming or deleting the open file, or navigating away. Detect
external changes while a file is open. Refresh clean buffers automatically;
preserve unsaved edits and offer a confirmed reload when changes conflict.
Report missing or unreadable files without discarding the editor buffer.
Spell-check prose in the editor with Aspell and an English dictionary on the
service machine. LaTeX commands, references, math, comments, and verbatim
content are excluded. If Aspell or its dictionary is unavailable, the editor
reports the issue and remains usable. Right-click an underlined word to choose
an Aspell suggestion from the editor menu.

Attach a vertical Tools tab to the middle editor pane. It opens the shared
resizable pane-tools shelf beside the source editor, using the File pane's
presentation and keyboard interaction. The File tab provides the reference for
these controls:

- **Navigation** provides back and forward through opened project files, with
  unavailable directions disabled and unsaved-change protection.
- **Find** searches the active source file, shows the match count, navigates to
  previous and next matches, supports match case, and replaces the selected
  match. Support the File tab's Ctrl+F, Enter, Shift+Enter, and Escape behavior.
- **View** adjusts editor font size with a visible current value, independently
  of PDF zoom.
- **Actions** provide Open, New, Close, Refresh, and Open in IDE where the
  corresponding project-file operation is available. Refresh protects unsaved
  changes and uses the existing conflict handling. PDF download remains
  available for the compiled document.

Disable or hide actions when no suitable target exists. File tab actions tied
to Markdown export, corkboard generation, or a document agent do not apply to
LaTeX source without explicit support. The editor and PDF are simultaneously
visible, so a Preview/Edit mode switch is unnecessary. The shelf is owned by the
LaTeX capability and uses the shared pane-tools controller. Its controls follow
the File pane's behavior and use shared service interfaces where applicable.

Each divider is draggable and keyboard accessible, with usable minimum pane
widths. Pane resizing does not discard editor state. At narrow widths allow
horizontal scrolling rather than hiding a pane. The PDF view supports page
navigation, zoom, and scrolling. Show an empty state until a build succeeds.
Its own Tools shelf contains zoom and download controls, and its shortcut
applies when the PDF pane has focus. The preview background follows the pane
theme while PDF pages remain white.
The LaTeX title bar provides the standard pop-out action. Before opening the
separate window, resolve unsaved edits and restore the selected file there.
When it is the only pane, the shared workspace replaces it with an empty pane
and keeps its selector available. Closing the window restores LaTeX if the
space is still empty. Split workspaces retain their standard pop-out behavior.

Double-clicking an image in the tree opens it in the default image viewer on
the machine running the ElectroBoy service. Launch the system's default file
handler with the validated project path, without a shell. Report an error if
no handler is available or the launch fails. The interface identifies that
the viewer opens on the service machine; when the browser is remote, it does
not assume that the viewer appears on the browser's machine. Other binary
files remain visible but are not opened in the text editor.

## Compilation and preview

Use pdfLaTeX as the supported engine. The ElectroBoy service installation must provide
`pdflatex`, `latexmk`, `synctex`, `biber`, and the TeX packages needed by supported
projects. A Python package dependency alone does not install a TeX distribution;
installation and upgrade instructions must cover the platform-specific TeX
distribution and its packages. When the pane detects missing tools, it offers an
install button. On supported Linux architectures, the service downloads and
checksum-verifies a pinned TinyTeX runtime into its state directory, then
installs SyncTeX, Biber, IEEEtran, and common LaTeX packages there without administrator
access. The pane reports failures and the download's time and storage cost.
The editor's Packages tools install additional TeX Live packages into the
shared managed runtime. Existing installations can add `ieeetran` there.
The service and CLI look up managed tools before system tools; the CLI accepts
the service state root as configuration. The optional CLI installer can still
install system packages with apt. The installer must verify the tools and report
an actionable failure when they are missing. Document the supported platforms,
installation commands, and package requirements after validating them. Project
dependencies beyond the installed TeX packages must be reported clearly in the
build log. Projects requiring XeLaTeX or LuaLaTeX are outside this design.
The browser client requires no TeX tools. Compilation and SyncTeX lookup run on
the machine hosting the service, including when the browser is remote.

Use `latexmk` to run `pdflatex` on the selected main file. Report missing
tools and build failures in the interface with actionable diagnostics, including
when a tool is removed after installation. Run with a fixed argument list,
never a shell command assembled from project paths. Enable SyncTeX and
noninteractive error handling, disable shell escape by default, and set a
bounded execution time. Bibliography and repeated passes are handled by
`latexmk` when supported by the installed tools and project configuration.
The command ignores `latexmkrc` files, so projects that rely on custom
`latexmk` recipes need an explicit adaptation before they can build here.

Compile saves the active editor first. A failed save or unresolved external
change blocks compilation. Run one build at a time per project and disable
duplicate requests while it runs. Build from the project directory so relative
inputs resolve, with generated output in a dedicated project-local build
directory excluded from the source tree. Preserve the last successful PDF
and its matching SyncTeX data on failure. Show that preview as stale, display
the build log and status, and do not associate it with failed build output.
Publish a new PDF and SyncTeX pair only after successful completion. Mark the
preview stale when source files change after the build; do not imply that the
preview includes unsaved changes. Offer PDF download from the successful build.
Show a freshness notice when the preview is out of date; a current preview does
not need a success notification. The PDF page controls use accessible chevrons.

Collect compiler diagnostics with the build result and show a clear failure
summary, the reported message, source file, and line when available. Keep the
full build log accessible for context. Parse file-and-line diagnostics from the
compiler output, validate paths against the project root, and make each mapped
error selectable. On failure, open the first mapped error and highlight its
line; selecting another mapped error navigates to it in the same way. Preserve
unsaved edits through the normal file-switch flow. If a diagnostic has no valid
source location, display its message and log without guessing a line. If the
source changed after the build began, mark its diagnostic location as possibly
outdated. Warnings remain distinguishable from errors. CLI compilation reports
the same diagnostics and returns a nonzero status on failure.

Use a packaged PDF.js viewer so the application receives page coordinates
from double-clicks. Package the viewer and worker locally, with their license,
instead of depending on a remote CDN. PDF.js renders the PDF; it does not
perform source mapping. The service invokes the installed `synctex` utility
against the matching successful build to resolve a page and position. Convert
the click through the PDF viewport transform into the coordinate convention
expected by SyncTeX, accounting for zoom and rotation. Validate mapping with
real documents rather than relying on an assumed coordinate conversion.
The editor's Show in PDF action, also available from its right-click menu,
uses the source cursor line for forward SyncTeX navigation. The PDF text layer
allows selecting and copying text; image-only pages may not contain text.

On a successful lookup, resolve the returned source path inside the project,
open that file, scroll to the one-based source line, and visibly highlight it.
Use a column only if the mapping supplies a usable one. Preserve unsaved edits
through the normal file-switch flow. If the mapping is absent, invalid, stale,
or outside the project, show a clear message and leave the editor intact.
Because edits after compilation can move lines, warn that a stale preview may
point to an outdated location. A build identifier binds each lookup to the
displayed PDF and SyncTeX pair; discard responses for an older preview.

## Ownership and boundaries

Implement LaTeX as a reusable capability under `src/electroboy/modules/`,
with module-owned routes, frontend assets, and namespaced state. Register it
through the existing module and frontend contribution mechanisms, and update
both aggregate and split-package metadata. Keep project file operations,
build orchestration, and SyncTeX lookup in a reusable backend service; route
handlers translate requests and responses. The frontend owns pane layout,
editing interactions, PDF rendering, and display state. Reuse existing file
browser and document-editor behavior through supported interfaces where it
fits; extract a small shared interface only where necessary. The Markdown
renderer and Markdown PDF exporter are not LaTeX compilers.

Expose narrow operations for opening a project, listing and modifying entries,
reading and saving text, importing images, opening images in the system viewer,
starting and inspecting a build, fetching the current PDF, and resolving a PDF
location. Requests identify the selected project and
use project-relative paths. Responses provide explicit errors and build IDs.
Persist settings separately from source files through existing workspace state
facilities for service-owned state; browser-local layout and selection settings
use the LaTeX namespace described above. Avoid a new central global or
workflow-specific dependency.

Expose the same backend capability through ElectroBoy CLI commands. Provide
`electroboy latex compile` for a project directory and main file, and
`electroboy latex inverse-search` for a successful build, PDF page, and
coordinates. Provide `electroboy latex check` to report tool availability.
The commands produce useful diagnostics and exit nonzero on failure; inverse
search also offers machine-readable output containing the source path and
line. Define exact arguments and output in CLI help and user documentation.
CLI and service routes call the same Python operations and use the same build
and mapping rules. The GUI calls the service routes, which use that capability;
it does not launch a separate CLI process or implement a second compiler path.
Capability CLI providers use the `electroboy.module_cli` entry-point group.
This keeps their metadata distinct from workflow CLI providers, which allows an
older project runtime snapshot to coexist with a newer capability installation.

Resolve paths against the selected project root for every operation, including
SyncTeX results. Reject traversal and symlink escapes. Limit destructive
operations to that root. Treat imported projects as executable build input:
TeX and project build configuration can invoke programs or access files, so
run builds only when the user presses Compile, clearly identify the project,
and constrain the process according to the service's available isolation.
Disabling shell escape alone is not a sandbox. Do not claim untrusted projects
are safe to compile without an actual isolation boundary. Clean up temporary
builds on timeout and ensure failed or concurrent builds cannot replace a
published PDF and SyncTeX pair.

## Implementation checklist

Use this checklist to track implementation and review. Record validation
commands and outcomes below. Update the design when implementation reveals a
missing requirement or changes an agreed behavior.

### Phase 1 — Project capability

- [x] Review and approve requirements, this design, and the phased plan.
- [x] Register the reusable capability and package its backend and assets in
      aggregate and split installations.
- [x] Implement project selection, main-file detection and selection, and
      namespaced workspace settings.
- [x] Implement bounded tree listing, creation, rename, and deletion; handle
      collisions, symlinks, and selection changes.
- [x] Import image files into a selected directory without changing their
      bytes or silently overwriting an existing file. Open images with the
      service machine's default viewer on double-click, and surface errors.
- [x] Test file operations, path boundaries, state restoration, and module
      discovery. Review code and validation evidence.
- [x] Test image import, filename collisions, path validation, viewer launch
      and launch failure, including clear behavior for remote browser users.

### Phase 2 — Workspace and editor

- [x] Add the LaTeX tab, three accessible resizable panes, and project tree.
- [x] Integrate text editing and applicable Markdown source-editor controls,
      font sizing, dirty state, save conflict handling, and safe navigation.
- [x] Add the editor pane's Tools context menu with applicable File tab
      navigation, find and replace, font sizing, and file actions.
- [x] Verify Tools keyboard shortcuts, search and replacement, enabled states,
      editor font sizing, navigation, and conflict handling.
- [x] Test file switching, unsaved edits, binary files, resizing, and existing
      Markdown behavior. Add frontend static assertions in service tests.
- [x] Review code and validation evidence before proceeding.

### Phase 3 — Build and PDF preview

- [x] Detect missing tools in the pane and install a verified private runtime
      when the user selects the install button. Document supported platforms
      and actionable installation failures.
- [x] Implement tool detection, bounded pdfLaTeX `latexmk` builds,
      logs, save-before-build, and atomic publication of successful artifacts.
- [x] Display compiler diagnostics, highlight the first mapped error, and
      support navigation to other errors while preserving unsaved edits. Show
      the full log and handle unmapped or stale locations.
- [x] Add CLI commands for checking tools and compiling through the shared
      backend; verify their help, results, and failure exit codes.
- [x] Package PDF.js and implement PDF display, navigation, zoom, and download.
- [x] Test successful and failed builds, missing tools, timeout, concurrent
      requests, stale previews, and matching artifact publication.
- [x] Test diagnostics in main and included files, multiple errors, unmapped
      messages, changed sources, and invalid paths. Verify CLI and GUI report
      consistent failures.
- [x] Review package contents, code, and validation evidence.

### Phase 4 — Inverse search and acceptance

- [x] Implement PDF coordinate conversion, SyncTeX lookup, path validation,
      source navigation, line highlight, and stale-result handling.
- [x] Add the inverse-search CLI command and verify that it and the GUI service
      route use the same lookup operation and return consistent mappings.
- [x] Exercise a multi-file project with figures and bibliography, including an
      extracted Overleaf export, using the installed pdfLaTeX toolchain.
- [x] Verify clicks at multiple pages and zoom levels open the expected source;
      exercise missing mappings and edits made after compilation.
- [x] Run focused service and capability tests, relevant composition and wheel
      checks, and the full suite as appropriate. Record commands and results.
- [x] Complete code review, validation test review, validation, and
      documentation review; resolve findings and record any limitations.

## Validation record

- The managed installer was exercised with the pinned Linux x86-64 archive and
  its package downloads. The resulting runtime compiled a project and mapped a
  PDF position back to source. The installed runtime used about 757 MiB.
- A browser exercise verified that missing tools reveal the install button,
  successful installation hides it, and installation errors leave retry enabled.
- The service regression and LaTeX tests passed with 279 tests and two
  subtests. Focused installer and LaTeX checks passed after the toolchain
  detection was expanded to include Biber.
- The focused LaTeX tests exercise project path boundaries, image operations,
  source conflicts and encodings, the CLI, real pdfLaTeX builds, failed builds,
  multiple diagnostics, SyncTeX, concurrent build locking, and timeout cleanup.
- A browser exercise covered opening a project, find and replace, font size,
  keyboard resizing, save, restoration, compilation error highlighting,
  retained preview, two zoom levels, and navigation into an included file on
  page two.
- A public Overleaf-created thesis template was extracted and compiled with
  `electroboy latex compile`. It contains multiple files, figures, and a
  bibliography. The archive is available from the
  [template repository](https://github.com/BCMSLab/latex_templates).
- Aggregate and split-module wheels were built and the PDF.js assets and license
  inspected. Split-package startup checks pass for core alone and each workflow.
- The full test suite was interrupted after an unrelated corkboard browser smoke
  failure and a stall in IDE network sandbox cleanup; it has not completed. A
  focused service and CLI regression run passed. The apt package selection was
  simulated successfully on Ubuntu.
  Rocky Linux's default repositories lacked several proposed dnf packages, so
  automatic tool installation is limited to apt-based Linux.
- A broader run excluding the browser smoke file, the stalled IDE sandbox file,
  and an unrelated nested Git worktree test passed with 787 tests, two skips,
  and one deselection. The implementation and tests received a manual review;
  the excluded checks remain open validation limitations.

The broader run used the following command after activating the project:

```bash
env -u ELECTROBOY_PROJECT_ROOT -u AI_PIPELINE_PROJECT_ROOT PYTHONPATH=src \
  python3 -m pytest -x -q --ignore=tests/test_browser_smoke.py \
  --ignore=tests/test_ide_network_sandbox.py \
  --deselect=tests/test_project_environment.py::ProjectEnvironmentTests::test_new_reuses_existing_git_worktree
```

## Acceptance criteria

A user can open an extracted multi-file LaTeX project, manage its tree, edit
source with the applicable Markdown source-editor controls, import images,
open them in the service machine's default viewer by double-clicking, resize
all panes, compile successfully, and inspect and download the resulting PDF. A
double-click on mapped PDF content opens and highlights the corresponding
source line. Failures leave source and the last successful preview intact and
show clear diagnostics; mapped compiler errors open and highlight their source
lines. The feature is discoverable and its assets are
present in both aggregate and split-package installations. On supported Linux
service platforms, the pane installs and verifies the pdfLaTeX toolchain when
needed. CLI commands and the GUI use the same service-side
build and lookup capability; no TeX tools are required on the browser client.
