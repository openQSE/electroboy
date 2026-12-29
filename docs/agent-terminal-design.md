# AI-Agent terminal and continuous scrollback

**Approved design.** Applies to the main agent pane, popped-out panes and
[recursive sidebars](agent-sidebar-design.md). Existing Codex processes keep
their original launch arguments until restarted or resumed.

## Decision

**Always pass `--no-alt-screen` explicitly to interactive Codex.** Ensure it
appears exactly once on new, resumed and sidebar commands. Keep the existing
working directory, sandbox, approval and prompt arguments. Verify the actual
child command and the active xterm buffer for each launch path. Restarting a
browser cannot change an existing agent's command.

ElectroBoy owns the alternate-screen-like behavior. Each pane has one
continuous normal terminal buffer for the session, one renderer and one
visible, draggable scrollbar. The mirror is the ongoing terminal representation
of the agent output. Scrolling never loads, copies or swaps buffers. There is
no History button, separate transcript, frozen snapshot or provider lookup.
**Tool expansion is future work and excluded from this implementation.**

## Operator experience

- Output follows the tail until the operator scrolls up. The first movement
  counts, even if the cursor is still visible or a write is in flight.
- While reading, the same buffer keeps receiving output. The passage stays
  in place while it is retained. Scrolling down reveals each intervening row,
  including rows written during reading, even while the agent is still busy.
- When writing stops, nothing changes about navigation. If the first visible
  row is 450 and the operator scrolls down one row, the next top row is 451.
  It must never jump back to 400, skip forward to the end or repeat a page.
  This example assumes unwrapped numbered lines and room below the viewport.
- Reaching the bottom deliberately resumes following. A write completing,
  an idle timer, a resize or a new prompt appearing cannot resume following.
  Keep the existing explicit submit-to-follow behavior. Pasting is not submission.
- Drag to select. Copy with Ctrl/Cmd+C or the existing menu. Preserve indentation,
  blank lines and logical breaks across soft wraps. Paste once at the composer
  caret without losing the draft or moving the viewport. Open Sidebar uses the
  captured selection and source session. Each window has its own position.
- On exit, leave the retained output scrollable and selectable. Disable process
  input and new forks according to the existing session rules.

## Data flow and ownership

```text
Codex --no-alt-screen → PTY → ordered session events → pane write queue
                                                           ↓
                                           xterm normal buffer, continuously updated
                                                           ↓
                                  one viewport with selection and a visible scrollbar
```

The [interactive launcher](../src/electroboy/adapters/interactive_cli.py) and
[sidebar launcher](../src/electroboy/adapters/codex_sidebar.py) enforce the
flag. The [session transport](../src/electroboy/service/sessions.py) continues
delivering terminal bytes in order. Parse control sequences once per pane.
Preserve actual terminal rows, styles, wrapping and wide characters. Cursor
movement and progress redraws must not append fictitious history. A rewrite
of a still-mutable screen row can change its contents. Scrollback cannot
recover text that was overwritten before it ever scrolled into history.

The [main runtime](../src/electroboy/assets/service/js/core/runtime.js) and
[pane window](../src/electroboy/assets/service/pane-window.html) share one
[terminal behavior](../src/electroboy/assets/service/js/core/terminal-behavior.js)
controller per pane and session. Keep normal composer, approval, interrupt
and [selection menu](../src/electroboy/modules/assets/agent-sidebar.js) paths.
Remove native Codex wheel forwarding from this path. No scroll gesture sends
PTY input. Leave shell, progress and other providers alone.

## Position during concurrent writes

**One owner decides the top row.** Keep a follow flag, a live marker for the
top retained row while reading, a user interaction counter and a terminal
generation. A marker moves with its row as older rows leave the buffer.
A numeric row index, pixel offset or distance from the tail is insufficient.

1. **Scroll.** Start from the row actually being displayed. Apply each wheel,
   trackpad, keyboard or thumb movement once. Preserve fractional trackpad
   motion. Advance the interaction counter immediately. Replace the anchor
   with the newly requested top row. A second gesture must build on the first
   even if a write callback or browser paint is pending.
2. **Write.** Continue draining the existing ordered queue. At commit, follow
   the bottom only in follow mode. Otherwise resolve the latest marker against
   the current buffer. An old callback must never restore a position captured
   before a newer gesture. Discard callbacks from a replaced terminal.
3. **Synchronize.** Use xterm's real scroll range from zero to `baseY`. Keep
   the scrollbar gutter visible in both agent views, with a disabled thumb
   when all rows fit. Use one input path per gesture. If ElectroBoy consumes
   a wheel event, suppress the default scroll. Treat scroll events caused by
   output or position correction as acknowledgments, never as fresh intent.
   During thumb drag, keep the user's requested row authoritative across writes.
   Verify the painted top row, `viewportY` and thumb agree after layout.
4. **Stop.** There is no transition on idle. The final write, a deferred fit
   and a late browser scroll event must all respect the latest user intent.
   The next downward gesture starts from the row the operator can see.
5. **Resize and retention.** Preserve the anchored logical line and wrap
   offset through reflow where possible. Test marker behavior after reflow.
   Keep the existing 10,000 scrollback rows plus the live screen. If an anchor
   is evicted, clamp to the oldest retained row and indicate truncation.
   Never restore a stale distance from the bottom. Keep selections stable
   while their rows survive. Clear an evicted selection instead of copying
   unrelated text. Release markers on replacement, reset or disposal.

The design requires no per-write copy of all retained rows, paused PTY,
second agent or unbounded pending output. The scrollbar must reflect actual
retained rows. If platform scrollbars auto-hide, provide a persistent gutter
and thumb bound to the same range and controller. Do not estimate transcript
length or introduce a second scrollable surface.

## Review findings and limits

The original structured history and frozen fallback both fail the continuous
scroll requirement. The native alternate screen also fails because xterm has
no local range. Inline output supplies the right source. Correct navigation
under load remains an implementation risk.

The existing write completion path calls `restoreLockedViewport` before
checking the interaction counter. A pending gesture can therefore lose to an
older lock. The current scroll handler can also refresh the lock after a
programmatic scroll, and a deferred fit can run when the queue empties. These
are candidate causes of backward jumps. Instrument them before claiming a
root cause. Replace competing restore paths for agent panes rather than adding
another timer or correction loop.

- **Source check.** In an isolated PTY, Codex CLI 0.180.0 with the explicit
  flag and a local response fixture emitted no alternate-screen entry.
  Chromium with xterm.js 5.3.0 at 110 columns by 32 rows retained all 100
  numbered entries once and in order. Scrolling up 18 rows moved the viewport
  from 186 to 168.
- **Anchor check.** In a separate synthetic full-buffer test, a marker held
  line 10769 through 100 single-row writes. Scrolling down 250 rows reached
  line 11019 in the same buffer. This checks the primitive only.
- **Concurrent wheel check.** With the existing helper, four bursts each
  appended 245 rows while eight upward wheel gestures ran. One burst moved
  the top row from 10969 to 10988 despite upward input. The first downward
  gesture after each stop advanced in these trials. The reported reversal
  after stopping remains unconfirmed. A stable final screenshot alone
  cannot establish correct navigation.
- **Reconnect.** Browser replay currently limits the tail to 300 events or
  roughly 250,000 characters. It cannot guarantee the previous 10,000 rows
  after reload. Report a replay gap and test reconnect separately. Ordinary
  scrolling must never request replay.
- **tmux.** The current transport samples pane captures with up to 2,000
  prior lines and derives deltas. It can miss intervening rows. Verify PTY
  first and test tmux independently before promising equivalent coverage.

## Validation and release gates

1. Reproduce the position bug on a disposable session. Compare idle and
   streaming runs with the same numbered output, terminal size and gestures.
   Start below capacity, then fill the buffer and force continuous eviction.
   Record the visible first and last labels, marker line, `baseY`, `viewportY`,
   scrollbar position, interaction counter, pending writes and fit callbacks
   around every gesture, commit and paint.
2. Scroll up during output. Stop the producer before, during and after a
   write callback. Test a downward step immediately, after the final fit and
   after idle. Each step must move toward newer rows by the idle control's
   distance, bounded by the tail. Check every intermediate viewport for
   reverse jumps, duplicates and gaps. Repeat while the producer continues.
3. Test mouse wheel, fractional trackpad input, dragging the thumb, keyboard
   scrolling, a one-row departure from the tail, rapid direction changes,
   redraws, resize, eviction, exit and session switches. Verify one unchanged
   terminal instance, one visible scrollbar and no extra history requests.
4. Repeat in the main pane, pop-out and nested sidebars with independent
   readers. Verify selection, multiline copy, paste, sidebar focus and draft
   preservation during writes. Measure responsiveness and memory at capacity.

Do not release on the strength of a launch flag or an idle scroll test.
The stop-then-scroll-down sequence and uninterrupted access to newly written
rows must pass before rollout.

## Implementation validation

Open [the browser regression fixture](../tests/agent-terminal-scrollback.html)
in Chromium with access to the same xterm.js 5.3.0 CDN assets as the service.
It checks each scroll request, write completion and painted viewport below
capacity and during eviction, then checks selection through two column changes.
The test uses the production controller. It requires no active agent.

On upstream `3b1996e`, a one-row upward gesture during a 25-row write at
capacity moved the top label from 10808 to 10832. With the controller, the
same gesture reached 10807 and stayed there through paint. The browser
fixture passed 1,496 viewport checks and the selection reflow check.

A separate local PTY fixture printed its arguments and 12,000 numbered rows.
New, resumed and sidebar commands each supplied the flag once. In Chromium
each stream used the normal buffer and passed 1,472 position checks. These
checks used a stand-in executable. Live provider redraws, nested sidebar
creation and tmux capture completeness still need operational validation.

## Future work only — tool expansion

Defer expandable tools, command details, file diffs, provider history queries,
structured item storage and forwarding disclosure clicks. A collapsed row
cannot supply hidden details. A future design may associate provider records
with stable item identities and support keyboard-accessible expansion and
selection. It must preserve continuous scrolling and requires separate review.
None of that work is a dependency or acceptance criterion for this version.

## Redraw regression investigation, December 29

The original fixture still passes 1,496 checks. Open the same fixture with
`?redraw` to run three additional reproductions in Chrome with xterm 5.3.0.
The cases use synthetic data and require no session or credentials.

- Five rows above the bottom, a cursor update to live row zero leaves painted
  row five stale. Going to the bottom and back repairs it. xterm 5.3 passes
  the live dirty range to the renderer even when the viewport is offset.
  The controller sees the correct viewport and has no reason to scroll.
- After a quarter-row upward gesture, erasing the screen moves the viewport
  from 983 to zero. The fractional gesture in `081aefa` places a marker on
  the first mutable screen row. Erasure disposes that marker. The controller
  mistakes disposal for eviction even though all history is still present.
- Redrawing the same 800 lines above a fixed prompt doubles the scroll range
  from 786 to 1,572. Commit `444ead8` consumes erase-scrollback (CSI 3 J).
  The following replay appends to the retained history. In one local Chrome
  replay at 130 columns by 35 rows the range grew from 1,019 to 2,003.
  All 665 replayed rows longer than 25 trimmed characters matched earlier
  rows. The top stayed at 919. A changing thumb alone cannot establish
  that the top row moved. A repaint cannot remove those duplicates.

### Corrections and verification

1. On write completion, refresh the part of the live screen visible below
   retained history. A reader wholly in history needs no repaint.
2. Anchor a fractional departure from the tail one row past the last retained
   marker. Screen erasure leaves that marker intact. A whole-row gesture
   replaces it with the ordinary top-row marker.
3. In continuous Codex panes, recognize the synchronized clear and redraw
   sequence observed in recorded sessions. After prior writes commit, compare
   the end of retained history with the scrolling region above the prompt.
   Ignore styling, link escapes and whitespace for comparison. Require a
   unique match of up to eight nonblank rows with at least three distinct
   rows. Keep the original bytes for the new rows and prompt. A row spanning
   the match boundary stays intact to avoid losing new text.

Only a recognized redraw is assembled across writes. Pass through incomplete
frames after one second of inactivity, and pass through frames over four
million UTF-16 code units (4 × 1,024 × 1,024), unknown control sequences and
ambiguous matches. These cases can still show duplicate history. Ordinary
repeated output bypasses the comparison. Reset cancels pending redraws.

Both fixture modes passed in Chrome with xterm 5.3.0. The redraw checks
include a suffix replay, split control sequences, hyperlinks, repeated new
lines, changed wrapping, a full buffer and reset during a redraw. In five
recorded redraws the top row held and the scroll range grew by zero to
seven rows per redraw. The 1,019-row example stayed at 1,019. These are
local replays. Live main-pane, pop-out and tmux checks remain separate.
