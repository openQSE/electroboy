(function () {
  "use strict";

  const ICONS = Object.freeze({
    "file-plus": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><path d="M14 2v6h6"></path><path d="M12 12v6"></path><path d="M9 15h6"></path>',
    "folder-open": '<path d="M3 7h7l2 2h9l-2 9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path><path d="M3 7v11"></path>',
    save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path><path d="M17 21v-8H7v8"></path><path d="M7 3v5h8"></path>',
    "save-as": '<path d="M12 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v4"></path><path d="M7 3v5h8"></path><path d="M7 21v-8h8v2"></path><path d="m16 19 4-4 2 2-4 4-3 1z"></path>',
    undo: '<path d="M9 7 4 12l5 5"></path><path d="M20 17a8 8 0 0 0-8-8H4"></path>',
    redo: '<path d="m15 7 5 5-5 5"></path><path d="M4 17a8 8 0 0 1 8-8h8"></path>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"></rect><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"></path>',
    paste: '<path d="M9 5h6"></path><path d="M9 3h6a2 2 0 0 1 2 2v2H7V5a2 2 0 0 1 2-2z"></path><path d="M7 5H5a2 2 0 0 0-2 2v13h18V7a2 2 0 0 0-2-2h-2"></path>',
    "arrow-left": '<path d="m15 18-6-6 6-6"></path>',
    "arrow-right": '<path d="m9 18 6-6-6-6"></path>',
    "node-root": '<circle cx="12" cy="12" r="7"></circle><path d="M12 9v6"></path><path d="M9 12h6"></path>',
    "node-child": '<circle cx="6" cy="6" r="2"></circle><circle cx="18" cy="18" r="2"></circle><path d="M6 8v4a6 6 0 0 0 6 6h4"></path><path d="M16 12h4"></path><path d="M18 10v4"></path>',
    "node-sibling": '<circle cx="6" cy="7" r="2"></circle><circle cx="18" cy="7" r="2"></circle><path d="M8 7h8"></path><path d="M12 7v10"></path><path d="M9 14v6"></path><path d="M6 17h6"></path>',
    edit: '<path d="M12 20h9"></path><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"></path>',
    delete: '<path d="M3 6h18"></path><path d="M8 6V4h8v2"></path><path d="m19 6-1 14H6L5 6"></path><path d="M10 11v5"></path><path d="M14 11v5"></path>',
    "file-link": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><path d="M14 2v6h6"></path><path d="m10 13-1 1a2 2 0 0 0 3 3l1-1"></path><path d="m14 12 1-1a2 2 0 0 1 3 3l-1 1"></path><path d="m11 15 4-2"></path>',
    web: '<circle cx="12" cy="12" r="9"></circle><path d="M3 12h18"></path><path d="M12 3a15 15 0 0 1 0 18"></path><path d="M12 3a15 15 0 0 0 0 18"></path>',
    unlink: '<path d="m8 8-1-1a4 4 0 0 0-6 6l3 3a4 4 0 0 0 6 0l1-1"></path><path d="m16 16 1 1a4 4 0 0 0 6-6l-3-3a4 4 0 0 0-6 0l-1 1"></path><path d="m2 2 20 20"></path>',
    compact: '<path d="m8 3 4 4 4-4"></path><path d="M12 7V1"></path><path d="m8 21 4-4 4 4"></path><path d="M12 17v6"></path>',
    expanded: '<path d="m8 7 4-4 4 4"></path><path d="M12 3v6"></path><path d="m8 17 4 4 4-4"></path><path d="M12 21v-6"></path>',
    "zoom-out": '<circle cx="10.5" cy="10.5" r="7.5"></circle><path d="m16 16 5 5"></path><path d="M7.5 10.5h6"></path>',
    "zoom-in": '<circle cx="10.5" cy="10.5" r="7.5"></circle><path d="m16 16 5 5"></path><path d="M7.5 10.5h6"></path><path d="M10.5 7.5v6"></path>',
    fit: '<path d="M8 3H3v5"></path><path d="M16 3h5v5"></path><path d="M8 21H3v-5"></path><path d="M16 21h5v-5"></path>',
    focus: '<circle cx="12" cy="12" r="3"></circle><path d="M12 2v3"></path><path d="M12 19v3"></path><path d="M2 12h3"></path><path d="M19 12h3"></path>',
    collapse: '<path d="m7 3 5 5 5-5"></path><path d="m7 21 5-5 5 5"></path>',
    tidy: '<path d="M4 6h16"></path><path d="M7 12h10"></path><path d="M10 18h4"></path>',
    minus: '<path d="M5 12h14"></path>',
    plus: '<path d="M12 5v14"></path><path d="M5 12h14"></path>',
    bold: '<path d="M7 4h6a4 4 0 0 1 0 8H7z"></path><path d="M7 12h7a4 4 0 0 1 0 8H7z"></path><path d="M7 4v16"></path>',
    italic: '<path d="M10 4h8"></path><path d="M6 20h8"></path><path d="M14 4 10 20"></path>',
    underline: '<path d="M6 4v6a6 6 0 0 0 12 0V4"></path><path d="M4 21h16"></path>',
    "align-left": '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"></path>',
    "align-center": '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"></path>',
    "align-right": '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"></path>',
  });

  function iconSvg(name) {
    return `<svg class="mind-map-tool-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  }

  function button(label, action, post, options = {}) {
    const control = document.createElement("button");
    control.type = "button";
    control.title = options.title || label;
    control.dataset.mindMapAction = action;
    if (options.iconOnly) {
      control.classList.add("mind-map-tool-icon-only");
      control.setAttribute("aria-label", options.title || label);
    }
    if (options.icon) {
      const icon = document.createElement("span");
      icon.className = "mind-map-tool-icon-wrap";
      icon.innerHTML = iconSvg(options.icon);
      control.append(icon);
    }
    if (!options.iconOnly) {
      const text = document.createElement("span");
      text.className = "mind-map-tool-label";
      text.textContent = label;
      control.append(text);
    }
    control.addEventListener("click", () => post(action));
    return control;
  }

  function group(body, entries, post) {
    const wrapper = document.createElement("div");
    wrapper.className = "mind-map-tool-button-group";
    entries.forEach(([label, action, title, icon]) => {
      wrapper.append(button(label, action, post, { title, icon }));
    });
    body.append(wrapper);
  }

  function section(controller, id, label) {
    return controller.addSection(id, label, { open: false });
  }

  function fontSizeGroup(body, post) {
    const wrapper = document.createElement("div");
    wrapper.className = "mind-map-tool-font-row";
    const decrease = button("Decrease font size", "font-size-decrease", post, {
      icon: "minus",
      iconOnly: true,
    });
    const input = document.createElement("input");
    input.type = "number";
    input.min = "0.1";
    input.step = "1";
    input.value = "16";
    input.className = "mind-map-tool-font-size";
    input.setAttribute("aria-label", "Selected node font size in pixels");
    input.title = "Selected node font size in pixels";
    const increase = button("Increase font size", "font-size-increase", post, {
      icon: "plus",
      iconOnly: true,
    });
    function submit() {
      const fontSize = Number(input.value);
      if (!Number.isFinite(fontSize) || fontSize <= 0) return;
      post("font-size-set", { fontSize });
    }
    input.addEventListener("change", submit);
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      submit();
      input.blur();
    });
    wrapper.append(decrease, input, increase);
    body.append(wrapper);
    const automatic = button("Use generation size", "font-size-auto", post, {
      title: "Use the automatic size for this node generation",
    });
    automatic.classList.add("mind-map-tool-font-auto");
    body.append(automatic);
    return { decrease, input, increase, automatic };
  }

  function zoomPercentInput(body, post) {
    const input = document.createElement("input");
    input.type = "number";
    input.min = "10";
    input.max = "500";
    input.step = "5";
    input.value = "100";
    input.className = "mind-map-tool-zoom-percent";
    input.setAttribute("aria-label", "Mind map zoom percent");
    input.title = "Mind map zoom percent";
    function submit() {
      const percent = Number(input.value);
      if (!Number.isFinite(percent) || percent <= 0) return;
      post("zoom-set", { zoom: percent / 100 });
    }
    input.addEventListener("change", submit);
    input.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      submit();
      input.blur();
    });
    body.append(input);
    return input;
  }

  function mount(options) {
    const controller = options.controller;
    const frame = options.frame;
    const onState = typeof options.onState === "function"
      ? options.onState
      : () => {};
    const actions = options.actions || {};
    const controls = [];
    const selectionChannel = `mind-map-${Date.now().toString(36)}-${
      Math.random().toString(36).slice(2, 8)}`;
    let mapPath = "";
    let frameReady = false;
    let pendingPicker = null;
    let pendingPickerAction = "";

    function mapDirectory() {
      const separator = mapPath.lastIndexOf("/");
      return separator > 0 ? mapPath.slice(0, separator) : "/";
    }

    function send(action, details = {}) {
      if (!frame || !frame.contentWindow) return;
      frame.contentWindow.postMessage(
        { type: "electroboy-mind-map-command", action, ...details },
        window.location.origin,
      );
    }

    function openPicker(action) {
      if (pendingPicker && !pendingPicker.closed) {
        pendingPicker.focus();
        return;
      }
      const mode = action === "open" ? "file-open"
        : action === "create-document" ? "document-new" : "link";
      const root = String(options.getProjectRoot?.() || "").trim();
      const parameters = new URLSearchParams({
        path: action === "open" ? root : (mapPath ? mapDirectory() : (root || "/")),
        mode,
        history_project: root,
        selection_channel: selectionChannel,
      });
      pendingPicker = window.open(
        action === "open" && !root ? "" : `/file-browser?${parameters.toString()}`,
        `electroboy-${selectionChannel}`,
        "popup=yes,width=980,height=720,menubar=no,toolbar=no,location=no,"
          + "status=no,scrollbars=yes,resizable=yes",
      );
      pendingPickerAction = pendingPicker ? action : "";
      if (!pendingPicker) {
        options.onPickerError?.("File picker was blocked by the browser.");
        return;
      }
      if (action === "open" && !root) {
        const popup = pendingPicker;
        Promise.resolve().then(() => options.resolveProjectRoot?.()).then((projectRoot) => {
          if (!projectRoot) throw new Error("activate a project first");
          if (popup.closed) {
            if (pendingPicker === popup) { pendingPicker = null; pendingPickerAction = ""; }
            return;
          }
          parameters.set("path", projectRoot);
          parameters.set("history_project", projectRoot);
          popup.location.replace(`/file-browser?${parameters.toString()}`);
        }).catch((error) => {
          popup.close();
          if (pendingPicker === popup) { pendingPicker = null; pendingPickerAction = ""; }
          options.onPickerError?.(error.message || String(error));
        });
      }
    }

    function post(action, details = {}) {
      if (["open", "link-file", "create-document"].includes(action) && !details.target) {
        openPicker(action);
        return;
      }
      send(action, details);
    }

    const fileSection = section(controller, "mind-map-file", "File");
    group(fileSection, [
      ["New", "new", "New mind map", "file-plus"],
      ["Open", "open", "Open mind map", "folder-open"],
      ["Save", "save", "Save mind map", "save"],
      ["Save As", "save-as", "Save mind map as", "save-as"],
    ], post);
    fileSection.append(button("Close", "close", () => {
      if (typeof actions.close === "function") {
        actions.close();
      }
    }, { title: "Close current mind map", icon: "unlink" }));
    group(section(controller, "mind-map-edit", "Edit"), [
      ["Undo", "undo", "Undo", "undo"],
      ["Redo", "redo", "Redo", "redo"],
      ["Copy", "copy", "Copy selected branch as Markdown", "copy"],
      ["Paste", "paste", "Paste a copied branch or Markdown task list", "paste"],
    ], post);
    group(section(controller, "mind-map-node", "Node"), [
      ["Independent", "root", "Add independent node", "node-root"],
      ["Child", "child", "Add child node", "node-child"],
      ["Sibling", "sibling", "Add sibling node", "node-sibling"],
      ["Move left", "branch-left", "Move root branch left", "arrow-left"],
      ["Move right", "branch-right", "Move root branch right", "arrow-right"],
      ["Edit", "edit", "Edit selected node", "edit"],
      ["Delete", "delete", "Delete selected node", "delete"],
    ], post);
    group(section(controller, "mind-map-color", "Color"), [
      ["Inherit", "color-default", "Inherit the nearest parent color"],
      ["Violet", "color-violet", "Use violet"],
      ["Blue", "color-blue", "Use blue"],
      ["Teal", "color-teal", "Use teal"],
      ["Green", "color-green", "Use green"],
      ["Amber", "color-amber", "Use amber"],
      ["Rose", "color-rose", "Use rose"],
    ], post);
    const textSection = section(controller, "mind-map-text", "Text");
    const fontPicker = document.createElement("details");
    fontPicker.className = "mind-map-font-picker";
    const fontSummary = document.createElement("summary");
    fontSummary.textContent = "Default font";
    fontSummary.setAttribute("aria-label", "Selected node font");
    const fontSearch = document.createElement("input");
    fontSearch.type = "search";
    fontSearch.className = "mind-map-font-search";
    fontSearch.placeholder = "Search fonts";
    fontSearch.setAttribute("aria-label", "Search fonts");
    const fontList = document.createElement("div");
    fontList.className = "mind-map-font-list";
    fontPicker.append(fontSummary, fontSearch, fontList);
    textSection.append(fontPicker);
    let fontEnabled = false;
    fontSummary.addEventListener("click", (event) => {
      if (!fontEnabled) event.preventDefault();
    });
    function matchesFont(label) {
      return label.toLocaleLowerCase().includes(fontSearch.value.trim().toLocaleLowerCase());
    }
    fontSearch.addEventListener("input", () => {
      fontList.querySelectorAll("button").forEach((choice) => {
        choice.hidden = !matchesFont(choice.textContent);
      });
    });
    function addFont(family, label) {
      const choice = document.createElement("button");
      choice.type = "button";
      choice.textContent = label;
      choice.hidden = !matchesFont(label);
      if (family) choice.style.fontFamily = `${JSON.stringify(family)}, sans-serif`;
      choice.addEventListener("click", () => {
        post("font-family-set", { family });
        fontPicker.open = false;
      });
      fontList.append(choice);
    }
    addFont("", "Default font");
    if (!document.querySelector('link[data-mind-map-fonts]')) {
      const stylesheet = document.createElement("link");
      stylesheet.rel = "stylesheet";
      stylesheet.href = "/api/mind-map/fonts.css";
      stylesheet.dataset.mindMapFonts = "true";
      document.head.append(stylesheet);
    }
    const fallbackFonts = ["Arial", "Georgia", "Times New Roman", "Verdana", "Courier New"];
    fetch("/api/mind-map/fonts").then((response) => response.ok ? response.json() : { fonts: [] })
      .then((data) => {
        const fonts = Array.isArray(data.fonts) && data.fonts.length
          ? data.fonts : fallbackFonts.map((family) => ({ family }));
        fonts.forEach((font) => {
          if (typeof font.family === "string" && font.family) addFont(font.family, font.family);
        });
      }).catch(() => fallbackFonts.forEach((family) => addFont(family, family)));
    const fontControls = fontSizeGroup(textSection, post);
    const textColorRow = document.createElement("div");
    textColorRow.className = "pane-tool-color-row";
    const textColor = document.createElement("input");
    textColor.type = "color";
    textColor.value = "#ffffff";
    textColor.setAttribute("aria-label", "Selected node text color");
    textColor.title = "Selected node text color";
    textColor.addEventListener("input", () => post("text-color-set", {
      color: textColor.value,
    }));
    textColorRow.append(textColor);
    textSection.append(textColorRow);
    const textStyleRow = document.createElement("div");
    textStyleRow.className = "mind-map-tool-button-group mind-map-tool-style-row";
    [
      ["Bold", "text-bold", "Toggle bold text", "bold"],
      ["Italic", "text-italic", "Toggle italic text", "italic"],
      ["Underline", "text-underline", "Toggle underlined text", "underline"],
    ].forEach(([label, action, title, icon]) => {
      textStyleRow.append(button(label, action, post, { title, icon, iconOnly: true }));
    });
    textSection.append(textStyleRow);
    const alignmentRow = document.createElement("div");
    alignmentRow.className = "mind-map-tool-button-group mind-map-tool-style-row";
    ["left", "center", "right"].forEach((alignment) => {
      alignmentRow.append(button(`Align ${alignment}`, `text-align-${alignment}`, post,
        { title: `Align text ${alignment}`, icon: `align-${alignment}`, iconOnly: true }));
    });
    textSection.append(alignmentRow);
    group(section(controller, "mind-map-link", "Link"), [
      ["File", "link-file", "Link a file", "file-link"],
      ["Web", "link-web", "Link a website", "web"],
      ["Create document", "create-document", "Create linked document", "file-plus"],
      ["Remove", "remove-link", "Remove link", "unlink"],
    ], post);
    const viewSection = section(controller, "mind-map-view", "View");
    group(viewSection, [
      ["Compact", "compact", "Use compact nodes", "compact"],
      ["Expanded", "expand", "Expand node text", "expanded"],
      ["Zoom out", "zoom-out", "Zoom out", "zoom-out"],
      ["Zoom in", "zoom-in", "Zoom in", "zoom-in"],
      ["Fit", "fit", "Fit map to view", "fit"],
      ["Focus", "focus", "Focus selected node", "focus"],
      ["Collapse All", "collapse", "Collapse all branches", "collapse"],
      ["Tidy Branch", "tidy", "Tidy selected branch", "tidy"],
    ], post);
    const zoomPercent = zoomPercentInput(viewSection, post);
    group(section(controller, "mind-map-layout", "Layout"), [
      ["Freeform", "layout-local", "Move only branches whose nodes overlap"],
      ["Repack", "layout-repack", "Compact the complete affected tree"],
    ], post);
    document.querySelectorAll("[data-mind-map-action]").forEach((control) => {
      controls.push(control);
    });
    const needsSelection = new Set([
      "copy", "child", "sibling", "branch-left", "branch-right", "edit",
      "delete", "link-file", "link-web",
      "create-document", "remove-link", "color-default", "color-violet",
      "color-blue", "color-teal", "color-green", "color-amber", "color-rose",
      "font-size-decrease", "font-size-increase", "font-size-auto", "focus",
      "text-bold", "text-italic", "text-underline",
      "text-align-left", "text-align-center", "text-align-right",
    ]);
    const needsSingleSelection = new Set([
      "copy", "paste", "child", "sibling", "branch-left", "branch-right", "edit",
      "link-file", "link-web", "create-document", "remove-link", "focus", "tidy",
    ]);
    controls.forEach((control) => {
      control.disabled = needsSelection.has(control.dataset.mindMapAction)
        || ["undo", "redo", "paste"].includes(control.dataset.mindMapAction);
    });
    fontControls.input.disabled = true;

    function update(event) {
      if (event.origin !== window.location.origin) return;
      const data = event.data || {};
      if (
        data.type === "electroboy-file-browser-select"
        && data.selection_channel === selectionChannel
        && data.path
        && event.source === pendingPicker
      ) {
        const action = pendingPickerAction
          || (data.mode === "document-new" ? "create-document" : "link-file");
        pendingPicker = null;
        pendingPickerAction = "";
        if (action === "open" && !frameReady && typeof actions.open === "function") {
          actions.open(String(data.path));
        } else {
          send(action, { target: String(data.path) });
        }
        return;
      }
      if (data.type !== "electroboy-mind-map-state") return;
      if (!frame || event.source !== frame.contentWindow) return;
      frameReady = true;
      mapPath = String(data.mapPath || mapPath);
      onState(data);
      fontEnabled = Boolean(data.selected);
      fontSummary.setAttribute("aria-disabled", String(!fontEnabled));
      if (!fontEnabled) fontPicker.open = false;
      const family = data.selectedFontFamily;
      fontSummary.textContent = !data.selected ? "Default font"
        : family === null ? "Mixed fonts" : family || "Default font";
      fontSummary.style.fontFamily = family ? `${JSON.stringify(family)}, sans-serif` : "";
      fontControls.input.disabled = !data.selected;
      textColor.disabled = !data.selected;
      if (data.selected && data.selectedTextColor) {
        textColor.value = data.selectedTextColor;
      }
      textColor.title = data.selected && !data.selectedTextColor
        ? "Mixed text colors" : "Selected node text color";
      if (document.activeElement !== zoomPercent) {
        const percent = Math.round(Number(data.zoom || 1) * 100);
        zoomPercent.value = Number.isFinite(percent) ? String(percent) : "100";
      }
      if (document.activeElement !== fontControls.input) {
        fontControls.input.value = data.selected
          ? (data.selectedFontSize == null ? "" : String(data.selectedFontSize))
          : "16";
      }
      fontControls.automatic.setAttribute(
        "aria-pressed",
        String(Boolean(data.selected && data.selectedFontSizeMode === "auto")),
      );
      controls.forEach((control) => {
        const action = control.dataset.mindMapAction;
        control.disabled = needsSelection.has(action) && !data.selected;
        if (action === "undo") control.disabled = !data.canUndo;
        if (action === "redo") control.disabled = !data.canRedo;
        if (action === "paste") control.disabled = !data.canPaste;
        if (needsSingleSelection.has(action) && data.selectionCount > 1) control.disabled = true;
        if (action === "branch-left") control.disabled = !data.canMoveBranchLeft;
        if (action === "branch-right") control.disabled = !data.canMoveBranchRight;
        if (action === "focus") {
          control.setAttribute("aria-pressed", String(Boolean(data.focusMode)));
        }
        if (action.startsWith("layout-")) {
          control.setAttribute(
            "aria-pressed",
            String(action === `layout-${data.layoutMode || "local"}`),
          );
        }
        if (action.startsWith("color-")) {
          control.setAttribute(
            "aria-pressed",
            String(data.selected && action === `color-${data.selectedColor}`),
          );
        }
        if (action === "text-bold") {
          control.setAttribute("aria-pressed", String(Boolean(data.selected && data.selectedTextBold)));
        }
        if (action === "text-italic") {
          control.setAttribute("aria-pressed", String(Boolean(data.selected && data.selectedTextItalic)));
        }
        if (action === "text-underline") {
          control.setAttribute("aria-pressed", String(Boolean(data.selected && data.selectedTextUnderline)));
        }
        if (action.startsWith("text-align-")) {
          control.setAttribute("aria-pressed", String(Boolean(data.selected
            && action === `text-align-${data.selectedTextAlign}`)));
        }
      });
    }
    window.addEventListener("message", update);
    return {
      dispose: () => window.removeEventListener("message", update),
      setEditable: (editable, path = "") => {
        const nextPath = editable ? String(path || mapPath) : "";
        if (!editable || nextPath !== mapPath) frameReady = false;
        mapPath = nextPath;
        controller.setEnabled(true);
      },
    };
  }

  window.ElectroBoyMindMapPaneTools = { mount };
})();
