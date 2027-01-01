(function () {
  "use strict";

  const supported = /\.(svg|png|jpe?g|gif|webp|avif|mp4|webm|ogv|ogg)$/i;

  async function folderMedia(directory, contextUrl) {
    const files = new Set();
    let offset = 0;
    do {
      const params = new URLSearchParams({ mode: "file", path: directory, offset });
      const response = await fetch(contextUrl("/api/files/browse?" + params), { cache: "no-store" });
      const page = await response.json();
      if (!response.ok) throw new Error(page.error || "Cannot read folder");
      for (const entry of page.entries) {
        if (entry.type === "file" && supported.test(entry.path)) files.add(entry.path);
      }
      if (page.next_offset != null && page.next_offset <= offset) {
        throw new Error("Folder listing did not advance. Try opening the folder again.");
      }
      offset = page.next_offset;
    } while (offset != null);
    if (!files.size) throw new Error("No supported images or videos in " + directory);
    return files;
  }

  function mount({ host, controller, contextUrl, title, initialPath, project, pop }) {
    const tools = window.ElectroBoyPaneTools;
    const viewport = document.createElement("div");
    viewport.style.cssText = "position:relative;display:flex;overflow:clip;width:100%;height:100%";
    const status = document.createElement("p");
    status.style.margin = "auto";
    status.setAttribute("role", "status");
    host.classList.add("media-canvas");
    const previous = navigationButton("Previous", "ArrowLeft", -1);
    const nextButton = navigationButton("Next", "ArrowRight", 1);
    host.replaceChildren(viewport, previous, nextButton);
    let path = "";
    let media = null;
    let scale = null;
    const paths = [];
    let gridMode = false;
    let gridState = null;
    const positions = new Map();
    const players = new Set();
    let playing = null;
    let previews = null;
    const single = tools.actionButton("Single", () => load(path), { icon: false });
    const gridButton = tools.actionButton("Grid", () => load(path, true), { icon: false });
    const selector = document.createElement("select");
    selector.setAttribute("aria-label", "Open media");
    selector.addEventListener("change", () => load(selector.value));
    title.classList.add("media-header");
    title.replaceChildren(selector, single, gridButton);

    function navigate(step) {
      const index = paths.indexOf(path);
      load(paths[(index + step + paths.length) % paths.length]);
    }

    function navigationButton(label, key, step) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "media-chevron";
      button.title = label + " file (" + (step < 0 ? "←" : "→") + ")";
      button.setAttribute("aria-label", label + " file");
      button.setAttribute("aria-keyshortcuts", key);
      button.addEventListener("click", () => navigate(step));
      return button;
    }

    function updateSelector() {
      const counts = new Map();
      for (const file of paths) {
        const name = file.split("/").pop();
        counts.set(name, (counts.get(name) || 0) + 1);
      }
      selector.replaceChildren();
      if (!paths.length) selector.add(new Option("Image/Video", ""));
      for (const file of paths) {
        const name = file.split("/").pop();
        selector.add(new Option(counts.get(name) > 1 ? file : name, file));
      }
      selector.disabled = !paths.length;
    }

    let offsetX = 0;
    let offsetY = 0;
    let drag = null;
    let space = false;
    const view = controller.addSection("view", "View");
    const row = document.createElement("div");
    row.className = "pane-tool-zoom-row";
    const level = document.createElement("span");
    level.className = "pane-tool-zoom-level";
    const smaller = tools.actionButton("−", () => zoom(1 / 1.25), { title: "Zoom out" });
    const larger = tools.actionButton("+", () => zoom(1.25), { title: "Zoom in" });
    row.append(smaller, level, larger);
    const fit = tools.actionButton("Fit to pane", () => center(null));
    const reset = tools.actionButton("Actual size", () => center(1));
    const hint = document.createElement("div");
    hint.className = "pane-tool-status";
    hint.textContent = "Scroll to zoom. Middle-drag or hold Space and left-drag to pan.";
    view.append(row, fit, reset, hint);
    const actions = controller.addSection("actions", "Actions");
    const params = new URLSearchParams(location.search);
    const source = params.get("media_source") || params.get("pane_instance_id");
    const handoff = "electroboy.media.popout." + source;

    function rememberPlayback() {
      for (const player of players) {
        if (player.readyState >= 1) positions.set(player.dataset.path, player.currentTime);
      }
    }

    if (pop) actions.append(tools.actionButton("Pop", () => {
      rememberPlayback();
      try {
        sessionStorage.setItem(handoff, JSON.stringify({
          paths, path, gridMode, gridState, positions: [...positions],
        }));
      } catch (error) {
        window.alert("Cannot transfer open media: " + error.message);
        return;
      }
      pop();
      setTimeout(() => sessionStorage.removeItem(handoff), 1000);
    }));
    async function pickerRoot() {
      const data = await project();
      return data.active_project_root || data.activation_root;
    }

    async function choose(folder) {
      const picker = window.ElectroBoyFilePicker;
      open.disabled = openFolder.disabled = true;
      try {
        const pick = folder ? picker.pickFolder : picker.pickFile;
        const selected = await pick({ projectRoot: pickerRoot, contextUrl });
        if (!selected) return;
        if (!folder) {
          if (!supported.test(selected)) throw new Error("Unsupported media file: " + selected);
          load(selected);
          return;
        }
        const files = await folderMedia(selected, contextUrl);
        for (const existing of paths) files.delete(existing);
        if (files.size) {
          for (const file of files) paths.push(file);
          updateSelector();
          gridState = null;
        }
        load(path || paths[0], true);
      } catch (error) {
        window.alert(error.message);
      } finally {
        open.disabled = openFolder.disabled = false;
      }
    }

    const file = tools.menu("File", "pane-tool-file-menu");
    const open = tools.menuButton("Open", () => choose(false));
    const openFolder = tools.menuButton("Open Folder", () => choose(true));
    const close = tools.menuButton("Close", () => {
      const removed = path;
      const index = paths.indexOf(removed);
      paths.splice(index, 1);
      if (gridState && paths.length < gridState.columns) gridState = null;
      updateSelector();
      load(paths[index] || paths.at(-1) || "", gridMode);
      positions.delete(removed);
    });
    const refresh = tools.menuButton("Refresh", () => load(path, gridMode));
    file.list.append(open, openFolder, close, refresh);
    actions.append(file.details);

    function center(nextScale) {
      scale = nextScale;
      offsetX = offsetY = 0;
      resize();
    }

    function ratio() {
      if (scale !== null) return scale;
      if (gridMode) return Math.min(
        viewport.clientWidth / media.offsetWidth,
        viewport.clientHeight / media.offsetHeight,
      );
      return Math.min(
        viewport.clientWidth / (media.naturalWidth || media.videoWidth),
        viewport.clientHeight / (media.naturalHeight || media.videoHeight),
      );
    }

    function resize() {
      if (!media || media.parentNode !== viewport) return;
      const value = ratio();
      const translate = "translate(-50%, -50%) translate(" + offsetX + "px," + offsetY + "px)";
      if (gridMode) {
        media.style.transform = translate + " scale(" + value + ")";
        gridState = { scale, offsetX, offsetY, columns: Number(media.dataset.columns) };
      } else {
        media.style.width = (media.naturalWidth || media.videoWidth) * value + "px";
        media.style.height = (media.naturalHeight || media.videoHeight) * value + "px";
        media.style.transform = translate;
      }
      level.textContent = (value < 0.01 ? (value * 100).toFixed(2) : Math.round(value * 100)) + "%";
      fit.setAttribute("aria-pressed", String(scale === null));
    }

    function zoom(factor, x = 0, y = 0) {
      const before = ratio();
      if (!before) return;
      scale = Math.max(gridMode ? 0.00001 : 0.01, Math.min(32, before * factor));
      // Keep the anchor fixed as its distance from the media center scales.
      offsetX = x - (x - offsetX) * scale / before;
      offsetY = y - (y - offsetY) * scale / before;
      resize();
    }

    viewport.addEventListener("wheel", (event) => {
      if (!event.deltaY || media?.parentNode !== viewport) return;
      event.preventDefault();
      if (drag) return;
      const bounds = viewport.getBoundingClientRect();
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? bounds.height : 1;
      zoom(Math.exp(-event.deltaY * unit * 0.0015),
        event.clientX - bounds.left - bounds.width / 2,
        event.clientY - bounds.top - bounds.height / 2);
    }, { passive: false });

    function endDrag() {
      if (!drag) return;
      const id = drag.id;
      drag = null;
      if (viewport.hasPointerCapture(id)) viewport.releasePointerCapture(id);
      viewport.style.cursor = "";
    }

    window.addEventListener("keydown", (event) => {
      if (event.defaultPrevented || event.target.isContentEditable ||
          event.target.closest?.("input, textarea, select")) return;
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        if (gridMode || paths.length < 2 || drag || event.altKey || event.ctrlKey ||
            event.metaKey || event.shiftKey || event.target.closest?.(
              'video, [role="slider"], [role="listbox"], [role="menu"], dialog'
            )) return;
        event.preventDefault();
        navigate(event.key === "ArrowLeft" ? -1 : 1);
        return;
      }
      if (event.code !== "Space") return;
      space = true;
      if (viewport.matches(":hover") && !event.target.closest?.("video, button")) {
        event.preventDefault();
      }
    });
    window.addEventListener("keyup", (event) => {
      if (event.code === "Space") space = false;
    });
    window.addEventListener("blur", () => {
      space = false;
      endDrag();
    });
    viewport.addEventListener("pointerdown", (event) => {
      if (media?.parentNode !== viewport || drag ||
          !(event.button === 1 || (event.button === 0 && space))) return;
      event.preventDefault();
      event.stopPropagation();
      if (space && document.activeElement?.matches("button")) document.activeElement.blur();
      viewport.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, x: event.clientX - offsetX, y: event.clientY - offsetY };
      viewport.style.cursor = "grabbing";
    }, { capture: true });
    viewport.addEventListener("pointermove", (event) => {
      if (event.pointerId !== drag?.id) return;
      scale = ratio();
      offsetX = event.clientX - drag.x;
      offsetY = event.clientY - drag.y;
      resize();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      viewport.addEventListener(type, (event) => {
        if (event.pointerId === drag?.id) endDrag();
      });
    }
    viewport.addEventListener("auxclick", (event) => {
      if (event.button === 1) event.preventDefault();
    });

    function releaseMedia() {
      endDrag();
      previews?.disconnect();
      previews = null;
      rememberPlayback();
      for (const video of players) {
        video.pause();
        video.removeAttribute("src");
        video.load();
      }
      players.clear();
      playing = null;
      media = null;
      viewport.replaceChildren(status);
    }

    function makeItem(file) {
      const video = /\.(mp4|webm|ogv|ogg)$/i.test(file);
      const item = document.createElement(video ? "video" : "img");
      item.dataset.path = file;
      item.draggable = false;
      if (video) {
        players.add(item);
        item.controls = true;
        item.preload = "metadata";
        // Native controls can consume Space after a pointer click. Return
        // mouse focus to the grid while preserving keyboard focus on Tab.
        if (gridMode) item.addEventListener("focusin", () => {
          if (!item.matches(":focus-visible") && !document.fullscreenElement) item.blur();
        });
        item.setAttribute("aria-label", file.split("/").pop());
        item.addEventListener("play", () => {
          if (!players.has(item)) return;
          if (playing !== item) playing?.pause();
          playing = item;
        });
        item.addEventListener("loadedmetadata", () => {
          const time = positions.get(file);
          if (time && time < item.duration) item.currentTime = time;
        });
      } else {
        item.alt = file.split("/").pop();
      }
      return item;
    }

    function setSource(item) {
      item.src = contextUrl("/api/files/media?path=" + encodeURIComponent(item.dataset.path));
    }

    function showGrid() {
      const grid = document.createElement("div");
      grid.className = "media-grid";
      const columns = gridState?.columns ||
        Math.max(1, Math.min(paths.length, Math.floor(viewport.clientWidth / 332)));
      grid.dataset.columns = columns;
      grid.setAttribute("role", "group");
      grid.setAttribute("aria-label", "Open images and videos");
      grid.style.cssText = "position:absolute;top:50%;left:50%";
      grid.addEventListener("focusin", event => {
        if (!event.target.matches(":focus-visible")) return;
        const tile = event.target.closest(".media-tile").getBoundingClientRect();
        const bounds = viewport.getBoundingClientRect();
        if (tile.left < bounds.left || tile.right > bounds.right) {
          offsetX += (bounds.left + bounds.right - tile.left - tile.right) / 2;
        }
        if (tile.top < bounds.top || tile.bottom > bounds.bottom) {
          offsetY += (bounds.top + bounds.bottom - tile.top - tile.bottom) / 2;
        }
        resize();
      });
      grid.style.gridTemplateColumns = "repeat(" + columns + ", 320px)";
      previews = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (media !== grid || !entry.isIntersecting) continue;
          previews.unobserve(entry.target);
          setSource(entry.target);
        }
      }, { root: viewport, rootMargin: "240px" });
      for (const file of paths) {
        const item = makeItem(file);
        const tile = document.createElement("div");
        tile.className = "media-tile";
        tile.title = file;
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = file.split("/").pop();
        button.addEventListener("click", () => load(file));
        if (item.controls) {
          tile.append(item);
        } else {
          item.alt = "";
          button.prepend(item);
        }
        tile.append(button);
        if (file === path) tile.classList.add("current");
        item.addEventListener("error", () => {
          if (media === grid) button.textContent = "Cannot display " + file.split("/").pop();
        });
        grid.append(tile);
        previews.observe(item);
      }
      media = grid;
      viewport.replaceChildren(grid);
      if (gridState) {
        ({ scale, offsetX, offsetY } = gridState);
      } else {
        scale = Math.min(1, viewport.clientWidth / grid.offsetWidth) || 1;
        offsetY = Math.max(0, (grid.offsetHeight * scale - viewport.clientHeight) / 2);
      }
      for (const button of view.querySelectorAll("button")) button.disabled = false;
      resize();
    }

    function load(next, asGrid = false) {
      releaseMedia();
      gridMode = Boolean(next && asGrid);
      offsetX = offsetY = 0;
      scale = null;
      path = next;
      const url = new URL(location.href);
      if (path) url.searchParams.set("media_path", path);
      else url.searchParams.delete("media_path");
      history.replaceState(null, "", url);
      const name = path.split("/").pop();
      if (path && !paths.includes(path)) {
        paths.push(path);
        gridState = null;
        updateSelector();
      }
      previous.hidden = nextButton.hidden = gridMode || paths.length < 2;
      selector.value = path;
      selector.title = path || "Open media";
      single.setAttribute("aria-pressed", String(!gridMode));
      gridButton.setAttribute("aria-pressed", String(gridMode));
      single.disabled = !gridMode;
      gridButton.disabled = !path || gridMode;
      status.textContent = path ? "Loading " + name : "Choose Tools → Actions → File → Open";
      close.disabled = refresh.disabled = !path;
      level.textContent = "—";
      fit.setAttribute("aria-pressed", "false");
      for (const button of view.querySelectorAll("button")) button.disabled = true;
      if (!path) return;
      if (gridMode) return showGrid();
      const item = makeItem(path);
      media = item;
      item.style.cssText = "position:absolute;top:50%;left:50%;max-width:none;object-fit:contain";
      item.addEventListener(item.controls ? "loadedmetadata" : "load", () => {
        if (media !== item) return;
        viewport.replaceChildren(item);
        for (const button of view.querySelectorAll("button")) button.disabled = false;
        resize();
      });
      item.onerror = () => {
        if (media !== item) return;
        viewport.replaceChildren(status);
        status.textContent = "Cannot display " + name + ". Check the project path and browser format support.";
        for (const button of view.querySelectorAll("button")) button.disabled = true;
      };
      setSource(item);
    }

    new ResizeObserver(resize).observe(viewport);
    let saved = null;
    if (!initialPath && params.get("popped") === "1" && params.has("media_source")) {
      try {
        saved = JSON.parse(sessionStorage.getItem(handoff));
        sessionStorage.removeItem(handoff);
      } catch {
        // Opening an empty pane remains possible when storage is unavailable.
      }
    }
    if (saved) {
      for (const file of saved.paths) paths.push(file);
      for (const [file, time] of saved.positions) positions.set(file, time);
      gridState = saved.gridState;
    }
    updateSelector();
    load(initialPath || saved?.path || "", saved?.gridMode);
  }

  window.ElectroBoyMediaPane = { mount };
})();
