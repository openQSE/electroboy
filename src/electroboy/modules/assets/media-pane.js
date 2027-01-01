(function () {
  "use strict";

  function mount({ host, controller, contextUrl, title, initialPath, project, pop }) {
    const tools = window.ElectroBoyPaneTools;
    const viewport = document.createElement("div");
    viewport.style.cssText = "position:relative;display:flex;overflow:clip;width:100%;height:100%";
    const status = document.createElement("p");
    status.style.margin = "auto";
    status.setAttribute("role", "status");
    host.replaceChildren(viewport);
    let path = "";
    let media = null;
    let scale = null;
    let picker = null;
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
    const handoff = "electroboy.media.popout";
    if (pop) actions.append(tools.actionButton("Pop", () => {
      sessionStorage.setItem(handoff, path);
      pop();
      setTimeout(() => sessionStorage.removeItem(handoff), 1000);
    }));
    const file = tools.menu("File", "pane-tool-file-menu");
    const open = tools.menuButton("Open", async () => {
      picker = window.open("", "_blank", "popup,width=980,height=720,resizable=yes");
      if (!picker) return window.alert("File browser popup blocked");
      try {
        const info = await project();
        const params = new URLSearchParams({
          mode: "file-open", selection_channel: "media",
          path: info.active_project_root || info.activation_root || ".",
        });
        picker.location.replace(contextUrl("/file-browser?" + params));
      } catch (error) {
        picker.close();
        window.alert(error.message);
      }
    });
    const close = tools.menuButton("Close", () => load(""));
    const refresh = tools.menuButton("Refresh", () => load(path));
    file.list.append(open, close, refresh);
    actions.append(file.details);
    window.addEventListener("message", (event) => {
      if (event.origin === location.origin && event.source === picker &&
          event.data?.type === "electroboy-file-browser-select" &&
          event.data.selection_channel === "media") load(event.data.path);
    });

    function center(nextScale) {
      scale = nextScale;
      offsetX = offsetY = 0;
      resize();
    }

    function ratio() {
      return scale ?? Math.min(
        viewport.clientWidth / (media.naturalWidth || media.videoWidth),
        viewport.clientHeight / (media.naturalHeight || media.videoHeight),
      );
    }

    function resize() {
      if (!media || media.parentNode !== viewport) return;
      const value = ratio();
      media.style.width = (media.naturalWidth || media.videoWidth) * value + "px";
      media.style.height = (media.naturalHeight || media.videoHeight) * value + "px";
      media.style.transform = "translate(-50%, -50%) translate(" + offsetX + "px," + offsetY + "px)";
      level.textContent = Math.round(value * 100) + "%";
      fit.setAttribute("aria-pressed", String(scale === null));
    }

    function zoom(factor, x = 0, y = 0) {
      const before = ratio();
      if (!before) return;
      scale = Math.max(0.01, Math.min(32, before * factor));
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
      if (event.code !== "Space" || event.target.isContentEditable ||
          event.target.closest?.("input, textarea, select")) return;
      space = true;
      if (viewport.matches(":hover") && event.target !== media) event.preventDefault();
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
      viewport.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, x: event.clientX - offsetX, y: event.clientY - offsetY };
      viewport.style.cursor = "grabbing";
    });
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

    function load(next) {
      endDrag();
      offsetX = offsetY = 0;
      if (media?.pause) {
        media.pause();
        media.removeAttribute("src");
        media.load();
      }
      media = null;
      scale = null;
      path = next;
      const url = new URL(location.href);
      if (path) url.searchParams.set("media_path", path);
      else url.searchParams.delete("media_path");
      history.replaceState(null, "", url);
      const name = path.split("/").pop();
      title.textContent = name || "Image/Video";
      viewport.replaceChildren(status);
      status.textContent = path ? "Loading " + name : "Choose Tools → Actions → File → Open";
      close.disabled = refresh.disabled = !path;
      level.textContent = "—";
      fit.setAttribute("aria-pressed", "false");
      for (const button of view.querySelectorAll("button")) button.disabled = true;
      if (!path) return;
      const video = /\.(mp4|webm|ogv|ogg)$/i.test(path);
      const item = document.createElement(video ? "video" : "img");
      media = item;
      item.style.cssText = "position:absolute;top:50%;left:50%;max-width:none;object-fit:contain";
      item.draggable = false;
      if (video) item.controls = true;
      else item.alt = name;
      item.addEventListener(video ? "loadedmetadata" : "load", () => {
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
      item.src = contextUrl("/api/files/media?path=" + encodeURIComponent(path));
    }

    new ResizeObserver(resize).observe(viewport);
    const popped = new URLSearchParams(location.search).get("popped") === "1";
    load(initialPath || (popped && sessionStorage.getItem(handoff)) || "");
    if (popped) sessionStorage.removeItem(handoff);
  }

  window.ElectroBoyMediaPane = { mount };
})();
