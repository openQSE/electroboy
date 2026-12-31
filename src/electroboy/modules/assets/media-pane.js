(function () {
  "use strict";

  function mount({ host, controller, contextUrl, title, initialPath, project, pop }) {
    const tools = window.ElectroBoyPaneTools;
    const viewport = document.createElement("div");
    viewport.style.cssText = "display:flex;overflow:auto;width:100%;height:100%";
    const status = document.createElement("p");
    status.style.margin = "auto";
    status.setAttribute("role", "status");
    host.replaceChildren(viewport);
    let path = "";
    let media = null;
    let scale = null;
    let picker = null;
    const view = controller.addSection("view", "View");
    const row = document.createElement("div");
    row.className = "pane-tool-zoom-row";
    const level = document.createElement("span");
    level.className = "pane-tool-zoom-level";
    const smaller = tools.actionButton("−", () => zoom(1 / 1.25), { title: "Zoom out" });
    const larger = tools.actionButton("+", () => zoom(1.25), { title: "Zoom in" });
    row.append(smaller, level, larger);
    const fit = tools.actionButton("Fit to pane", () => { scale = null; resize(); });
    const reset = tools.actionButton("Actual size", () => { scale = 1; resize(); });
    view.append(row, fit, reset);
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

    function resize() {
      const width = media?.naturalWidth || media?.videoWidth;
      const height = media?.naturalHeight || media?.videoHeight;
      if (!width || !height) return;
      const ratio = scale ?? Math.min(viewport.clientWidth / width, viewport.clientHeight / height);
      media.style.width = Math.round(width * ratio) + "px";
      media.style.height = Math.round(height * ratio) + "px";
      level.textContent = Math.round(ratio * 100) + "%";
      fit.setAttribute("aria-pressed", String(scale === null));
    }

    function zoom(factor) {
      scale = Math.max(0.01, Math.min(32, factor * media.width /
        (media.naturalWidth || media.videoWidth)));
      resize();
    }

    function load(next) {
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
      item.style.cssText = "margin:auto;flex:none;max-width:none;object-fit:contain";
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
