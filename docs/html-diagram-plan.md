# Embedding interactive HTML in the Markdown file pane

The browser renders the HTML. ElectroBoy supplies the project file, presentation settings and window controls.

## Author experience

Use a relative image reference for an inline preview. A regular Markdown link remains a link.

```markdown
![QEC execution layers](qec-execution-layers.html)

![Performance dashboard](reports/dashboard.html)
```

The preview fills the width available to the surrounding text. Dragging the pane divider changes its size without reloading the page or adding horizontal scrolling to the document. The wheel scrolls the Markdown. Click the preview or focus its labeled button and press Enter or Space to open a separate resizable window. The window starts with the complete file in its default state. In the QEC example, this includes layer and arrow selection, zoom and pan.

The first version supports self-contained local UTF-8 HTML documents, including reports, charts and JavaScript applications. Files that depend on external scripts, sibling assets, web APIs or same-origin storage may be incomplete. Keep those resource permissions separate from presentation choices. Preserve existing images, code examples, Mermaid blocks and Markdown source.

## Reuse and module boundaries

Use the browser's [native iframe and srcdoc implementation](https://html.spec.whatwg.org/multipage/iframe-embed-object.html#attr-iframe-srcdoc) for parsing, layout, scripting, SVG and interaction. No custom HTML renderer, screenshot pipeline or third-party rendering dependency is needed.

| Owner | Responsibility |
| --- | --- |
| Markdown document service in `modules/document_service.py` | Recognize relative HTML image targets before image URL rewriting. Resolve the file, preserve the accessible label and emit an inert placeholder. |
| Markdown frontend in `modules/assets/` | Mount previews only in rendered documents. Register the asset through `modules/markdown_documents.py`. Follow the existing Mermaid activation and popup behavior. |
| Reusable HTML viewer in the document module | Accept source, title, preview or interactive mode, and theme. Configure the native iframe, size it and release observers and subscriptions on disposal. Keep Markdown parsing, project paths and workflow state outside the viewer. |
| Browser and existing theme service | Render the page and supply current colors through `ElectroBoyTheme.get()` and `subscribe()`. |

Both modes use the same viewer. Other callers can supply the same inputs without constructing Markdown. Adding a dashboard or report requires no new file-type handler. Keep content-specific presentation in optional styles or page-provided hooks. The viewer has no QEC filenames, layer IDs or workflow dependencies. Defer a provider registry until multiple implementations need one.

## Isolation and loading

Reuse the outer document frames in `modules/assets/documents.js` and `assets/service/pane-window.html`. Their permissions support the trusted ElectroBoy document UI. Give embedded project HTML its own inner iframe with only `sandbox="allow-scripts"`. Omit same-origin access, popups, forms and top navigation. The trusted host opens the popup synchronously on activation and reports blocked windows.

Resolve paths relative to the Markdown document. Reject absolute and remote targets and resolved paths outside the project, including symlink escapes. Show the label and an error for missing or unreadable files. Pass source as encoded data and assign it to the inner frame's `srcdoc` property. Never interpolate file markup into the host document or popup shell. Apply a restrictive content security policy before file content, allowing the inline scripts and styles needed by self-contained pages while blocking external resources, connections, forms and base URL changes.

An opaque frame prevents direct parent access to its DOM. A small script inside the frame handles palette updates and reports dimensions. Check the sending window and message shape, bound reported sizes and accept only known fields. An opaque origin alone cannot identify a frame. Send only public palette values to the frame. Ignore messages after disposal.

## Responsive presentation

**Default preview.** Show the complete page at a stable desktop layout width, scaled proportionally into the available column. Use the page's measured content height for ordinary reports. For continuously growing or viewport-dependent pages, bound the preview height and make the full view available through the popup. Keep an accessible activation button over the preview so embedded controls cannot capture scrolling or keyboard focus.

**SVG enhancement.** Prefer an explicit preview target supplied by the author. Otherwise use a single prominent SVG in the main content when its viewBox and surrounding structure identify a standalone drawing. If ambiguous, retain the full page. Apply preview-only styles inside the frame to isolate the drawing, remove minimum widths and height caps, and preserve its aspect ratio. Keep the page scripts and controls in the DOM. This lets the QEC file build its initial drawing without displaying its sidebar inline.

**Resize behavior.** Observe the Markdown container with the browser's [ResizeObserver](https://www.w3.org/TR/resize-observer/). Recompute the fit when the container changes width or the frame reports a new drawing size. Skip zero widths while hidden, resume when visible and avoid writing unchanged dimensions. Never reassign srcdoc during resizing.

**Interactive window.** Fill the window with the same sandboxed viewer in interactive mode. Let the page handle its own layout, controls and scrolling. Remove preview-only overrides. Keep open windows usable independently of the original pane.

## Color schemes

Use the existing theme service in each host window. Forward the initial palette and subsequent changes as CSS variables and color-scheme inside the frame. Provide defaults for common surfaces, text, controls and SVG labels. Preserve meaningful differences among layer and connection colors. Apply changes in place so selections and zoom survive. Leave the source file unchanged.

Authors can consume the theme variables directly. Hard-coded styles, canvas drawings and custom widgets may need page-specific support. Verify QEC contrast in light and dark modes and keep any additional styling separate from the generic viewer.

## Validation performed during design

- Inspected the existing document frames, Markdown asset registration, Mermaid popup and theme subscription API. The outer frames already host document pages. Their broader permissions make them unsuitable for directly executing project HTML.
- Loaded a temporary instrumented copy of `../qec-workflows/docs/qec-execution-layers.html` in Chrome 159 using native srcdoc, a script-only sandbox and restrictive resource policy. Show all increased visible nodes from 5 to 14. Zoom in produced 120%. The frame had an opaque origin and could not read the parent document.
- With temporary preview styles targeting the sample drawing, separate loads at 360, 720 and 900 CSS pixels produced matching SVG and document widths. This verifies the sizing approach for this sample. The integration checks below cover resizing with the viewer installed.
- Ran the existing document renderer and image regressions. All 10 selected tests passed. These establish a baseline for existing behavior.

```bash
source .electroboy/bin/activate
PYTHONPATH=src python3 -m pytest tests/test_service.py -q -k 'document_target_renderer or document_image'
```

## Implementation phases and acceptance checks

1. Add target resolution and tests for nested paths, missing files, invalid text, traversal, symlinks, ordinary links, images, code and Mermaid.
2. Add the shared viewer and both hosts. Test a plain report, a multi-chart dashboard and the QEC page. Check blocked popups, isolation, rejected messages, resource restrictions and cleanup. Add asset assertions in `tests/test_service.py`.
3. Validate in attached and detached panes. Drag the divider in both directions, hide and restore the pane, and check for clipping, reloads and document overflow. Open by mouse and keyboard. Toggle layers and arrows, zoom, pan and change schemes while checking state and contrast. Close and reopen the popup, then rerun the document and Mermaid regressions.

## Implementation verification

The viewer uses a 1280 CSS pixel layout for inline pages, with a 4096 pixel height limit before scaling. The full window keeps the application’s own scrolling. Authors can mark a preview target with `data-electroboy-preview`. The automatic SVG selection requires a single SVG with a viewBox inside `main`, a viewBox width of at least 400 units and a displayed width of at least half the frame.

The service and resolver suites passed 267 tests and 11 subtests. A separate Chrome smoke test verifies that a scripted page runs with an opaque origin, selects the SVG and receives the initial theme.

```bash
source .electroboy/bin/activate
export PYTHONPATH=src
python3 -m pytest tests/test_service.py tests/test_html_previews.py -q
python3 -m pytest tests/test_browser_smoke.py -q -k markdown_html_preview
```

A Chrome session against the ElectroBoy document endpoint used a temporary project with the QEC file and a two-chart report. The QEC preview fit content widths of 357, 912 and 1042 pixels without reloading. Hiding and restoring the preview preserved the document. Mouse and keyboard activation, reopening, individual arrow toggles, Show all, zoom and middle-button panning worked. Switching among Light, Dracula and ElectroBoy Dark preserved the active selection and zoom. The popup remained interactive after the original page closed. A separate nested-frame check used the file pane sandbox permissions.
