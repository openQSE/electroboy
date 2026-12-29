(function () {
  "use strict";

  const CURSOR_HIDE_SEQUENCE = "\x1b[?25l";
  const cursorlessTerminals = new WeakSet();
  const terminalWriteStates = new WeakMap();
  const VIEWPORT_SCROLL_KEYS = new Set([
    "ArrowDown",
    "ArrowUp",
    "End",
    "Home",
    "PageDown",
    "PageUp",
  ]);

  function writeStateFor(terminal) {
    let state = terminalWriteStates.get(terminal);
    if (!state) {
      state = {
        queue: [],
        writing: false,
        generation: 0,
        lockedViewport: null,
        viewportLockRefreshTimer: null,
        viewportInteractionEpoch: 0,
        viewportPointerActive: false,
        viewportScrollPending: false,
        trackingInstalled: false,
      };
      terminalWriteStates.set(terminal, state);
    }
    return state;
  }

  function noteViewportInteraction(terminal) {
    const state = writeStateFor(terminal);
    state.viewportInteractionEpoch += 1;
    state.viewportScrollPending = true;
    scheduleViewportLockRefresh(terminal, state);
  }

  function beginViewportPointerInteraction(terminal) {
    const state = writeStateFor(terminal);
    state.viewportPointerActive = true;
    noteViewportInteraction(terminal);
  }

  function endViewportPointerInteraction(terminal) {
    writeStateFor(terminal).viewportPointerActive = false;
  }

  function clearViewportLock(state) {
    if (!state) {
      return;
    }
    disposeViewportSnapshot(state.lockedViewport);
    state.lockedViewport = null;
  }

  function replaceViewportLock(state, snapshot) {
    if (!state) {
      disposeViewportSnapshot(snapshot);
      return null;
    }
    disposeViewportSnapshot(state.lockedViewport);
    state.lockedViewport = snapshot;
    return snapshot;
  }

  function lockedViewport(state) {
    const snapshot = state ? state.lockedViewport : null;
    if (
      snapshot &&
      snapshot.marker &&
      typeof snapshot.marker.line === "number" &&
      snapshot.marker.line < 0
    ) {
      clearViewportLock(state);
      return null;
    }
    return snapshot && !snapshot.atBottom ? snapshot : null;
  }

  function refreshViewportLock(terminal, state = writeStateFor(terminal)) {
    state.viewportScrollPending = false;
    const snapshot = viewportSnapshot(terminal, true);
    if (!snapshot) {
      clearViewportLock(state);
      return null;
    }
    if (snapshot.atBottom) {
      disposeViewportSnapshot(snapshot);
      clearViewportLock(state);
      return null;
    }
    return replaceViewportLock(state, snapshot);
  }

  function scheduleViewportLockRefresh(terminal, state) {
    if (
      !state ||
      state.viewportLockRefreshTimer !== null ||
      typeof window.setTimeout !== "function"
    ) {
      return;
    }
    state.viewportLockRefreshTimer = window.setTimeout(() => {
      state.viewportLockRefreshTimer = null;
      if (state.viewportScrollPending) {
        refreshViewportLock(terminal, state);
      }
    }, 0);
  }

  function clearViewportLockRefresh(state) {
    if (!state || state.viewportLockRefreshTimer === null) {
      return;
    }
    if (typeof window.clearTimeout === "function") {
      window.clearTimeout(state.viewportLockRefreshTimer);
    }
    state.viewportLockRefreshTimer = null;
  }

  function handleViewportScroll(terminal, state) {
    if (!state) {
      return;
    }
    if (state.viewportLockRefreshTimer !== null) {
      clearViewportLockRefresh(state);
    }
    if (
      state.viewportScrollPending ||
      !state.writing ||
      !lockedViewport(state)
    ) {
      refreshViewportLock(terminal, state);
    }
  }

  function installViewportScrollTracking(terminal, state) {
    const viewport = terminal.element &&
      typeof terminal.element.querySelector === "function"
      ? terminal.element.querySelector(".xterm-viewport")
      : null;
    if (!viewport || viewport === terminal.element) {
      return;
    }
    viewport.addEventListener(
      "scroll",
      () => handleViewportScroll(terminal, state),
      { passive: true },
    );
    viewport.addEventListener(
      "wheel",
      () => noteViewportInteraction(terminal),
      { passive: true },
    );
    viewport.addEventListener(
      "pointerdown",
      () => beginViewportPointerInteraction(terminal),
      { passive: true },
    );
    viewport.addEventListener(
      "pointermove",
      (event) => {
        if (state.viewportPointerActive || event.buttons) {
          noteViewportInteraction(terminal);
        }
      },
      { passive: true },
    );
    viewport.addEventListener(
      "pointerup",
      () => endViewportPointerInteraction(terminal),
      { passive: true },
    );
    viewport.addEventListener(
      "pointercancel",
      () => endViewportPointerInteraction(terminal),
      { passive: true },
    );
  }

  function installViewportTracking(terminal) {
    const state = writeStateFor(terminal);
    if (state.trackingInstalled) {
      return;
    }
    state.trackingInstalled = true;
    if (terminal.element) {
      terminal.element.addEventListener(
        "wheel",
        () => noteViewportInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "pointerdown",
        () => beginViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "pointermove",
        (event) => {
          if (state.viewportPointerActive || event.buttons) {
            noteViewportInteraction(terminal);
          }
        },
        { passive: true },
      );
      terminal.element.addEventListener(
        "pointerup",
        () => endViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "pointercancel",
        () => endViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "touchstart",
        () => beginViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "touchmove",
        () => noteViewportInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "touchend",
        () => endViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener(
        "touchcancel",
        () => endViewportPointerInteraction(terminal),
        { passive: true },
      );
      terminal.element.addEventListener("keydown", (event) => {
        if (VIEWPORT_SCROLL_KEYS.has(event.key)) {
          noteViewportInteraction(terminal);
        }
      });
    }
    if (typeof terminal.onScroll === "function") {
      terminal.onScroll(() => handleViewportScroll(terminal, state));
    }
    installViewportScrollTracking(terminal, state);
  }

  // Codex sometimes clears the screen and reprints a suffix of history above
  // its prompt. We consume ED 3 to retain older history, so sending that suffix
  // to xterm again would append it and could evict the reader's marker.
  function reconcileRedraw(terminal, frame) {
    const buffer = activeBuffer(terminal);
    const regions = frame.matchAll(/\x1b\[1;(\d+)r\x1b\[1;1H/g);
    const region = Array.from(regions).at(-1);
    if (!region || !buffer.baseY) return frame;
    const start = region.index + region[0].length;
    const end = frame.indexOf("\x1b[r", start);
    if (end < 0) return frame;
    const body = frame.slice(start, end);
    // Only trim line-oriented repaints. Preserve the original escape sequences
    // of the remaining rows and let xterm handle any unknown cursor operations.
    const plain = body
      .replace(/\x1b\]8;[^\x07\x1b\r\n]*(?:\x07|\x1b\\)/g, "")
      .replace(/\x1b\[[\d;:]*[mK]/g, "");
    if (plain.includes("\x1b")) return frame;
    const rows = plain.split("\r\n");
    if (rows.length <= Number(region[1])) return frame;

    // Match the retained boundary across changes in wrapping. Require several
    // distinct lines and a unique match within this synchronized redraw.
    const compact = text => text.replace(/\s/g, "");
    const tail = [];
    let trailingBlanks = 0;
    for (let i = buffer.baseY - 1; i >= 0 && tail.length < 8; i--) {
      const line = compact(buffer.getLine(i).translateToString(true));
      if (line) tail.unshift(line);
      else if (!tail.length) trailingBlanks++;
      if (buffer.baseY - i >= 64) break;
    }
    if (new Set(tail).size < 3) return frame;
    const replay = compact(plain);
    const boundary = tail.join("");
    const index = replay.indexOf(boundary);
    if (index < 0 || index !== replay.lastIndexOf(boundary)) return frame;
    let remaining = index + boundary.length;
    let offset = 0;
    for (const row of rows) {
      if (remaining > 0) {
        remaining -= compact(row).length;
        // A wider repaint may join a retained row and new text. Keep the
        // entire crossing row so xterm receives its original styling.
        if (remaining < 0) return frame.slice(0, start) + frame.slice(start + offset);
      } else if (trailingBlanks && !row.trim()) {
        trailingBlanks--;
      } else {
        return frame.slice(0, start) + frame.slice(start + offset);
      }
      const newline = body.indexOf("\r\n", offset);
      if (newline < 0) {
        return remaining ? frame : frame.slice(0, start) + "\x1b[0m" + frame.slice(end);
      }
      offset = newline + 2;
    }
    return frame;
  }

  function codexWriter(terminal, state) {
    const opening = "\x1b[?2026h\x1b[r\x1b[0m\x1b[H\x1b[2J\x1b[3J";
    const closing = "\x1b[?2026l";
    let previous = "";
    let pending = null;
    let timer;

    function clear() {
      clearTimeout(timer);
      pending = null;
      previous = "";
    }

    function send(text, done, generation = state.generation) {
      if (generation !== state.generation) return done();
      if (pending !== null) {
        clearTimeout(timer);
        const combined = pending + text;
        const end = combined.indexOf(closing);
        const restart = combined.indexOf("\x1b[?2026h");
        if (combined.length > 4 * 1024 * 1024 ||
            (restart >= 0 && (end < 0 || restart < end))) {
          clear();
          return terminal.write(combined, done);
        }
        if (end < 0) {
          pending = combined;
          // Release incomplete frames even if a session exits mid-redraw.
          timer = setTimeout(() => {
            const raw = pending;
            clear();
            write(terminal, raw);
          }, 1000);
          done();
          return;
        }
        clear();
        const split = end + closing.length;
        const redraw = reconcileRedraw(terminal, combined.slice(0, split));
        terminal.write(redraw, () => send(combined.slice(split), done, generation));
        return;
      }
      if (!text) return done();
      const input = previous + text;
      const index = input.indexOf(opening);
      if (index < 0) {
        previous = input.slice(1 - opening.length);
        return terminal.write(text, done);
      }
      const split = index + opening.length - previous.length;
      previous = "";
      // Commit any preceding output before looking up the retained boundary.
      terminal.write(text.slice(0, split), () => {
        if (generation !== state.generation) return done();
        pending = "";
        send(text.slice(split), done);
      });
    }

    return { send, clear };
  }

  // Codex runs inline. Only gestures change the reading anchor. In particular,
  // xterm's asynchronous native scroll events are never evidence of intent.
  function installContinuousViewport(terminal, state) {
    const writer = codexWriter(terminal, state);
    const root = terminal.element;
    const viewport = root.querySelector(".xterm-viewport");
    const screen = root.querySelector(".xterm-screen");
    const slider = document.createElement("input");
    slider.type = "range";
    slider.className = "agent-scrollback";
    slider.min = "0";
    slider.setAttribute("aria-label", "Terminal scrollback");
    slider.setAttribute("aria-orientation", "vertical");
    const notice = document.createElement("span");
    notice.className = "agent-scrollback-notice";
    notice.setAttribute("role", "status");
    notice.textContent = "Older output discarded";
    notice.hidden = true;
    root.classList.add("continuous-terminal");
    root.append(slider, notice);

    let anchor = null;
    let anchorOffset = 0;
    let selectionStart = null;
    let remainder = 0;
    let touchY = 0;

    function marker(row) {
      const buffer = activeBuffer(terminal);
      return terminal.registerMarker(row - buffer.baseY - buffer.cursorY);
    }

    function setAnchor(row) {
      anchor?.dispose();
      // A fractional departure can still display the first live row.
      // Screen erasure disposes its marker, so track the preceding history row.
      anchorOffset = row > 0 && row === activeBuffer(terminal).baseY ? 1 : 0;
      anchor = row === null ? null : marker(row - anchorOffset);
    }

    function sync() {
      const buffer = activeBuffer(terminal);
      if (anchor && anchor.line < 0) {
        // If only the preceding row expired, the requested row is now zero.
        notice.hidden = anchorOffset === 1;
        setAnchor(0);
      }
      if (selectionStart && selectionStart.line < 0) {
        terminal.clearSelection();
      }
      const row = Math.min(anchor ? anchor.line + anchorOffset : buffer.baseY, buffer.baseY);
      if (row !== buffer.viewportY) terminal.scrollToLine(row);
      const visible = terminal.rows / (terminal.rows + buffer.baseY);
      slider.style.setProperty("--visible-rows", (100 * visible) + "%");
      slider.max = String(buffer.baseY);
      slider.disabled = !buffer.baseY;
      slider.value = String(row);
    }

    function afterWrite() {
      sync();
      if (!anchor) return;
      // xterm 5.3 reports dirty rows relative to the live screen. When the
      // viewport straddles history and the screen, repaint the visible overlap.
      const buffer = activeBuffer(terminal);
      const first = buffer.baseY - buffer.viewportY;
      if (first > 0 && first < terminal.rows) terminal.refresh(first, terminal.rows - 1);
    }

    function move(row) {
      state.viewportInteractionEpoch += 1;
      const bottom = activeBuffer(terminal).baseY;
      setAnchor(row >= bottom ? null : Math.max(0, row));
      notice.hidden = true;
      sync();
    }

    function scroll(delta) {
      const buffer = activeBuffer(terminal);
      if (Math.sign(delta) !== Math.sign(remainder)) remainder = 0;
      remainder += delta;
      const rows = Math.trunc(remainder);
      remainder -= rows;
      if (rows) {
        move(buffer.viewportY + rows);
      } else if (delta < 0 && !anchor && buffer.baseY) {
        // A sub-row trackpad gesture already expresses intent to stop following.
        state.viewportInteractionEpoch += 1;
        setAnchor(buffer.viewportY);
      }
    }

    function rowHeight() {
      return screen.getBoundingClientRect().height / terminal.rows || 1;
    }

    root.addEventListener("wheel", (event) => {
      if (event.ctrlKey) return;
      event.preventDefault();
      event.stopPropagation();
      const scale = event.deltaMode === 1 ? 1 :
        event.deltaMode === 2 ? terminal.rows : 1 / rowHeight();
      scroll(event.deltaY * scale);
    }, { capture: true, passive: false });
    root.addEventListener("touchstart", (event) => {
      if (event.target !== slider) touchY = event.touches[0].clientY;
    }, { capture: true, passive: true });
    root.addEventListener("touchmove", (event) => {
      if (event.target === slider || event.touches.length !== 1) return;
      event.preventDefault();
      event.stopPropagation();
      const y = event.touches[0].clientY;
      scroll((touchY - y) / rowHeight());
      touchY = y;
    }, { capture: true, passive: false });
    root.addEventListener("keydown", (event) => {
      if (!VIEWPORT_SCROLL_KEYS.has(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      const { viewportY, baseY } = activeBuffer(terminal);
      const targets = {
        ArrowUp: viewportY - 1, ArrowDown: viewportY + 1,
        PageUp: viewportY - terminal.rows, PageDown: viewportY + terminal.rows,
        Home: 0, End: baseY,
      };
      remainder = 0;
      move(targets[event.key]);
    }, true);
    // xterm otherwise handles the thumb press as a selection drag.
    slider.addEventListener("mousedown", event => event.stopPropagation());
    slider.addEventListener("input", () => {
      remainder = 0;
      move(slider.valueAsNumber);
    });
    // Native scrollTop can lag the buffer by a frame, especially during trim.
    viewport.addEventListener("scroll", event => event.stopImmediatePropagation(), true);
    terminal.onSelectionChange(() => {
      selectionStart?.dispose();
      const start = terminal.getSelectionPosition()?.start;
      selectionStart = start ? marker(start.y) : null;
    });

    // A continuation row can disappear when columns widen. Anchor the logical
    // line and count cells so reflow preserves both the reader and selection.
    function wrappedWidth(row) {
      const buffer = activeBuffer(terminal);
      const last = buffer.getLine(row)?.getCell(terminal.cols - 1);
      const padded = last?.getWidth() === 1 && !last.getCode() &&
        buffer.getLine(row + 1)?.getCell(0)?.getWidth() === 2;
      return terminal.cols - (padded ? 1 : 0);
    }

    function position(y, x = 0) {
      const buffer = activeBuffer(terminal);
      while (y > 0 && buffer.getLine(y)?.isWrapped) {
        x += wrappedWidth(--y);
      }
      const line = marker(y);
      return {
        dispose: () => line.dispose(),
        resolve() {
          if (line.line < 0) return null;
          let row = line.line;
          let column = x;
          while (buffer.getLine(row + 1)?.isWrapped) {
            const width = wrappedWidth(row);
            if (column < width) break;
            column -= width;
            row++;
          }
          return { row, column: Math.min(column, terminal.cols) };
        },
      };
    }

    function fit(addon) {
      const epoch = state.viewportInteractionEpoch;
      const cols = terminal.cols;
      const top = anchor && anchor.line >= 0 ? position(anchor.line + anchorOffset) : null;
      const selection = terminal.getSelectionPosition();
      const start = selection && position(selection.start.y, selection.start.x);
      const end = selection && position(selection.end.y, selection.end.x);
      try {
        addon.fit();
        if (epoch === state.viewportInteractionEpoch && cols !== terminal.cols) {
          const target = top?.resolve();
          if (target) setAnchor(target.row);
          if (selection) {
            const from = start.resolve();
            const to = end.resolve();
            if (from && to) {
              const length = (to.row - from.row) * terminal.cols + to.column - from.column;
              terminal.select(from.column, from.row, length);
            } else {
              terminal.clearSelection();
            }
          }
        }
        sync();
      } finally {
        top?.dispose();
        start?.dispose();
        end?.dispose();
      }
    }

    sync();
    return {
      sync, fit, afterWrite, send: writer.send,
      reading: () => Boolean(anchor),
      follow() {
        remainder = 0;
        move(activeBuffer(terminal).baseY);
      },
      clear() {
        writer.clear();
        setAnchor(null);
        selectionStart?.dispose();
        selectionStart = null;
        remainder = 0;
        notice.hidden = true;
      },
    };
  }

  function activeBuffer(terminal) {
    return terminal && terminal.buffer ? terminal.buffer.active : null;
  }

  function disposeViewportSnapshot(snapshot) {
    if (!snapshot || !snapshot.marker) {
      return;
    }
    snapshot.marker.dispose();
  }

  function liveTailVisible(terminal, buffer) {
    const rows = Number(terminal.rows || 0);
    if (rows <= 0) {
      return buffer.viewportY >= buffer.baseY;
    }
    const cursorLine = buffer.baseY + buffer.cursorY;
    return cursorLine >= buffer.viewportY && cursorLine < buffer.viewportY + rows;
  }

  function viewportSnapshot(terminal, preserveViewportLine = false) {
    const buffer = activeBuffer(terminal);
    if (!buffer) {
      return null;
    }
    const baseY = buffer.baseY;
    const viewportY = buffer.viewportY;
    const atBottom = viewportY >= baseY;
    const tailVisible =
      !preserveViewportLine && liveTailVisible(terminal, buffer);
    let marker = null;
    if (
      !atBottom &&
      !tailVisible &&
      typeof terminal.registerMarker === "function"
    ) {
      marker = terminal.registerMarker(viewportY - (baseY + buffer.cursorY));
    }
    return {
      atBottom,
      distanceFromBottom: Math.max(0, baseY - viewportY),
      marker,
      tailVisible,
    };
  }

  function scrollToViewportSnapshot(terminal, snapshot) {
    if (!snapshot) {
      return;
    }
    const buffer = activeBuffer(terminal);
    if (!buffer) {
      return;
    }
    if (snapshot.atBottom) {
      terminal.scrollToBottom();
    } else if (snapshot.tailVisible) {
      // Keep the same distance from the bottom so every new row pushes the
      // complete visible viewport upward while the live tail remains visible.
      terminal.scrollToLine(
        Math.max(0, buffer.baseY - snapshot.distanceFromBottom),
      );
    } else if (snapshot.marker && snapshot.marker.line >= 0) {
      terminal.scrollToLine(snapshot.marker.line);
    } else {
      terminal.scrollToLine(
        Math.max(0, buffer.baseY - snapshot.distanceFromBottom),
      );
    }
  }

  function restoreViewport(terminal, snapshot) {
    try {
      scrollToViewportSnapshot(terminal, snapshot);
    } finally {
      disposeViewportSnapshot(snapshot);
    }
  }

  function restoreLockedViewport(terminal, state) {
    const snapshot = lockedViewport(state);
    if (!snapshot) {
      return false;
    }
    scrollToViewportSnapshot(terminal, snapshot);
    return true;
  }

  function flushWriteQueue(terminal, state) {
    if (!state || state.writing) {
      return;
    }
    const item = state.queue.shift();
    if (!item) {
      return;
    }
    state.writing = true;
    const snapshot = state.controller ? null : viewportSnapshot(terminal);
    const interactionEpoch = state.viewportInteractionEpoch;
    let completed = false;
    const complete = () => {
      if (completed) {
        return;
      }
      completed = true;
      state.writing = false;
      if (state.controller) {
        if (item.generation === state.generation) state.controller.afterWrite();
      } else if (
        item.generation === state.generation &&
        restoreLockedViewport(terminal, state)
      ) {
        disposeViewportSnapshot(snapshot);
      } else if (
        item.generation === state.generation &&
        interactionEpoch === state.viewportInteractionEpoch
      ) {
        restoreViewport(terminal, snapshot);
      } else {
        if (state.viewportScrollPending) {
          refreshViewportLock(terminal, state);
          restoreLockedViewport(terminal, state);
        }
        disposeViewportSnapshot(snapshot);
      }
      if (
        item.generation === state.generation &&
        typeof item.callback === "function"
      ) {
        item.callback();
      }
      flushWriteQueue(terminal, state);
    };
    try {
      if (state.controller) state.controller.send(item.text, complete);
      else terminal.write(item.text, complete);
    } catch (error) {
      complete();
      throw error;
    }
  }

  function write(terminal, text, callback = null) {
    if (!terminal || typeof terminal.write !== "function") {
      return false;
    }
    const output = String(text ?? "");
    if (!output) {
      if (typeof callback === "function") {
        callback();
      }
      return true;
    }
    const state = writeStateFor(terminal);
    state.queue.push({
      text: output,
      callback,
      generation: state.generation,
    });
    flushWriteQueue(terminal, state);
    return true;
  }

  function clearWrites(terminal) {
    const state = terminalWriteStates.get(terminal);
    if (!state) {
      return;
    }
    state.queue = [];
    state.generation += 1;
    state.controller?.clear();
    state.viewportPointerActive = false;
    state.viewportScrollPending = false;
    clearViewportLockRefresh(state);
    clearViewportLock(state);
  }

  function followOutput(terminal) {
    if (!terminal) {
      return false;
    }
    const state = writeStateFor(terminal);
    if (state.controller) {
      state.controller.follow();
      return true;
    }
    state.viewportInteractionEpoch += 1;
    state.viewportPointerActive = false;
    state.viewportScrollPending = false;
    clearViewportLockRefresh(state);
    clearViewportLock(state);
    if (typeof terminal.scrollToBottom === "function") {
      terminal.scrollToBottom();
    }
    return true;
  }

  function viewportLocked(terminal) {
    const state = terminalWriteStates.get(terminal);
    return state?.controller ? state.controller.reading() : Boolean(lockedViewport(state));
  }

  function legacyCopy(text) {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.append(textarea);
    textarea.select();
    try {
      document.execCommand("copy");
    } finally {
      textarea.remove();
    }
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).catch(() => legacyCopy(text));
    }
    legacyCopy(text);
    return Promise.resolve();
  }

  function isCopySelectionEvent(terminal, event) {
    return event.type === "keydown"
      && (event.ctrlKey || event.metaKey)
      && !event.altKey
      && String(event.key).toLowerCase() === "c"
      && terminal.hasSelection();
  }

  function hideCursor(terminal) {
    if (!terminal || typeof terminal.write !== "function") {
      return false;
    }
    terminal.write(CURSOR_HIDE_SEQUENCE);
    return true;
  }

  function configureViewport(terminal, continuous = false) {
    // A stream can deliver output before the session list identifies its provider.
    const state = writeStateFor(terminal);
    if (continuous === null || state.controller || state.trackingInstalled) return;
    if (continuous) {
      state.controller = installContinuousViewport(terminal, state);
    } else {
      installViewportTracking(terminal);
    }
  }

  function install(terminal, options = {}) {
    window.ElectroBoyTheme?.bindTerminal(terminal);
    if (!terminal) {
      return;
    }
    if (typeof terminal.attachCustomKeyEventHandler === "function") {
      terminal.attachCustomKeyEventHandler((event) => {
        if (!isCopySelectionEvent(terminal, event)) {
          return true;
        }
        event.preventDefault();
        event.stopPropagation();
        void copyText(terminal.getSelection());
        return false;
      });
    }
    if (
      terminal.parser &&
      typeof terminal.parser.registerCsiHandler === "function"
    ) {
      terminal.parser.registerCsiHandler(
        { final: "J" },
        (params) => params.length > 0 && params[0] === 3,
      );
      if (options.hideCursor === true) {
        // DECTCEM enables the terminal cursor. Output-only panes keep it hidden.
        terminal.parser.registerCsiHandler(
          { prefix: "?", final: "h" },
          (params) => params.length === 1 && params[0] === 25,
        );
      }
    }
    configureViewport(terminal, options.continuous);
    if (options.hideCursor === true) {
      cursorlessTerminals.add(terminal);
      hideCursor(terminal);
    }
  }

  function fit(terminal, fitAddon) {
    if (!terminal || !fitAddon) {
      return false;
    }
    const controller = terminalWriteStates.get(terminal)?.controller;
    if (controller) {
      controller.fit(fitAddon);
      return true;
    }
    const snapshot = viewportSnapshot(terminal);
    try {
      fitAddon.fit();
    } catch (error) {
      disposeViewportSnapshot(snapshot);
      throw error;
    }
    const state = writeStateFor(terminal);
    if (restoreLockedViewport(terminal, state)) {
      disposeViewportSnapshot(snapshot);
    } else {
      restoreViewport(terminal, snapshot);
    }
    return true;
  }

  function reset(terminal) {
    if (!terminal) {
      return false;
    }
    clearWrites(terminal);
    let didReset = false;
    if (typeof terminal.reset === "function") {
      terminal.reset();
      didReset = true;
    }
    if (typeof terminal.clear === "function") {
      terminal.clear();
      terminalWriteStates.get(terminal)?.controller?.sync();
      if (cursorlessTerminals.has(terminal)) {
        hideCursor(terminal);
      }
      return true;
    }
    if (cursorlessTerminals.has(terminal)) {
      hideCursor(terminal);
    }
    return didReset;
  }

  window.ElectroBoyTerminalBehavior = {
    clearWrites,
    configureViewport,
    fit,
    followOutput,
    install,
    reset,
    viewportLocked,
    write,
  };
})();
