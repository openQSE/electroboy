(function () {
  "use strict";
  function mount({ host, contextUrl, toolbarHost, canPop, popOut, restorePoppedFile, paneInstanceId }) {
    const el = (tag, text = "", cls = "") => {
      const node = document.createElement(tag);
      node.textContent = text;
      node.className = cls;
      return node;
    };
    const button = (text, handler) => {
      const node = el("button", text);
      node.type = "button";
      node.addEventListener("click", () => Promise.resolve().then(handler).catch(showError));
      return node;
    };
    const input = (placeholder, type = "text") => {
      const node = document.createElement("input");
      node.type = type;
      node.placeholder = placeholder;
      node.setAttribute("aria-label", placeholder);
      return node;
    };
    const workspace = el("div", "", "latex-workspace");
    const treePane = el("section", "", "latex-pane latex-tree");
    treePane.id = "latex-project-tree-" + Math.random().toString(36).slice(2);
    const editorPane = el("section", "", "latex-pane latex-editor-pane");
    const previewPane = el("section", "", "latex-pane latex-preview");
    const treeBar = el("div", "", "latex-tree-toolbar");
    const treeHeader = el("div", "", "latex-tree-header");
    const projectName = el("div", "No project open", "latex-project-name");
    const editorBar = el("div", "", "latex-toolbar latex-editor-toolbar");
    const previewBar = el("div", "", "latex-toolbar");
    const tree = el("div", "", "latex-tree-list");
    const source = el("textarea", "", "latex-source");
    let spellcheck = null;
    source.spellcheck = false;
    source.wrap = "soft";
    source.setAttribute("aria-label", "LaTeX source editor");
    const status = el("div", "Open a project to begin.", "latex-status");
    const externalNotice = el("div", "", "latex-status");
    externalNotice.setAttribute("role", "status");
    const externalMessage = el("span");
    const reloadExternal = button("Reload from disk", async () => {
      if (!state.path) return;
      if (dirty() && !confirm("Discard unsaved changes and reload this file from disk?")) return;
      await openFile(state.path, false, true);
    });
    externalNotice.append(externalMessage, reloadExternal);
    externalNotice.hidden = true;
    const dependencyStatus = el("div", "Checking LaTeX tools…", "latex-status");
    const installTools = button("Install LaTeX tools", async () => {
      installTools.disabled = true;
      dependencyStatus.textContent = "Installing the service's LaTeX tools. This may take a few minutes…";
      try {
        await api("install");
        await checkDependencies();
      } catch (error) {
        dependencyStatus.textContent = "Installation failed: " + (error.message || String(error));
        installTools.disabled = false;
      }
    });
    installTools.hidden = true;
    const buildStatus = el("div", "No PDF compiled.", "latex-status");
    const log = el("pre", "", "latex-log");
    const diagnosticList = el("div");
    const outputPanel = el("section", "", "latex-output-panel");
    outputPanel.id = "latex-build-output-" + Math.random().toString(36).slice(2);
    outputPanel.setAttribute("aria-label", "Build output");
    const outputBar = el("div", "", "latex-output-bar");
    const outputToggle = el("button", "+", "latex-output-toggle");
    outputToggle.type = "button";
    outputToggle.setAttribute("aria-controls", outputPanel.id);
    const outputResize = el("div", "", "latex-output-resize");
    outputResize.tabIndex = 0;
    outputResize.setAttribute("role", "separator");
    outputResize.setAttribute("aria-label", "Resize build output");
    outputResize.setAttribute("aria-orientation", "horizontal");
    const outputStateKey = "electroboy.latex.output.open";
    const outputHeightKey = "electroboy.latex.output.height";
    let outputExpanded = false;
    let outputHeight = 160;
    try {
      outputExpanded = localStorage.getItem(outputStateKey) === "true";
      const savedHeight = Number(localStorage.getItem(outputHeightKey));
      if (Number.isFinite(savedHeight) && savedHeight >= 80) outputHeight = savedHeight;
    } catch (_error) { /* Output controls still work without browser storage. */ }
    function setOutputExpanded(expanded, remember = true) {
      outputExpanded = expanded;
      outputPanel.hidden = !expanded;
      outputResize.hidden = !expanded;
      outputToggle.textContent = expanded ? "−" : "+";
      outputToggle.setAttribute("aria-expanded", String(expanded));
      const label = expanded ? "Collapse build output" : "Expand build output";
      outputToggle.setAttribute("aria-label", label);
      outputToggle.title = label;
      if (remember) {
        try { localStorage.setItem(outputStateKey, String(expanded)); } catch (_error) { /* Optional persistence. */ }
      }
    }
    function setOutputHeight(value, remember = true) {
      const available = editorPane.clientHeight || 480;
      const maximum = Math.max(80, available - 190);
      outputHeight = Math.max(80, Math.min(maximum, value));
      outputPanel.style.height = outputHeight + "px";
      outputResize.setAttribute("aria-valuemin", "80");
      outputResize.setAttribute("aria-valuemax", String(Math.round(maximum)));
      outputResize.setAttribute("aria-valuenow", String(Math.round(outputHeight)));
      if (remember) {
        try { localStorage.setItem(outputHeightKey, String(outputHeight)); } catch (_error) { /* Optional persistence. */ }
      }
    }
    outputToggle.addEventListener("click", () => setOutputExpanded(!outputExpanded));
    outputResize.addEventListener("keydown", (event) => {
      if (event.key === "ArrowUp" || event.key === "ArrowDown") {
        event.preventDefault();
        setOutputHeight(outputHeight + (event.key === "ArrowUp" ? 10 : -10));
      }
    });
    outputResize.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      const startY = event.clientY;
      const startHeight = outputPanel.getBoundingClientRect().height;
      outputResize.setPointerCapture(event.pointerId);
      const move = (next) => setOutputHeight(startHeight + startY - next.clientY, false);
      const finish = () => {
        outputResize.removeEventListener("pointermove", move);
        outputResize.removeEventListener("pointerup", finish);
        outputResize.removeEventListener("pointercancel", finish);
        setOutputHeight(outputHeight);
      };
      outputResize.addEventListener("pointermove", move);
      outputResize.addEventListener("pointerup", finish);
      outputResize.addEventListener("pointercancel", finish);
    });
    outputBar.append(outputToggle, el("span", "Build output"));
    outputPanel.append(diagnosticList, log);
    setOutputExpanded(outputExpanded, false);
    const pages = el("div", "", "latex-pdf-pages");
    const pageNumberInput = input("PDF page", "number");
    pageNumberInput.min = "1";
    pageNumberInput.disabled = true;
    const pageTotal = el("span", "/ —", "latex-page-total");
    const main = document.createElement("select");
    main.setAttribute("aria-label", "Main LaTeX file");
    const selected = el("span", "No file open");
    const state = { root: "", path: "", revision: "", original: "", encoding: "utf-8", lineEnding: "\n", build: "",
      expanded: new Set([""]), selectedDir: "", font: 14, scale: 1.2,
      history: [], historyIndex: -1, pdf: null, stale: false, generation: 0 };
    let attachedRoot = "";
    let pickerRoot = "";
    const projectKey = (root) => "electroboy.latex.project:" + root;
    async function currentProject() {
      const response = await fetch(contextUrl("/api/project"), { cache: "no-store" });
      const project = await response.json();
      if (!response.ok) throw new Error(project.error || "Could not load the active project");
      return project.active_project_root || project.activation_root || "";
    }
    const imageTypes = /\.(png|jpe?g|gif|webp|svg|bmp|tiff?)$/i;
    let treeExpanded = true, expandedEditorWidth = "", expandedTreeWidth = "";
    const treeToggle = button("−", () => setTreeExpanded(!treeExpanded));
    treeToggle.className = "latex-tree-toggle";
    treeToggle.setAttribute("aria-controls", treePane.id);
    let treeDivider;
    function setEditorWidth(width) {
      editorPane.style.width = width;
      editorPane.style.flex = width ? "none" : "";
      editorPane.style.minWidth = width ? "180px" : "";
    }
    function setTreeExpanded(expanded, remember = true) {
      if (treeExpanded !== expanded) {
        if (!expanded) {
          expandedTreeWidth = treePane.style.width;
          expandedEditorWidth = editorPane.style.width;
          const extra = treePane.getBoundingClientRect().width + treeDivider.getBoundingClientRect().width;
          setEditorWidth((editorPane.getBoundingClientRect().width + extra) + "px");
        } else {
          treePane.style.width = expandedTreeWidth;
          setEditorWidth(expandedEditorWidth);
        }
      }
      treeExpanded = expanded;
      treePane.hidden = !expanded; treeDivider.hidden = !expanded;
      treeToggle.textContent = expanded ? "−" : "+";
      treeToggle.setAttribute("aria-expanded", String(expanded));
      treeToggle.setAttribute("aria-label", expanded ? "Collapse project files" : "Expand project files");
      treeToggle.title = treeToggle.getAttribute("aria-label");
      if (remember) try { localStorage.setItem("electroboy.latex.tree.open", String(expanded)); } catch (_error) { /* Optional preference. */ }
    }
    function icon(name) {
      const node = el("span", "", "latex-tree-icon");
      if (["folder", "folder-plus", "image-plus", "chevron-left", "chevron-right"].includes(name)) {
        const shapes = {
          folder: '<path d="M3 7h7l2 2h9v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path>',
          "folder-plus": '<path d="M3 7h7l2 2h9v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path><path d="M12 11v6m-3-3h6"></path>',
          "image-plus": '<rect x="3" y="4" width="18" height="16" rx="2"></rect><circle cx="8" cy="9" r="1.5"></circle><path d="m4 18 5-5 3 3 3-3 5 5"></path><path d="M17 6v4m-2-2h4"></path>',
          "chevron-left": '<path d="m15 18-6-6 6-6"></path>',
          "chevron-right": '<path d="m9 18 6-6-6-6"></path>',
        };
        node.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + shapes[name] + '</svg>';
      } else {
        node.innerHTML = window.ElectroBoyPaneTools.iconSvg(name, "latex-icon-svg");
      }
      return node;
    }
    function iconButton(label, iconName, action, className = "") {
      const control = button("", action);
      control.className = `latex-icon-button ${className}`.trim();
      control.title = label;
      control.setAttribute("aria-label", label);
      control.append(icon(iconName));
      return control;
    }
    const showError = (error) => { status.textContent = error?.message || String(error); };
    async function api(action, extra = {}) {
      const response = await fetch(contextUrl("/api/latex"), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, root: state.root, ...extra }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "LaTeX operation failed");
      return data;
    }
    async function checkDependencies() {
      const result = await api("check");
      managedTools.hidden = Boolean(result.managed);
      const missing = Object.entries(result.tools).filter(([, value]) => !value).map(([name]) => name);
      installTools.hidden = missing.length === 0;
      installTools.disabled = false;
      dependencyStatus.textContent = missing.length
        ? "Missing service tools: " + missing.join(", ") + ". Installation downloads TeX and packages to the service machine and may take several minutes and about 1 GB of disk space."
        : "";
    }
    const dirty = () => Boolean(state.path && source.value !== state.original);
    const sessionPrefix = () => "electroboy.latex.session:" + encodeURIComponent(attachedRoot) + ":" + encodeURIComponent(state.root);
    const instanceKey = () => sessionPrefix() + ":pane:" + (paneInstanceId || "standalone");
    let restoringSession = false;
    function persistSession() {
      if (restoringSession || !attachedRoot || !state.root || !state.path) return true;
      const view = { path: state.path, scale: state.scale, page: Number(pageNumberInput.value) || 1,
        selectionStart: source.selectionStart, selectionEnd: source.selectionEnd, scrollTop: source.scrollTop,
        updated: Date.now() };
      const draft = dirty() ? { text: source.value, original: state.original, revision: state.revision,
        encoding: state.encoding, lineEnding: state.lineEnding } : null;
      try {
        localStorage.setItem(instanceKey(), JSON.stringify({ ...view, draft }));
        localStorage.setItem(sessionPrefix() + ":last", JSON.stringify({ ...view, draft }));
        return true;
      } catch (_error) { status.textContent = "Could not save the LaTeX session in browser storage."; return false; }
    }
    function forgetOpenFile(path) {
      try {
        localStorage.removeItem(instanceKey());
        const lastKey = sessionPrefix() + ":last";
        const last = JSON.parse(localStorage.getItem(lastKey) || "null");
        if (last?.path === path) localStorage.removeItem(lastKey);
      } catch (_error) { /* Closing the editor remains possible without storage. */ }
    }
    async function restoreSession(root) {
      let saved;
      try {
        const parse = key => { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (_error) { return null; } };
        saved = parse(instanceKey());
        if (!saved?.path) {
          saved = parse(sessionPrefix() + ":last");
          if (!saved?.path && typeof localStorage.key === "function") {
            const prefix = sessionPrefix() + ":pane:";
            for (let index = 0; index < localStorage.length; index++) {
              const key = localStorage.key(index);
              if (!key?.startsWith(prefix)) continue;
              const candidate = parse(key);
              if (candidate?.path && (!saved?.path || (candidate.updated || 0) > (saved.updated || 0))) saved = candidate;
            }
          }
        }
      }
      catch (_error) { return; }
      if (!saved || state.root !== root) return;
      restoringSession = true;
      try {
        if (Number.isFinite(saved.scale)) {
          state.scale = Math.max(.5, Math.min(3, saved.scale));
          pdfZoomLevel.textContent = `${Math.round(state.scale * 100)}%`;
        }
        if (Number.isFinite(saved.page)) pageNumberInput.value = String(Math.max(1, saved.page));
        if (saved.path && typeof saved.path === "string") {
          try { await openFile(saved.path); }
          catch (error) {
            if (!saved.draft) { status.textContent = "Could not restore file: " + (error.message || String(error)); return; }
            state.path = saved.path; source.disabled = false;
          }
          if (state.root !== root || state.path !== saved.path) return;
          if (saved.draft && typeof saved.draft.text === "string") {
            const diskRevision = state.revision;
            state.original = String(saved.draft.original ?? "");
            state.revision = String(saved.draft.revision || "");
            state.encoding = saved.draft.encoding || "utf-8";
            state.lineEnding = saved.draft.lineEnding || "\n";
            source.value = saved.draft.text; source.disabled = false;
            spellcheck?.schedule();
            if (diskRevision !== state.revision) {
              externalMessage.textContent = "This file changed on disk. Your recovered edits are preserved. ";
              externalNotice.hidden = false; markStale();
            }
            refreshTitle();
          }
          source.setSelectionRange(saved.selectionStart || 0, saved.selectionEnd || 0);
          source.scrollTop = saved.scrollTop || 0;
        }
      } finally { restoringSession = false; }
    }
    let monitorVersion = 0, monitorBusy = false, saveBusy = false, openBusy = 0, monitorDisposed = false;
    let observedRevision = "";
    function clearExternalNotice() {
      externalNotice.hidden = true;
      externalMessage.textContent = "";
      observedRevision = "";
    }
    async function monitorFile() {
      if (monitorDisposed || monitorBusy || saveBusy || openBusy || !state.root || !state.path) return;
      monitorBusy = true;
      const root = state.root, path = state.path, revision = state.revision, version = monitorVersion;
      const current = () => !monitorDisposed && version === monitorVersion && !saveBusy && !openBusy &&
        root === state.root && path === state.path && revision === state.revision;
      try {
        const result = await api("read", { root, path });
        if (!current()) return;
        if (result.revision === revision) { clearExternalNotice(); return; }
        if (observedRevision !== result.revision) { observedRevision = result.revision; markStale(); }
        if (dirty()) {
          externalMessage.textContent = "This file changed on disk. Your unsaved edits are preserved. ";
          externalNotice.hidden = false;
          return;
        }
        const start = source.selectionStart, end = source.selectionEnd, direction = source.selectionDirection;
        const top = source.scrollTop, left = source.scrollLeft;
        state.revision = result.revision; state.original = result.text;
        state.encoding = result.encoding; state.lineEnding = result.line_ending;
        source.value = result.text;
        spellcheck?.schedule();
        source.setSelectionRange(start, end, direction);
        source.scrollTop = top; source.scrollLeft = left;
        clearExternalNotice(); refreshTitle();
      } catch (error) {
        if (!current()) return;
        if (observedRevision !== null) { observedRevision = null; markStale(); }
        externalMessage.textContent = "Cannot read this file on disk: " + (error.message || String(error)) + ". Your editor buffer is preserved. ";
        externalNotice.hidden = false;
      } finally { monitorBusy = false; }
    }
    function refreshTitle() {
      selected.textContent = state.path ? state.path + (dirty() ? " *" : "") : "No file open";
      for (const item of toolPanel.querySelectorAll("button")) {
        if (["Save", "Close", "Refresh", "Open in IDE", "Previous", "Next", "Replace"].includes(item.textContent)) item.disabled = !state.path;
        if (item.textContent === "Back") item.disabled = state.historyIndex <= 0;
        if (item.textContent === "Forward") item.disabled = state.historyIndex + 1 >= state.history.length;
        if (item.textContent === "New") item.disabled = !state.root;
      }
    }
    async function save() {
      if (!state.path || !dirty()) return true;
      if (saveBusy) return false;
      saveBusy = true; monitorVersion++;
      const text = source.value;
      const root = state.root, path = state.path;
      try {
        const result = await api("save", { path, root, revision: state.revision, text,
          encoding: state.encoding, line_ending: state.lineEnding });
        if (root === state.root && path === state.path) {
          state.revision = result.revision; state.original = text;
          clearExternalNotice(); status.textContent = "Saved " + state.path; refreshTitle(); persistSession();
        }
        return true;
      } finally { saveBusy = false; monitorVersion++; }
    }
    async function canLeave() {
      if (!dirty()) return true;
      if (confirm("Save changes to " + state.path + "?")) return await save();
      if (!confirm("Discard the unsaved changes?")) return false;
      source.value = state.original; spellcheck?.schedule(); persistSession();
      return true;
    }
    if (toolbarHost && canPop && popOut) {
      const popButton = button("Pop", async () => {
        if (!await canLeave()) return;
        if (dirty()) { source.value = state.original; refreshTitle(); }
        sessionStorage.setItem("electroboy.latex.popout", JSON.stringify({ root: state.root, path: state.path }));
        popOut();
      });
      popButton.className = "latex-popout-button";
      popButton.title = "Pop out LaTeX";
      popButton.setAttribute("aria-label", "Pop out LaTeX");
      toolbarHost.append(popButton);
    }
    async function openFile(path, remember = true, reload = false) {
      if (path === state.path && !reload) return;
      if (!reload && !await canLeave()) return;
      const root = state.root, oldPath = state.path, buffer = source.value;
      const version = ++monitorVersion;
      openBusy++;
      let result;
      try { result = await api("read", { root, path }); }
      finally { openBusy--; }
      if (monitorDisposed || version !== monitorVersion || root !== state.root || oldPath !== state.path) return;
      if (source.value !== buffer) { status.textContent = "File changed in the editor; try opening again."; return; }
      state.path = path; state.revision = result.revision; state.original = result.text;
      state.encoding = result.encoding; state.lineEnding = result.line_ending;
      source.value = result.text; source.disabled = false; refreshTitle();
      spellcheck?.schedule();
      clearExternalNotice();
      persistSession();
      if (remember && state.history[state.historyIndex] !== path) {
        state.history = state.history.slice(0, state.historyIndex + 1);
        state.history.push(path); state.historyIndex = state.history.length - 1;
      }
      refreshTitle();
      status.textContent = "";
      await renderTree();
    }
    function markStale() {
      state.generation++;
      if (state.build) { state.stale = true; buildStatus.textContent = "Preview may be out of date. Compile to update."; }
    }
    async function renderTree() {
      tree.replaceChildren();
      if (!state.root) {
        tree.append(el("div", "Open a project to browse its files.", "latex-tree-empty"));
        return;
      }
      async function addDirectory(path, parent, depth) {
        const result = await api("list", { path });
        for (const entry of result.entries) {
          const expanded = entry.directory && state.expanded.has(entry.path);
          const row = el("div", "", `latex-tree-row ${entry.directory ? "directory" : "file"}`);
          row.classList.toggle("expanded", expanded);
          row.classList.toggle("active", entry.directory ? entry.path === state.selectedDir : entry.path === state.path);
          row.style.setProperty("--latex-depth-indent", `${depth * 16}px`);
          const name = button("", async () => {
            if (entry.symlink) throw new Error("Symbolic links cannot be opened.");
            if (entry.directory) {
              state.selectedDir = entry.path;
              if (state.expanded.has(entry.path)) state.expanded.delete(entry.path);
              else state.expanded.add(entry.path);
              await renderTree();
            } else if (!imageTypes.test(entry.name)) await openFile(entry.path);
          });
          name.className = "latex-tree-entry";
          name.title = entry.path;
          name.setAttribute("aria-label", entry.name);
          if (entry.directory) name.setAttribute("aria-expanded", String(expanded));
          name.append(icon(entry.directory ? (expanded ? "folder-open" : "folder") : "file"),
            el("span", entry.name, "latex-tree-name"));
          name.addEventListener("dblclick", async () => {
            if (!entry.directory && imageTypes.test(entry.name)) {
              try { await api("view-image", { path: entry.path }); status.textContent = "Opened on the service machine."; }
              catch (error) { showError(error); }
            }
          });
          row.append(name,
            iconButton(`Rename ${entry.path}`, "edit", () => renameEntry(entry.path)),
            iconButton(`Delete ${entry.path}`, "delete", () => deleteEntry(entry.path), "danger"));
          if (entry.directory) {
            const disclosure = button("", () => name.click());
            disclosure.className = "latex-tree-disclosure";
            disclosure.setAttribute("aria-label", `${expanded ? "Collapse" : "Expand"} ${entry.path}`);
            disclosure.setAttribute("aria-expanded", String(expanded));
            row.append(disclosure);
          }
          parent.append(row);
          if (entry.directory && !entry.symlink && state.expanded.has(entry.path)) {
            await addDirectory(entry.path, parent, depth + 1);
          }
        }
      }
      await addDirectory("", tree, 0);
      if (!tree.childElementCount) tree.append(el("div", "This project is empty.", "latex-tree-empty"));
    }
    async function setProject(root, previousStored = false) {
      if (!previousStored && !persistSession() && dirty()) return;
      const previousRoot = state.root, previousPath = state.path, buffer = source.value;
      const version = ++monitorVersion;
      openBusy++;
      let result;
      try { result = await api("open", { root }); }
      finally { openBusy--; }
      if (monitorDisposed || version !== monitorVersion) return;
      if (state.root !== previousRoot || state.path !== previousPath || source.value !== buffer) {
        status.textContent = "File changed in the editor; try opening the project again.";
        return;
      }
      state.root = result.root; state.path = ""; state.original = ""; state.revision = "";
      setPdf(null);
      pdfRenderVersion++;
      clearExternalNotice();
      projectName.textContent = state.root.split(/[\\/]/).filter(Boolean).pop() || state.root;
      projectName.title = state.root;
      state.expanded = new Set([""]); state.selectedDir = ""; state.build = "";
      state.history = []; state.historyIndex = -1;
      source.value = ""; source.disabled = true; spellcheck?.schedule(); pages.replaceChildren(); refreshTitle();
      if (attachedRoot) localStorage.setItem(projectKey(attachedRoot), state.root);
      if (previousRoot !== state.root) {
        treePane.style.width = expandedTreeWidth = expandedEditorWidth = "";
        setEditorWidth("");
      }
      try {
        const sizes = JSON.parse(localStorage.getItem("electroboy.latex.widths:" + state.root) || "null");
        if (sizes && sizes.length === 2) {
          const treeWidth = Math.max(180, Number(sizes[0]) || 180) + "px";
          const editorWidth = Math.max(180, Number(sizes[1]) || 180) + "px";
          if (treeExpanded) { treePane.style.width = treeWidth; setEditorWidth(editorWidth); }
          else { expandedTreeWidth = treeWidth; expandedEditorWidth = editorWidth;
            setEditorWidth((parseFloat(treeWidth) + parseFloat(editorWidth) + 6) + "px"); }
        }
      } catch (_error) { /* Invalid saved sizes use the default layout. */ }
      main.replaceChildren();
      for (const path of result.candidates) main.add(new Option(path, path));
      const stored = localStorage.getItem("electroboy.latex.main:" + state.root);
      if (stored && ![...main.options].some((item) => item.value === stored)) main.add(new Option(stored, stored));
      if (stored && [...main.options].some((item) => item.value === stored)) main.value = stored;
      if (result.candidates.length > 1 && !stored) main.selectedIndex = -1;
      if (!main.value) {
        if (result.candidates.length === 0) {
          const choice = prompt("Enter the project-relative main .tex file:", "main.tex");
          if (choice) main.add(new Option(choice, choice, true, true));
        }
      }
      if (result.candidates.length > 1 && !stored) status.textContent = "Select the main file before compiling.";
      else status.textContent = "Project: " + state.root;
      await renderTree();
      await restoreSession(state.root);
      if (result.build_id) {
        state.build = result.build_id; state.stale = result.stale || dirty();
        await showPdf();
        buildStatus.textContent = state.stale ? "Preview may be out of date. Compile to update." : "";
      } else { setPdf(null); download.hidden = true; buildStatus.textContent = "No PDF compiled."; }
    }
    function targetPath(name) { return (state.selectedDir ? state.selectedDir + "/" : "") + name; }
    async function create(directory) {
      const name = prompt(directory ? "New directory name:" : "New file name:");
      if (!name) return;
      await api("create", { path: targetPath(name), directory }); markStale(); await renderTree();
    }
    const picker = input("Add images", "file");
    picker.accept = "image/*"; picker.multiple = true; picker.hidden = true;
    picker.addEventListener("change", async () => {
      try {
        for (const file of picker.files) {
          const bytes = new Uint8Array(await file.arrayBuffer());
          let binary = "";
          for (let offset = 0; offset < bytes.length; offset += 8192) {
            binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
          }
          let name = file.name;
          while (name) {
            try { await api("import", { path: targetPath(name), data: btoa(binary) }); break; }
            catch (error) {
              if (!String(error.message).includes("File exists")) throw error;
              name = prompt("A file with that name exists. Enter a different name or cancel:", name);
            }
          }
        }
        markStale(); await renderTree();
      } catch (error) { showError(error); }
      picker.value = "";
    });
    let projectPicker = null;
    const selectionChannel = "latex-" + Math.random().toString(36).slice(2);
    window.addEventListener("message", async (event) => {
      if (event.origin !== window.location.origin || event.source !== projectPicker ||
          event.data?.type !== "electroboy-file-browser-select" ||
          event.data?.selection_channel !== selectionChannel) return;
      try {
        if (!pickerRoot || await currentProject() !== pickerRoot) throw new Error("The attached project changed. Open the LaTeX project picker again.");
        if (attachedRoot !== pickerRoot) {
          if (!persistSession() && dirty()) return;
          attachedRoot = pickerRoot;
          await setProject(event.data.path, true);
          return;
        }
        await setProject(event.data.path);
      } catch (error) { showError(error); }
    });
    const openProject = button("Open project", async () => {
      projectPicker = window.open("", "electroboy-latex-browser", "popup=yes,width=980,height=720,resizable=yes");
      if (!projectPicker) throw new Error("Project browser was blocked by the browser.");
      try {
        pickerRoot = await currentProject();
        if (!pickerRoot) throw new Error("Attach an ElectroBoy project first.");
        const params = new URLSearchParams({ mode: "project", path: pickerRoot, selection_channel: selectionChannel });
        projectPicker.location.replace("/file-browser?" + params);
      } catch (error) { projectPicker.close(); throw error; }
    });
    openProject.className = "latex-open-project";
    openProject.prepend(icon("folder-open"));
    async function renameEntry(selectedPath) {
      const path = selectedPath || prompt("Project-relative path to rename:", state.path || state.selectedDir);
      if (!path) return;
      if ((state.path === path || state.path.startsWith(path + "/")) && !await canLeave()) return;
      const destination = prompt("New project-relative path:", path);
      if (!destination || destination === path) return;
      await api("rename", { path, destination });
      if (state.path === path || state.path.startsWith(path + "/")) state.path = destination + state.path.slice(path.length);
      if (main.value === path || main.value.startsWith(path + "/")) {
        const renamed = destination + main.value.slice(path.length);
        main.options[main.selectedIndex].value = main.options[main.selectedIndex].text = renamed;
        localStorage.setItem("electroboy.latex.main:" + state.root, renamed);
      }
      if (state.selectedDir === path || state.selectedDir.startsWith(path + "/")) state.selectedDir = destination + state.selectedDir.slice(path.length);
      state.expanded = new Set([...state.expanded].map((item) => item === path || item.startsWith(path + "/") ? destination + item.slice(path.length) : item));
      refreshTitle(); markStale(); await renderTree();
    }
    async function deleteEntry(selectedPath) {
      const path = selectedPath || prompt("Project-relative path to delete:", state.path || state.selectedDir);
      if (!path || !confirm("Delete " + path + " and everything inside it?")) return;
      if ((state.path === path || state.path.startsWith(path + "/")) && !await canLeave()) return;
      await api("delete", { path });
      if (state.path === path || state.path.startsWith(path + "/")) { state.path = ""; source.value = ""; source.disabled = true; spellcheck?.schedule(); clearExternalNotice(); refreshTitle(); }
      if (main.value === path || main.value.startsWith(path + "/")) { main.remove(main.selectedIndex); main.selectedIndex = -1; localStorage.removeItem("electroboy.latex.main:" + state.root); }
      if (state.selectedDir === path || state.selectedDir.startsWith(path + "/")) state.selectedDir = "";
      markStale(); await renderTree();
    }
    treeBar.append(openProject,
      iconButton("New file", "file-plus", () => create(false)),
      iconButton("New folder", "folder-plus", () => create(true)),
      iconButton("Add images", "image-plus", () => picker.click()), picker);
    treeHeader.append(projectName, treeBar);
    main.addEventListener("change", () => localStorage.setItem("electroboy.latex.main:" + state.root, main.value));
    const editorBody = el("div", "", "latex-editor-body");
    const spellStatus = el("div", "", "latex-status");
    spellStatus.hidden = true;
    spellStatus.setAttribute("role", "status");
    spellcheck = window.ElectroBoyLatexSpellcheck.create({
      source,
      request: text => api("spellcheck", { text }),
      report: message => { spellStatus.textContent = message; spellStatus.hidden = !message; },
    });
    const previewBody = el("div", "", "latex-pdf-body");
    function isPdfShortcut(event) {
      return event.target instanceof Node && previewPane.contains(event.target);
    }
    function createToolsShelf(body, name, title, shortcut) {
      const accessibleName = name === "pdf" ? "PDF" : name;
      const toggle = el("button", "Tools", "pane-tools-toggle");
      toggle.type = "button";
      toggle.setAttribute("aria-label", `Open ${accessibleName} tools`);
      toggle.setAttribute("aria-expanded", "false");
      const shelf = el("aside", "", "pane-tools-shelf");
      shelf.id = `latex-${name}-tools-` + Math.random().toString(36).slice(2);
      shelf.setAttribute("aria-label", `${name === "pdf" ? "PDF" : "Editor"} tools`);
      toggle.setAttribute("aria-controls", shelf.id);
      const resize = el("div", "", "pane-tools-resize-handle");
      const header = el("header", "", "pane-tools-header");
      const close = el("button", "×");
      close.type = "button";
      close.setAttribute("aria-label", `Close ${accessibleName} tools`);
      header.append(el("span", title), close);
      const content = el("div", "", "pane-tools-content");
      shelf.append(resize, header, content);
      const controller = window.ElectroBoyPaneTools.create({
        host: body, shelf, content, toggleButton: toggle, closeButton: close,
        resizeHandle: resize, storageKey: `electroboy.paneTools.latex.${name}`,
        side: "right", shouldHandleShortcut: shortcut,
      });
      return { controller, toggle, shelf, content };
    }
    const editorTools = createToolsShelf(editorBody, "editor", "File tools",
      (event) => !isPdfShortcut(event));
    const pdfTools = createToolsShelf(previewBody, "pdf", "PDF tools", isPdfShortcut);
    const tools = editorTools.controller;
    const toolPanel = editorTools.content;
    function toolButton(label, handler, options = {}) {
      return window.ElectroBoyPaneTools.actionButton(label, () => {
        Promise.resolve().then(handler).catch(showError);
      }, options);
    }
    const packages = tools.addSection("packages", "Packages");
    const packageName = input("TeX Live package name");
    packageName.placeholder = "ieeetran";
    const packageStatus = el("div", "", "pane-tool-status");
    packageStatus.setAttribute("role", "status");
    const managedTools = toolButton("Install managed LaTeX tools", async () => {
      managedTools.disabled = true;
      packageStatus.textContent = "Installing managed LaTeX tools; this may take a few minutes…";
      try {
        await api("install", { managed: true });
        await checkDependencies();
        packageStatus.textContent = "Managed LaTeX tools installed.";
      } catch (error) { packageStatus.textContent = error.message || String(error); }
      finally { managedTools.disabled = false; }
    });
    managedTools.hidden = true;
    const packageInstall = toolButton("Install package", async () => {
      const name = packageName.value.trim();
      if (!name) { packageStatus.textContent = "Enter a TeX Live package name."; return; }
      packageInstall.disabled = true;
      packageStatus.textContent = "Checking and installing " + name + "…";
      try {
        const result = await api("install-package", { package: name });
        packageStatus.textContent = result.status === "already_installed"
          ? name + " is already installed."
          : result.status === "not_found"
            ? "Package " + name + " was not found in the TeX Live repository."
            : name + " installed successfully.";
      } catch (error) { packageStatus.textContent = error.message || String(error); }
      finally { packageInstall.disabled = false; }
    }, { primary: true });
    packages.append(el("p", "Packages are shared across projects. Enter the TeX Live package name; it may differ from the .sty or .cls filename."),
      managedTools, packageName, packageInstall, packageStatus);
    const search = input("Find in file", "search");
    const replace = input("Replace with");
    const matchCase = input("Match case", "checkbox");
    const matchLabel = el("label", " Match case"); matchLabel.prepend(matchCase);
    const findStatus = el("span", "No search");
    function find(direction = 1) {
      const query = matchCase.checked ? search.value : search.value.toLocaleLowerCase();
      const text = matchCase.checked ? source.value : source.value.toLocaleLowerCase();
      if (!query) { findStatus.textContent = "No search"; return; }
      let at = direction > 0 ? text.indexOf(query, source.selectionEnd) : text.lastIndexOf(query, source.selectionStart - 1);
      if (at < 0) at = direction > 0 ? text.indexOf(query) : text.lastIndexOf(query);
      findStatus.textContent = at < 0 ? "No matches" : (text.split(query).length - 1) + " matches";
      if (at >= 0) { source.focus(); source.setSelectionRange(at, at + query.length); }
    }
    const fontLabel = el("span", "14 px");
    function font(delta) { state.font = Math.max(8, Math.min(48, state.font + delta)); source.style.fontSize = state.font + "px"; spellcheck?.sync(); fontLabel.textContent = state.font + " px"; localStorage.setItem("electroboy.latex.font", String(state.font)); }
    const navigation = tools.addSection("navigation", "Navigation");
    const navigationRow = el("div", "", "pane-tool-navigation-row");
    navigationRow.append(toolButton("Back", async () => {
      if (state.historyIndex > 0) { const next = state.historyIndex - 1; await openFile(state.history[next], false); if (state.path === state.history[next]) state.historyIndex = next; refreshTitle(); }
    }, { icon: "arrow-left", iconOnly: true, title: "Go back" }), toolButton("Forward", async () => {
      if (state.historyIndex + 1 < state.history.length) { const next = state.historyIndex + 1; await openFile(state.history[next], false); if (state.path === state.history[next]) state.historyIndex = next; refreshTitle(); }
    }, { icon: "arrow-right", iconOnly: true, title: "Go forward" }));
    navigation.append(navigationRow);
    const findSection = tools.addSection("find", "Find");
    const findRow = el("div", "", "pane-tool-find-row");
    findRow.append(search,
      toolButton("Previous", () => find(-1), { icon: "arrow-up", iconOnly: true, title: "Previous match" }),
      toolButton("Next", () => find(1), { icon: "arrow-down", iconOnly: true, title: "Next match" }));
    const replaceButton = toolButton("Replace", () => {
      const selection = source.value.slice(source.selectionStart, source.selectionEnd);
      const equals = matchCase.checked ? selection === search.value : selection.toLocaleLowerCase() === search.value.toLocaleLowerCase();
      if (search.value && equals) { source.setRangeText(replace.value, source.selectionStart, source.selectionEnd, "end"); spellcheck?.schedule(); refreshTitle(); markStale(); find(1); }
      else findStatus.textContent = "No editable match selected";
    }, { primary: true });
    const findOptions = el("div", "", "pane-tool-find-options");
    findOptions.append(matchLabel, findStatus);
    findSection.append(findRow, replace, replaceButton, findOptions);
    const view = tools.addSection("view", "View");
    const fontRow = el("div", "", "pane-tool-zoom-row");
    fontLabel.className = "pane-tool-zoom-level";
    fontRow.append(toolButton("−", () => font(-1), { icon: "zoom-out", iconOnly: true, title: "Decrease font size" }),
      fontLabel, toolButton("+", () => font(1), { icon: "zoom-in", iconOnly: true, title: "Increase font size" }));
    view.append(fontRow);
    const actions = tools.addSection("actions", "Actions");
    actions.append(toolButton("Show in PDF", showInPdf));
    actions.append(toolButton("Open in IDE", async () => {
      if (!state.path || !window.ElectroBoyIDE) return;
      await window.ElectroBoyIDE.openLocation(contextUrl, { path: state.root + "/" + state.path }, {
        openPane: () => {
          const recipient = window.parent !== window ? window.parent : window.opener;
          recipient?.postMessage({ type: "electroboy:pane-open-kind", kind: "ide" }, window.location.origin);
        },
      });
    }));
    const fileMenu = el("details", "", "pane-tool-menu pane-tool-file-menu");
    const fileSummary = el("summary", "", "pane-tool-menu-trigger");
    const fileChevron = el("span", "", "pane-tool-menu-chevron");
    fileChevron.setAttribute("aria-hidden", "true");
    fileSummary.append(el("span", "File"), fileChevron);
    fileMenu.append(fileSummary);
    const fileActions = el("div", "", "pane-tool-menu-list");
    fileActions.append(toolButton("Open", () => openProject.click(), { className: "pane-tool-menu-button" }),
      toolButton("New", () => create(false), { className: "pane-tool-menu-button" }),
      toolButton("Save", save, { className: "pane-tool-menu-button" }),
      toolButton("Close", async () => { if (await canLeave()) { forgetOpenFile(state.path); state.path = ""; state.original = ""; source.value = ""; source.disabled = true; spellcheck?.schedule(); clearExternalNotice(); refreshTitle(); } }, { className: "pane-tool-menu-button" }),
      toolButton("Refresh", async () => { if (state.path && (!dirty() || confirm("Discard unsaved changes and reload this file from disk?"))) await openFile(state.path, false, true); }, { className: "pane-tool-menu-button" }));
    fileMenu.append(fileActions);
    actions.append(fileMenu);
    search.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); find(event.shiftKey ? -1 : 1); } if (event.key === "Escape") { tools.close(); source.focus(); } });
    replace.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); replaceButton.click(); }
      if (event.key === "Escape") { event.preventDefault(); tools.close(); source.focus(); }
    });
    source.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f") { event.preventDefault(); tools.open("find"); search.focus(); }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") { event.preventDefault(); save().catch(showError); }
    });
    source.addEventListener("input", () => { refreshTitle(); markStale(); persistSession(); });
    source.addEventListener("select", persistSession);
    source.addEventListener("scroll", persistSession);
    const sourceMenu = el("div", "", "latex-source-menu");
    sourceMenu.hidden = true;
    const spellingActions = el("div", "", "latex-spelling-actions");
    const showInPdfMenu = button("Show in PDF", async () => { sourceMenu.hidden = true; await showInPdf(); });
    sourceMenu.append(spellingActions, showInPdfMenu);
    editorBody.append(sourceMenu);
    source.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      spellingActions.replaceChildren();
      const misspelling = spellcheck.atPoint(event.clientX, event.clientY);
      if (misspelling) {
        const project = state.root, path = state.path;
        const suggestions = misspelling.suggestions.filter(value => typeof value === "string" && value);
        if (!suggestions.length) {
          const empty = el("div", "No spelling suggestions", "latex-spelling-empty");
          spellingActions.append(empty);
        }
        for (const suggestion of suggestions) {
          spellingActions.append(button(suggestion, () => {
            sourceMenu.hidden = true;
            if (state.root !== project || state.path !== path || source.value !== misspelling.text) {
              showError(new Error("The file changed; right-click the word again."));
              return;
            }
            source.setRangeText(suggestion, misspelling.start, misspelling.end, "end");
            source.dispatchEvent(new Event("input", { bubbles: true }));
            source.focus();
          }));
        }
      }
      const rect = editorBody.getBoundingClientRect();
      sourceMenu.style.left = Math.max(0, Math.min(event.clientX - rect.left, rect.width - 145)) + "px";
      sourceMenu.style.top = "0px";
      sourceMenu.hidden = false;
      sourceMenu.style.top = Math.max(0, Math.min(event.clientY - rect.top, rect.height - sourceMenu.offsetHeight)) + "px";
      (spellingActions.querySelector("button") || showInPdfMenu).focus();
    });
    sourceMenu.addEventListener("keydown", event => {
      if (event.key === "Escape") { sourceMenu.hidden = true; source.focus(); }
    });
    source.addEventListener("pointerdown", () => { sourceMenu.hidden = true; });
    function highlight(line) {
      const lines = source.value.split("\n");
      const index = Math.max(0, Math.min(lines.length - 1, line - 1));
      const offset = lines.slice(0, index).reduce((sum, value) => sum + value.length + 1, 0);
      source.focus(); source.setSelectionRange(offset, offset + lines[index].length);
      const measure = source.cloneNode(false);
      Object.assign(measure.style, {
        position: "absolute", visibility: "hidden", width: `${source.offsetWidth}px`,
        height: "0", minHeight: "0",
      });
      measure.value = source.value.slice(0, offset);
      source.after(measure);
      source.scrollTop = Math.max(0, measure.scrollHeight - source.clientHeight / 2);
      measure.remove();
    }
    async function gotoDiagnostic(diagnostic) { await openFile(diagnostic.path); if (state.path === diagnostic.path) highlight(diagnostic.line); }
    let pdfRenderVersion = 0;
    async function renderPdf() {
      const version = ++pdfRenderVersion, pdf = state.pdf;
      if (!pdf) { pages.replaceChildren(); return; }
      const [pdfjs, renderer] = await Promise.all([import("/assets/service/js/modules/pdf.min.mjs"),
        import("/assets/service/js/modules/latex-pdf.mjs")]);
      if (version !== pdfRenderVersion) return;
      await renderer.renderPages({ pdf, pdfjs, container: pages, scale: state.scale,
        isCurrent: () => version === pdfRenderVersion && state.pdf === pdf,
        onDoubleClick: async (page, x, y) => {
          try {
            if (state.stale && !confirm("The preview is stale; its source location may be outdated. Continue?")) return;
            const result = await api("inverse-search", { build_id: state.build, page, x, y });
            if (result.build_id !== state.build) return;
            if (result.stale && !state.stale && !confirm("Project files changed after compilation; the source location may be outdated. Continue?")) return;
            await gotoDiagnostic(result);
          } catch (error) { showError(error); }
        } });
    }
    async function showInPdf() {
      if (!state.path || !state.build || !state.pdf) throw new Error("Open a source file and compile a PDF first.");
      if ((dirty() || state.stale) && !confirm("The preview may be stale; the PDF location may be outdated. Continue?")) return;
      const root = state.root, path = state.path, build = state.build;
      const line = source.value.slice(0, source.selectionStart).split("\n").length;
      const result = await api("forward-search", { path, line, build_id: build });
      if (root !== state.root || path !== state.path || build !== state.build || result.build_id !== build) return;
      if (result.stale && !state.stale && !dirty() && !confirm("Project files changed after compilation; the PDF location may be outdated. Continue?")) return;
      const renderer = await import("/assets/service/js/modules/latex-pdf.mjs");
      renderer.revealLocation(pages, result);
      pageNumberInput.value = String(result.page);
      persistSession();
    }
    async function showPdf() {
      const root = state.root, build = state.build, version = ++pdfRenderVersion;
      const pdfjs = await import("/assets/service/js/modules/pdf.min.mjs");
      pdfjs.GlobalWorkerOptions.workerSrc = "/assets/service/js/modules/pdf.worker.min.mjs";
      const endpoint = contextUrl("/api/latex/pdf");
      const url = endpoint + (endpoint.includes("?") ? "&" : "?") + new URLSearchParams({ root, build_id: build });
      const pdf = await pdfjs.getDocument(url).promise;
      if (version !== pdfRenderVersion || root !== state.root || build !== state.build) { pdf.destroy(); return; }
      setPdf(pdf);
      download.href = url; download.hidden = false; await renderPdf();
      if (state.pdf === pdf) navigatePage();
    }
    const compile = button("Compile", async () => {
      await save();
      if (dirty()) throw new Error("The file changed while saving; save again before compiling.");
      if (!main.value) throw new Error("Choose a main .tex file.");
      const buildGeneration = state.generation;
      const buildProject = state.root;
      compile.disabled = true; buildStatus.textContent = "Compiling…"; diagnosticList.replaceChildren();
      try {
        const result = await api("compile", { main: main.value });
        if (state.root !== buildProject) return;
        log.textContent = result.log || "";
        for (const diagnostic of result.diagnostics || []) diagnosticList.append(button(diagnostic.path + ":" + diagnostic.line + " " + diagnostic.message, () => gotoDiagnostic(diagnostic)));
        if (!result.ok) {
          buildStatus.textContent = "Compilation failed. See diagnostics and build log.";
          setOutputExpanded(true);
          if (result.diagnostics?.length) await gotoDiagnostic(result.diagnostics[0]);
          return;
        }
        state.build = result.build_id; state.stale = result.stale || state.generation !== buildGeneration;
        await showPdf();
        buildStatus.textContent = state.stale ? "Preview may be out of date. Compile to update." : "";
      } finally { compile.disabled = false; }
    });
    const download = el("a", "", "pane-tool-action-button latex-pdf-download");
    download.hidden = true; download.download = "document.pdf";
    const downloadIcon = el("span", "", "pane-tool-button-icon-wrap");
    downloadIcon.innerHTML = window.ElectroBoyPaneTools.iconSvg("download");
    download.append(downloadIcon, el("span", "Download PDF", "pane-tool-button-label"));
    const pdfView = pdfTools.controller.addSection("view", "View");
    const pdfZoom = el("div", "", "pane-tool-zoom-row");
    const pdfZoomLevel = el("span", `${Math.round(state.scale * 100)}%`, "pane-tool-zoom-level");
    async function zoomPdf(delta) {
      state.scale = Math.max(.5, Math.min(3, state.scale + delta));
      pdfZoomLevel.textContent = `${Math.round(state.scale * 100)}%`;
      await renderPdf();
      persistSession();
    }
    pdfZoom.append(
      toolButton("−", () => zoomPdf(-.2), { icon: "zoom-out", iconOnly: true, title: "Zoom PDF out" }),
      pdfZoomLevel,
      toolButton("+", () => zoomPdf(.2), { icon: "zoom-in", iconOnly: true, title: "Zoom PDF in" }),
    );
    pdfView.append(pdfZoom);
    pdfTools.controller.addSection("actions", "Actions").append(download);
    editorBar.append(selected, button("Save", save), main,
      button("Select main", () => {
        const path = prompt("Project-relative main .tex file:", main.value || "main.tex");
        if (!path) return;
        const existing = [...main.options].find((item) => item.value === path);
        if (!existing) main.add(new Option(path, path));
        main.value = path;
        localStorage.setItem("electroboy.latex.main:" + state.root, path);
      }), compile);
    function setPdf(pdf) {
      state.pdf = pdf;
      pageTotal.textContent = pdf ? "/ " + pdf.numPages : "/ —";
      pageNumberInput.max = pdf ? String(pdf.numPages) : "";
      pageNumberInput.disabled = !pdf;
      if (!pdf) pageNumberInput.value = "";
    }
    function navigatePage() {
      if (!state.pdf) { pageNumberInput.value = ""; return; }
      const requested = Math.round(Number(pageNumberInput.value)) || 1;
      const number = Math.max(1, Math.min(state.pdf.numPages, requested));
      pageNumberInput.value = String(number);
      const page = pages.querySelectorAll(".latex-pdf-page")[number - 1];
      if (page) pages.scrollTop += page.getBoundingClientRect().top - pages.getBoundingClientRect().top;
      persistSession();
    }
    pageNumberInput.addEventListener("change", navigatePage);
    previewBar.append(iconButton("Previous page", "chevron-left", () => { pageNumberInput.value = String(Number(pageNumberInput.value) - 1); navigatePage(); }),
      pageNumberInput, pageTotal, iconButton("Next page", "chevron-right", () => { pageNumberInput.value = String(Number(pageNumberInput.value) + 1); navigatePage(); }));
    editorBody.append(spellcheck.host, editorTools.toggle, editorTools.shelf);
    previewBody.append(pages, pdfTools.toggle, pdfTools.shelf);
    treePane.append(treeHeader, dependencyStatus, installTools, tree);
    editorPane.append(editorBar, editorBody, externalNotice, spellStatus, status, outputResize, outputBar, outputPanel);
    function divider(pane, label) {
      const bar = el("div", "", "latex-divider");
      bar.tabIndex = 0; bar.setAttribute("role", "separator");
      bar.setAttribute("aria-orientation", "vertical"); bar.setAttribute("aria-label", label);
      const setWidth = (width) => {
        const size = Math.max(180, width) + "px";
        if (pane === editorPane) setEditorWidth(size);
        else pane.style.width = size;
        if (state.root && treeExpanded) localStorage.setItem("electroboy.latex.widths:" + state.root,
          JSON.stringify([treePane.getBoundingClientRect().width, editorPane.getBoundingClientRect().width]));
      };
      bar.addEventListener("keydown", (event) => {
        if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
          event.preventDefault(); setWidth(pane.getBoundingClientRect().width + (event.key === "ArrowLeft" ? -10 : 10));
        }
      });
      bar.addEventListener("pointerdown", (event) => {
        const start = event.clientX, width = pane.getBoundingClientRect().width;
        bar.setPointerCapture(event.pointerId);
        const move = (next) => setWidth(width + next.clientX - start);
        const done = () => { bar.removeEventListener("pointermove", move); bar.removeEventListener("pointerup", done); bar.removeEventListener("pointercancel", done); };
        bar.addEventListener("pointermove", move); bar.addEventListener("pointerup", done); bar.addEventListener("pointercancel", done);
      });
      return bar;
    }
    previewPane.append(previewBar, buildStatus, previewBody);
    treeDivider = divider(treePane, "Resize project tree");
    workspace.append(treeToggle, treePane, treeDivider, editorPane,
      divider(editorPane, "Resize editor"), previewPane);
    host.replaceChildren(workspace); source.disabled = true; refreshTitle();
    try { setTreeExpanded(localStorage.getItem("electroboy.latex.tree.open") !== "false", false); }
    catch (_error) { setTreeExpanded(true, false); }
    setOutputHeight(outputHeight, false);
    state.font = Number(localStorage.getItem("electroboy.latex.font")) || 14; font(0);
    checkDependencies().catch((error) => { dependencyStatus.textContent = "Tool check failed: " + (error.message || String(error)); });
    currentProject().then(async (root) => {
      attachedRoot = root;
      const previousProject = root && localStorage.getItem(projectKey(root));
      if (previousProject && await currentProject() === root) {
        await setProject(previousProject);
        if (!restorePoppedFile) return;
        const saved = sessionStorage.getItem("electroboy.latex.popout");
        sessionStorage.removeItem("electroboy.latex.popout");
        if (!saved) return;
        const target = JSON.parse(saved);
        if (target.root === state.root && target.path) await openFile(target.path);
      }
    }).catch(showError);
    let syncingProject = false;
    async function syncProject() {
      if (syncingProject) return;
      syncingProject = true;
      try {
        const root = await currentProject();
        if (root === attachedRoot) return;
        if (!persistSession() && dirty()) return;
        if (await currentProject() !== root) return;
        attachedRoot = root;
        const previous = root && localStorage.getItem(projectKey(root));
        if (previous) {
          await setProject(previous, true);
        } else {
          state.root = ""; state.path = ""; state.original = ""; state.revision = "";
          pdfRenderVersion++;
          monitorVersion++; clearExternalNotice();
          state.build = ""; setPdf(null); state.history = []; state.historyIndex = -1;
          source.value = ""; source.disabled = true; spellcheck?.schedule(); pages.replaceChildren();
          main.replaceChildren(); download.hidden = true;
          projectName.textContent = "No project open"; projectName.title = "";
          buildStatus.textContent = "No PDF compiled.";
          status.textContent = root ? "Open a project to begin." : "Attach an ElectroBoy project first.";
          refreshTitle(); await renderTree();
        }
      } catch (error) { showError(error); }
      finally { syncingProject = false; }
    }
    window.addEventListener("focus", syncProject);
    const monitorTimer = window.setInterval(monitorFile, 2000);
    window.addEventListener("beforeunload", (event) => { persistSession(); if (dirty()) { event.preventDefault(); event.returnValue = ""; } });
    return { dispose() { persistSession(); spellcheck?.dispose(); monitorDisposed = true; monitorVersion++; pdfRenderVersion++; window.clearInterval(monitorTimer); window.removeEventListener("focus", syncProject); workspace.remove(); } };
  }
  window.ElectroBoyLatexPane = { mount };
  window.ElectroBoyFrontend.registerModule({ id: "latex", label: "LaTeX", panes: [{ id: "latex", label: "LaTeX", instance: true, restorable: true }], actions: {} });
})();
