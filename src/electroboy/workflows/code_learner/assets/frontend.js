(function () {
  "use strict";

  const WORKFLOW_ID = "code-learner";
  const MODE_LABELS = {
    architecture: "Architecture",
    module: "Module",
    function: "Function",
  };
  const KEYWORDS = {
    python: [
      "and", "as", "assert", "async", "await", "break", "class", "continue",
      "def", "del", "elif", "else", "except", "False", "finally", "for",
      "from", "if", "import", "in", "is", "lambda", "None", "not", "or",
      "pass", "raise", "return", "True", "try", "while", "with", "yield",
    ],
    javascript: [
      "async", "await", "break", "case", "catch", "class", "const", "continue",
      "default", "else", "export", "false", "finally", "for", "from", "function",
      "if", "import", "let", "new", "null", "return", "switch", "this", "throw",
      "true", "try", "var", "while",
    ],
    typescript: [
      "async", "await", "break", "case", "catch", "class", "const", "continue",
      "default", "else", "export", "false", "finally", "for", "from", "function",
      "if", "import", "interface", "let", "new", "null", "return", "switch",
      "this", "throw", "true", "try", "type", "var", "while",
    ],
    json: ["false", "null", "true"],
    toml: ["false", "true"],
    shell: [
      "case", "do", "done", "elif", "else", "esac", "fi", "for", "function",
      "if", "in", "then", "while",
    ],
  };

  let runtimeApi = null;
  let contextId = "";
  let activeProjectRoot = "";
  let activationRoot = "";
  let learnerState = emptyLearnerState();
  let learnerContext = null;
  let tutorContextWrite = Promise.resolve();
  let nav = {};
  let courseMode = "architecture";
  let initializationState = null;
  let initializationPollTimer = null;
  let initializationChoiceDialog = null;
  const INITIALIZATION_POLL_INTERVAL_MS = 1500;
  const PANE_SPLIT_STORAGE_KEY = "electroboy.code-learner.pane-split";
  const DEFAULT_PANE_SPLIT_RATIO = 0.64;
  const navigationExpanded = {
    project: true,
    learn: true,
    recent: false,
    architecture: false,
    module: false,
    function: false,
    outline: true,
  };
  let activeNavigationGroup = "project";
  let selectedModuleTarget = "";

  function emptyLearnerState() {
    return {
      analysis: null,
      initialized: false,
      backgroundModules: null,
      completionStatus: "",
      warningCount: 0,
      failedScope: "",
      recoveryAction: "",
      walkthroughs: [],
      currentWalkthrough: null,
      source: null,
      courseArtifact: null,
      courseNavigation: null,
      loadSequence: 0,
    };
  }

  function bindRuntime(runtime) {
    runtimeApi = runtime;
    const state = runtime.getState();
    contextId = state.contextId || "";
    activeProjectRoot = state.activeProjectRoot || "";
    activationRoot = state.activationRoot || activeProjectRoot;
  }

  function invoke(runtime, handler, args) {
    bindRuntime(runtime);
    return handler(...args);
  }

  function contextUrl(path) {
    return runtimeApi.http.contextUrl(path);
  }

  function basename(path) {
    return runtimeApi.paths.basename(path);
  }

  function appendOutput(text, kind = "system") {
    runtimeApi.notifications.appendOutput(text, kind);
  }

  function projectEndpoint(_runtime, mode) {
    return mode === "open" ? "/api/code-learner/project/open" : "";
  }

  function modeLabel(mode) {
    return MODE_LABELS[mode] || MODE_LABELS.architecture;
  }

  function projectChanged(payload) {
    bindRuntime(runtimeApi);
    if (!(activeProjectRoot || activationRoot)) {
      resetDeactivatedProjectUi();
      return true;
    }
    if (payload && payload.code_learner) {
      applyLearnerPayload(payload.code_learner);
    }
    renderNavigationState();
    if (payload && (payload.active_project_root || payload.activation_root)) {
      openLearnerPane({ activate: false, refresh: true });
    }
    return true;
  }

  function resetDeactivatedProjectUi() {
    stopInitializationPolling();
    learnerState = emptyLearnerState();
    learnerContext = null;
    initializationState = null;
    courseMode = "architecture";
    selectedModuleTarget = "";
    activeNavigationGroup = "project";
    navigationExpanded.learn = false;
    navigationExpanded.architecture = false;
    navigationExpanded.module = false;
    navigationExpanded.function = false;
    navigationExpanded.outline = false;
    if (nav.function) {
      nav.function.value = "";
    }
    if (nav.audience) {
      nav.audience.value = "";
    }
    renderNavigationState();
    if (runtimeApi.layout.hasPane("code-learner")) {
      openLearnerPane({ activate: false, reset: true });
    }
  }

  function activate(runtime) {
    bindRuntime(runtime);
    runtime.ui.setWorkflowSideSheetCollapsed(false);
    runtime.ui.setAgentInputVisible(true);
    runtime.layout.assignPane(
      "code-learner",
      learnerPaneItem(true),
      "",
      { targetPane: "agent", direction: "row", ratio: 0.66, activate: true },
    );
    if (!(activeProjectRoot || activationRoot)) {
      learnerState = emptyLearnerState();
      renderNavigationState();
    }
  }

  function deactivate(runtime) {
    bindRuntime(runtime);
    learnerState = emptyLearnerState();
    learnerContext = null;
    nav = {};
  }

  function renderNavigation(container, runtime) {
    bindRuntime(runtime);
    container.innerHTML = `
      <section class="code-learner-nav" aria-label="Code Learner">
        <div class="code-learner-section">
          <button class="stage-action-stage" type="button" aria-expanded="false"
                  data-code-learner-control="project-menu">
            <span class="stage-action-label">Project</span>
            <span class="stage-action-chevron" aria-hidden="true"></span>
          </button>
          <div class="stage-action-list" role="group" hidden
               data-code-learner-control="project-actions">
            <button class="stage-action-button" type="button"
                    data-code-learner-control="open-project">Open</button>
            <button class="stage-action-button" type="button"
                    data-code-learner-control="workspace">Workspace</button>
            <div class="stage-action-subgroup">
              <button class="stage-action-subgroup-trigger" type="button"
                      aria-expanded="false"
                      title="Open a recently used project."
                      data-code-learner-control="recent-projects-menu">
                <span class="stage-action-label">Recent projects</span>
                <span class="stage-action-chevron" aria-hidden="true"></span>
              </button>
              <div class="stage-action-subgroup-list" role="group" hidden
                   data-code-learner-control="recent"></div>
            </div>
            <button class="stage-action-button" type="button" disabled
                    data-code-learner-control="clear-cache">Clear cache</button>
            <button class="stage-action-button" type="button" disabled
                    data-code-learner-control="close">Deactivate</button>
          </div>
        </div>
        <form class="code-learner-section code-learner-course-form"
              data-code-learner-control="course-form">
          <button class="stage-action-stage" type="button" aria-expanded="false"
                  data-code-learner-control="learn-menu">
            <span class="stage-action-label">Learn</span>
            <span class="stage-action-chevron" aria-hidden="true"></span>
          </button>
          <div class="stage-action-list" role="group" hidden
               data-code-learner-control="learn-actions">
            <button class="stage-action-button primary" type="button"
                    data-code-learner-control="initialize">Initialize</button>
            <div class="stage-action-subgroup">
              <button class="stage-action-subgroup-trigger" type="button"
                      aria-expanded="false" disabled
                      data-code-learner-control="architecture-menu">
                <span class="stage-action-label">Architecture</span>
                <span class="stage-action-chevron" aria-hidden="true"></span>
              </button>
              <div class="stage-action-subgroup-list" role="group" hidden
                   data-code-learner-control="architecture-actions">
                <button class="stage-action-button primary" type="button" disabled
                        data-code-learner-control="architecture-start">Start lesson</button>
              </div>
            </div>
            <div class="stage-action-subgroup">
              <button class="stage-action-subgroup-trigger" type="button"
                      aria-expanded="false" disabled
                      data-code-learner-control="module-menu">
                <span class="stage-action-label">Module</span>
                <span class="stage-action-chevron" aria-hidden="true"></span>
              </button>
              <div class="stage-action-subgroup-list" role="group" hidden
                   data-code-learner-control="module-actions">
                <label class="code-learner-field"
                       data-code-learner-control="module-field">
                  <span>Module</span>
                  <select disabled
                          data-code-learner-control="module"></select>
                </label>
                <button class="stage-action-button" type="button" disabled
                        data-code-learner-control="module-start">Start</button>
              </div>
            </div>
            <div class="stage-action-subgroup">
              <button class="stage-action-subgroup-trigger" type="button"
                      aria-expanded="false" disabled
                      data-code-learner-control="function-menu">
                <span class="stage-action-label">Function</span>
                <span class="stage-action-chevron" aria-hidden="true"></span>
              </button>
              <div class="stage-action-subgroup-list" role="group" hidden
                   data-code-learner-control="function-actions">
                <label class="code-learner-field"
                       data-code-learner-control="function-field">
                  <span>Symbol</span>
                  <input type="text" list="code-learner-symbols"
                         autocomplete="off" spellcheck="false" disabled
                         data-code-learner-control="function">
                  <datalist id="code-learner-symbols"
                            data-code-learner-control="symbols"></datalist>
                </label>
                <button class="stage-action-button" type="submit" disabled
                        data-code-learner-control="function-start">Start</button>
              </div>
            </div>
            <label class="code-learner-field">
              <span>Level</span>
              <input type="text" autocomplete="off" disabled
                     data-code-learner-control="audience"
                     placeholder="Optional">
            </label>
            <button class="stage-action-button" type="button" disabled
                    data-code-learner-control="start-agent">Start tutor</button>
            <div class="code-learner-status" role="status" aria-live="polite"
                 data-code-learner-control="status"></div>
            <div class="code-learner-progress" hidden
                 data-code-learner-control="init-progress">
              <div class="code-learner-progress-track">
                <div class="code-learner-progress-fill"
                     data-code-learner-control="init-progress-fill"></div>
              </div>
              <div class="code-learner-progress-meta"
                   data-code-learner-control="init-progress-meta"></div>
              <button class="code-learner-abort" type="button"
                      data-code-learner-control="abort-initialization">Abort</button>
            </div>
            <div class="code-learner-completion" hidden role="status"
                 aria-live="polite"
                 data-code-learner-control="init-completion"></div>
          </div>
        </form>
        <div class="code-learner-section">
          <button class="stage-action-stage" type="button" aria-expanded="false"
                  data-code-learner-control="outline-menu">
            <span class="stage-action-label">Outline</span>
            <span class="stage-action-chevron" aria-hidden="true"></span>
          </button>
          <div class="stage-action-list" role="group" hidden
               data-code-learner-control="outline-actions">
            <div class="code-learner-outline"
                 data-code-learner-control="outline"></div>
          </div>
        </div>
      </section>
    `;
    nav = {
      projectMenu: control(container, "project-menu"),
      projectActions: control(container, "project-actions"),
      openProject: control(container, "open-project"),
      workspace: control(container, "workspace"),
      recentMenu: control(container, "recent-projects-menu"),
      clearCache: control(container, "clear-cache"),
      close: control(container, "close"),
      recent: control(container, "recent"),
      form: control(container, "course-form"),
      learnMenu: control(container, "learn-menu"),
      learnActions: control(container, "learn-actions"),
      initialize: control(container, "initialize"),
      architectureMenu: control(container, "architecture-menu"),
      architectureActions: control(container, "architecture-actions"),
      architectureStart: control(container, "architecture-start"),
      moduleMenu: control(container, "module-menu"),
      moduleActions: control(container, "module-actions"),
      moduleField: control(container, "module-field"),
      module: control(container, "module"),
      moduleStart: control(container, "module-start"),
      functionMenu: control(container, "function-menu"),
      functionActions: control(container, "function-actions"),
      functionField: control(container, "function-field"),
      function: control(container, "function"),
      functionStart: control(container, "function-start"),
      symbols: control(container, "symbols"),
      audience: control(container, "audience"),
      startAgent: control(container, "start-agent"),
      status: control(container, "status"),
      initProgress: control(container, "init-progress"),
      initProgressFill: control(container, "init-progress-fill"),
      initProgressMeta: control(container, "init-progress-meta"),
      abortInitialization: control(container, "abort-initialization"),
      initCompletion: control(container, "init-completion"),
      outlineMenu: control(container, "outline-menu"),
      outlineActions: control(container, "outline-actions"),
      outline: control(container, "outline"),
    };
    nav.projectMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("project", true),
    );
    nav.learnMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("learn", true),
    );
    nav.outlineMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("outline", true),
    );
    nav.recentMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("recent"),
    );
    nav.architectureMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("architecture"),
    );
    nav.moduleMenu.addEventListener("click", () => toggleNavigationGroup("module"));
    nav.functionMenu.addEventListener(
      "click",
      () => toggleNavigationGroup("function"),
    );
    nav.openProject.addEventListener("click", () => {
      runtime.modules.invoke("file-browser", "openProjectBrowser", "open", true);
    });
    nav.workspace.addEventListener("click", () => runtime.workspaces.openSelector());
    nav.clearCache.addEventListener("click", () => {
      clearCourseCache().catch((error) => {
        setStatus(error.message || String(error), "error");
      });
    });
    nav.close.addEventListener("click", () => runtime.project.deactivate());
    nav.initialize.addEventListener("click", () => {
      initializeCodeLearner().catch((error) => {
        setStatus(error.message || String(error), "error");
      });
    });
    nav.abortInitialization.addEventListener("click", () => {
      abortInitialization().catch((error) => {
        setStatus(error.message || String(error), "error");
      });
    });
    nav.architectureStart.addEventListener("click", () => {
      generateCourse({ mode: "architecture" }).catch((error) => {
        setStatus(error.message || String(error), "failed");
      });
    });
    nav.moduleStart.addEventListener("click", () => {
      generateCourse({ mode: "module" }).catch((error) => {
        setStatus(error.message || String(error), "failed");
      });
    });
    nav.form.addEventListener("submit", (event) => {
      event.preventDefault();
      generateCourse({ mode: "function" }).catch((error) => {
        setStatus(error.message || String(error), "failed");
      });
    });
    nav.startAgent.addEventListener("click", () => {
      startTutor(runtimeApi).catch((error) => {
        setStatus(error.message || String(error), "error");
      });
    });
    const debouncedSymbolLoad = debounce(loadMatchingSymbols, 160);
    nav.function.addEventListener("input", () => {
      renderNavigationState();
      debouncedSymbolLoad();
    });
    nav.module.addEventListener("change", () => {
      selectedModuleTarget = nav.module.value.trim();
      renderNavigationState();
    });
    renderNavigationState();
  }

  function refreshNavigation(runtime) {
    bindRuntime(runtime);
    renderNavigationState();
  }

  function control(container, name) {
    return container.querySelector(`[data-code-learner-control="${name}"]`);
  }

  function toggleNavigationGroup(group, activate = false) {
    if (activate) {
      activeNavigationGroup = group;
    }
    navigationExpanded[group] = !navigationExpanded[group];
    renderNavigationState();
  }

  function applyNavigationGroup(button, list, expanded) {
    if (!button || !list) {
      return;
    }
    button.classList.toggle("expanded", expanded);
    button.setAttribute("aria-expanded", expanded ? "true" : "false");
    list.hidden = !expanded;
  }

  function renderNavigationState() {
    if (!nav.form) {
      return;
    }
    const hasProject = Boolean(activeProjectRoot || activationRoot);
    const walkthrough = learnerState.currentWalkthrough;
    const initialized = learnerInitialized();
    const initializing = initializationRunning();
    const modules = learnerModules();
    const symbols = learnerSymbols();
    applyNavigationGroup(nav.projectMenu, nav.projectActions, navigationExpanded.project);
    applyNavigationGroup(
      nav.learnMenu,
      nav.learnActions,
      hasProject && navigationExpanded.learn,
    );
    applyNavigationGroup(
      nav.recentMenu,
      nav.recent,
      navigationExpanded.recent,
    );
    applyNavigationGroup(
      nav.architectureMenu,
      nav.architectureActions,
      initialized && navigationExpanded.architecture,
    );
    applyNavigationGroup(
      nav.moduleMenu,
      nav.moduleActions,
      initialized && navigationExpanded.module,
    );
    applyNavigationGroup(
      nav.functionMenu,
      nav.functionActions,
      initialized && navigationExpanded.function,
    );
    applyNavigationGroup(
      nav.outlineMenu,
      nav.outlineActions,
      Boolean(walkthrough) && navigationExpanded.outline,
    );
    nav.projectMenu.classList.toggle("active", activeNavigationGroup === "project");
    nav.learnMenu.classList.toggle("active", activeNavigationGroup === "learn");
    nav.outlineMenu.classList.toggle(
      "active",
      activeNavigationGroup === "outline" && Boolean(walkthrough),
    );
    nav.close.disabled = !Boolean(activationRoot);
    nav.learnMenu.disabled = !hasProject;
    nav.clearCache.disabled = !hasProject || initializing || !initialized;
    nav.initialize.disabled = !hasProject || initializing;
    nav.architectureMenu.disabled = initializing || !initialized;
    nav.architectureStart.disabled = initializing || !initialized;
    nav.moduleMenu.disabled = initializing || !initialized;
    nav.module.disabled = initializing || !initialized || modules.length === 0;
    nav.moduleStart.disabled =
      initializing || !initialized || modules.length === 0 || !nav.module.value.trim();
    nav.functionMenu.disabled = initializing || !initialized;
    nav.function.disabled = initializing || !initialized;
    nav.functionStart.disabled =
      initializing || !initialized || !nav.function.value.trim();
    nav.audience.disabled = initializing || !initialized;
    nav.startAgent.disabled = initializing || !hasProject || !walkthrough;
    nav.outlineMenu.disabled = !Boolean(walkthrough);
    renderInitializationProgress();
    renderModuleOptions(modules, initialized);
    renderSymbolOptions(symbols);
    renderRecentProjects();
    renderOutline();
    if (!hasProject) {
      setStatus("No project active.");
    } else if (initializing) {
      setStatus("");
    } else if (!initialized) {
      setStatus("Initialize learning context.");
    } else if (!walkthrough) {
      setStatus(`Project: ${basename(activeProjectRoot || activationRoot)}`);
    }
  }

  function learnerInitialized() {
    return learnerState.initialized;
  }

  function initializationRunning() {
    const status = initializationState && initializationState.status;
    return status === "queued" || status === "running" || status === "aborting";
  }

  function backgroundGenerationRunning() {
    return Boolean(
      learnerState.backgroundModules
      && learnerState.backgroundModules.status === "running"
    );
  }

  function initializationFailed() {
    return initializationState && initializationState.status === "failed";
  }

  function applyInitializationPayload(payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    if (payload.initialization && typeof payload.initialization === "object") {
      initializationState = payload.initialization;
    }
    if (payload.code_learner) {
      applyLearnerPayload(payload.code_learner);
    }
  }

  function formatInitializationStatus(initialization) {
    if (!initialization) {
      return "Initializing AI course material...";
    }
    const percent = Number(initialization.percent || 0);
    const message = String(initialization.message || "Initializing AI course material.");
    return `${percent}% ${message}`;
  }

  function renderInitializationProgress() {
    if (!nav.initProgress || !nav.initProgressFill || !nav.initProgressMeta) {
      return;
    }
    const show = initializationRunning() || initializationFailed();
    nav.initProgress.hidden = !show;
    nav.abortInitialization.hidden = !initializationRunning();
    nav.abortInitialization.disabled =
      !initializationRunning() || initializationState.status === "aborting";
    if (!show) {
      nav.initProgressFill.style.width = "0%";
      nav.initProgressMeta.textContent = "";
    } else {
      const percent = Math.max(0, Math.min(100, Number(initializationState.percent || 0)));
      nav.initProgressFill.style.width = `${percent}%`;
      nav.initProgressMeta.textContent = initializationFailed()
        ? String(initializationState.error || initializationState.message || "Initialization failed.")
        : formatInitializationStatus(initializationState);
    }
    renderInitializationCompletion();
  }

  function renderInitializationCompletion() {
    if (!nav.initCompletion) {
      return;
    }
    const initializationStatus = String(
      initializationState && initializationState.status || "",
    );
    const priorCompletionApplies =
      !initializationRunning() && initializationStatus !== "aborted";
    const terminal = String(
      initializationState && initializationState.completion_status
      || priorCompletionApplies && learnerState.completionStatus
      || "",
    );
    nav.initCompletion.hidden = !terminal;
    nav.initCompletion.dataset.kind = terminal;
    if (!terminal) {
      nav.initCompletion.textContent = "";
      return;
    }
    const warnings = Number(
      initializationState && initializationState.warning_count
      || learnerState.warningCount
      || 0,
    );
    const failedScope = String(
      initializationState && initializationState.failed_scope
      || learnerState.failedScope
      || "",
    );
    const recovery = String(
      initializationState && initializationState.recovery_action
      || learnerState.recoveryAction
      || "",
    );
    const background = initializationState && initializationState.background_modules
      || learnerState.backgroundModules;
    const moduleStatus = background && Number(background.total || 0) > 0
      ? ` · Modules ${Number(background.ready || 0)}/${Number(background.total || 0)}`
        + (Number(background.failed || 0) ? `, ${Number(background.failed)} failed` : "")
      : "";
    if (terminal === "complete_with_warnings") {
      nav.initCompletion.textContent = `Complete with warnings (${warnings})${moduleStatus}`;
    } else if (terminal === "failed") {
      const scope = failedScope ? ` at ${failedScope.replaceAll("_", " ")}` : "";
      nav.initCompletion.textContent = `Failed${scope}${recovery ? `: ${recovery}` : ""}`;
    } else {
      nav.initCompletion.textContent = `Architecture ready${moduleStatus}`;
    }
  }

  function publishInitializationProgress(initialization = initializationState) {
    if (!runtimeApi || !initialization) {
      return;
    }
    const progressEvents = Array.isArray(initialization.progress_events)
      ? initialization.progress_events
      : [];
    const entries = progressEvents
      .filter((event) => (
        !event.heartbeat && (
          !event.activity || ["status", "turn", "warning", "error"].includes(event.activity_kind)
        )
      ))
      .map((event) => ({
        text: initializationProgressEventText(event),
        className: ["warning", "error"].includes(event.activity_kind)
          ? event.activity_kind
          : "",
      }));
    runtimeApi.modules.invoke("progress", "showProgressSnapshot", {
      entries,
    });
  }

  function initializationProgressEventText(event) {
    if (event.activity) {
      const message = sanitizedInitializationProgress(event.message || "Working");
      return `[AI] ${message}\r\n`;
    }
    const percent = Math.max(0, Math.min(99, Number(event.percent || 0)));
    const phase = String(event.phase || "working").replaceAll("_", " ");
    const message = sanitizedInitializationProgress(event.message || phase);
    return `[${String(percent).padStart(2, " ")}% · ${phase}] ${message}\r\n`;
  }

  function sanitizedInitializationProgress(value) {
    const text = String(value || "")
      .split("```", 1)[0]
      .replaceAll("`", "")
      .replaceAll(/\s+/g, " ")
      .trim();
    return text.length > 200 ? `${text.slice(0, 197).trimEnd()}...` : text;
  }

  function renderRecentProjects() {
    if (!nav.recent) {
      return;
    }
    const entries = runtimeApi.recent.list();
    nav.recent.replaceChildren();
    if (entries.length === 0) {
      const empty = document.createElement("button");
      empty.type = "button";
      empty.className = "stage-action-button";
      empty.disabled = true;
      empty.textContent = "No recent";
      nav.recent.append(empty);
    } else {
      for (const recent of entries) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "stage-action-button";
        button.textContent = basename(recent.path || recent.label || "Project");
        button.title = recent.path || runtimeApi.recent.label(recent);
        button.disabled = Boolean(activationRoot);
        button.addEventListener("click", () => {
          runtimeApi.recent.open(recent).catch((error) => {
            setStatus(error.message || String(error), "error");
          });
        });
        nav.recent.append(button);
      }
    }
    const separator = document.createElement("div");
    separator.className = "stage-action-separator";
    separator.setAttribute("role", "separator");
    nav.recent.append(separator);
    const clearButton = document.createElement("button");
    clearButton.type = "button";
    clearButton.className = "stage-action-button";
    clearButton.textContent = "Clear list";
    clearButton.title = "Remove these recent projects from the list.";
    clearButton.disabled = entries.length === 0;
    clearButton.addEventListener("click", (event) => {
      event.stopPropagation();
      runtimeApi.recent.clear(entries).catch((error) => {
        setStatus(error.message || String(error), "error");
      });
    });
    nav.recent.append(clearButton);
  }

  function renderOutline() {
    if (!nav.outline) {
      return;
    }
    nav.outline.replaceChildren();
    const walkthrough = learnerState.currentWalkthrough;
    const steps = walkthroughSteps(walkthrough);
    if (!walkthrough || steps.length === 0) {
      const empty = document.createElement("button");
      empty.type = "button";
      empty.className = "stage-action-button";
      empty.disabled = true;
      empty.textContent = "No course";
      nav.outline.append(empty);
      return;
    }
    let previousLesson = "";
    for (const step of steps) {
      const lessonKey = [step.concept_title || "", step.lesson_title || ""].join("\n");
      if (lessonKey !== previousLesson) {
        appendOutlineLessonHeading(
          nav.outline,
          step.concept_title || "Course",
          step.lesson_title || "Lesson",
          Boolean(previousLesson),
        );
        previousLesson = lessonKey;
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = "stage-action-button code-learner-step-button";
      button.textContent = step.title || step.id;
      button.title = referenceLabel(step.primary_reference);
      if (step.id === walkthrough.current_step_id) {
        button.setAttribute("aria-current", "step");
      }
      button.addEventListener("click", () => {
        selectStep(step.id).catch((error) => {
          setStatus(error.message || String(error), "error");
        });
      });
      nav.outline.append(button);
    }
  }

  function appendOutlineLessonHeading(container, conceptTitle, lessonTitle, separated) {
    if (separated) {
      const separator = document.createElement("div");
      separator.className = "code-learner-outline-separator";
      separator.setAttribute("role", "separator");
      container.append(separator);
    }
    const concept = document.createElement("div");
    concept.className = "code-learner-outline-concept";
    concept.textContent = conceptTitle;
    const lesson = document.createElement("div");
    lesson.className = "code-learner-outline-lesson";
    lesson.textContent = lessonTitle;
    container.append(concept);
    if (!isOverviewLesson(lessonTitle)) {
      container.append(lesson);
    }
  }

  function renderModuleOptions(modules, initialized) {
    if (!nav.module) {
      return;
    }
    const signature = JSON.stringify({
      initialized,
      selectedModuleTarget,
      modules: modules.map((module) => [
        module.path,
        module.course_status,
      ]),
    });
    if (nav.module.dataset.signature === signature) {
      return;
    }
    nav.module.replaceChildren();
    if (!initialized) {
      nav.module.append(moduleOption("", "Initialize first"));
    } else if (modules.length === 0) {
      nav.module.append(moduleOption("", "No modules"));
    } else {
      nav.module.append(moduleOption("", "Select module"));
      for (const module of modules) {
        const target = String(module.path || "");
        nav.module.append(moduleOption(target, moduleLabel(module)));
      }
    }
    selectedModuleTarget = moduleTargetExists(selectedModuleTarget, modules)
      ? selectedModuleTarget
      : "";
    nav.module.value = selectedModuleTarget;
    nav.module.dataset.signature = signature;
    nav.moduleStart.disabled =
      !initialized || modules.length === 0 || !nav.module.value.trim();
  }

  function disabledAction(label) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "stage-action-button";
    button.disabled = true;
    button.textContent = label;
    return button;
  }

  function moduleOption(value, label) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    return option;
  }

  function moduleTargetExists(target, modules) {
    return modules.some((module) => String(module.path || "") === target);
  }

  function renderSymbolOptions(symbols) {
    if (!nav.symbols) {
      return;
    }
    nav.symbols.replaceChildren();
    for (const symbol of symbols.slice(0, 80)) {
      const option = document.createElement("option");
      option.value = String(symbol.qualified_name || symbol.name || "");
      option.label = String(symbol.file_path || "");
      nav.symbols.append(option);
    }
  }

  function moduleLabel(module) {
    const name = String(module.name || module.path || "Module");
    const status = String(module.course_status || "pending").replaceAll("_", " ");
    return `${name} - ${status}`;
  }

  function learnerModules() {
    const analysis = learnerState.analysis || {};
    return Array.isArray(analysis.modules) ? analysis.modules : [];
  }

  function learnerSymbols() {
    const analysis = learnerState.analysis || {};
    return Array.isArray(analysis.symbols) ? analysis.symbols : [];
  }

  async function loadMatchingSymbols() {
    if (!nav.function || !activeProjectRoot) {
      return;
    }
    const query = nav.function.value.trim();
    if (!query) {
      renderSymbolOptions(learnerSymbols());
      return;
    }
    const response = await runtimeApi.http.fetch(
      contextUrl(`/api/code-learner/symbols?query=${encodeURIComponent(query)}`),
      { cache: "no-store" },
    );
    const payload = await response.json().catch(() => ({ symbols: [] }));
    if (response.ok && Array.isArray(payload.symbols)) {
      renderSymbolOptions(payload.symbols);
    }
  }

  function ensureInitializationChoiceDialog() {
    if (initializationChoiceDialog) {
      return initializationChoiceDialog;
    }
    const dialog = document.createElement("dialog");
    dialog.className = (
      "ad-hoc-session-dialog code-learner-initialization-dialog"
    );
    dialog.innerHTML = `
      <form method="dialog" class="ad-hoc-session-form">
        <header class="ad-hoc-session-header">
          <div>
            <h2>Initialize Code Learner</h2>
            <p>Saved course data was found for this project.</p>
          </div>
          <button
            type="button"
            class="ad-hoc-session-close"
            aria-label="Close"
          >&times;</button>
        </header>
        <fieldset class="ad-hoc-session-options">
          <legend>Initialization</legend>
          <div class="ad-hoc-session-list">
            <label class="ad-hoc-session-option">
              <input
                type="radio"
                name="code-learner-initialization"
                value="continue"
                checked
              >
              <span class="ad-hoc-session-option-copy">
                <strong>Continue</strong>
                <span class="ad-hoc-session-details">
                  Keep saved findings and resume from the current checkpoint.
                </span>
              </span>
            </label>
            <label class="ad-hoc-session-option">
              <input
                type="radio"
                name="code-learner-initialization"
                value="replace"
              >
              <span class="ad-hoc-session-option-copy">
                <strong>Replace</strong>
                <span class="ad-hoc-session-details">
                  Clear saved course data and start analysis from the beginning.
                </span>
              </span>
            </label>
          </div>
        </fieldset>
        <footer class="ad-hoc-session-footer">
          <button type="button" class="ad-hoc-session-cancel">Cancel</button>
          <button type="submit" class="ad-hoc-session-submit">Continue</button>
        </footer>
      </form>
    `;
    document.body.append(dialog);
    initializationChoiceDialog = dialog;
    return dialog;
  }

  function chooseInitializationMode() {
    const dialog = ensureInitializationChoiceDialog();
    const form = dialog.querySelector("form");
    const options = dialog.querySelector(".ad-hoc-session-options");
    const submit = dialog.querySelector(".ad-hoc-session-submit");
    const continuing = dialog.querySelector('input[value="continue"]');
    continuing.checked = true;
    submit.textContent = "Continue";
    submit.classList.remove("code-learner-replace-action");

    return new Promise((resolve) => {
      const finish = (choice) => {
        dialog.close();
        resolve(choice);
      };
      dialog.querySelector(".ad-hoc-session-close").onclick = () => finish(null);
      dialog.querySelector(".ad-hoc-session-cancel").onclick = () => finish(null);
      dialog.oncancel = (event) => {
        event.preventDefault();
        finish(null);
      };
      options.onchange = () => {
        const selected = dialog.querySelector(
          'input[name="code-learner-initialization"]:checked',
        );
        const replacing = Boolean(selected && selected.value === "replace");
        submit.textContent = replacing ? "Replace" : "Continue";
        submit.classList.toggle("code-learner-replace-action", replacing);
      };
      form.onsubmit = (event) => {
        event.preventDefault();
        const selected = dialog.querySelector(
          'input[name="code-learner-initialization"]:checked',
        );
        finish(selected ? selected.value : "continue");
      };
      dialog.showModal();
    });
  }

  async function initializeCodeLearner() {
    if (!contextId || !(activeProjectRoot || activationRoot)) {
      return;
    }
    if (initializationRunning()) {
      pollInitializationStatus({ immediate: true }).catch((error) => {
        setStatus(error.message || String(error), "error");
      });
      return;
    }
    const statusResponse = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/init/status"),
      { cache: "no-store" },
    );
    const statusPayload = await statusResponse.json().catch(() => ({
      error: "status failed",
    }));
    if (!statusResponse.ok) {
      throw new Error(statusPayload.error || "status failed");
    }
    applyInitializationPayload(statusPayload);
    renderNavigationState();
    if (statusPayload.status === "initializing") {
      setGenerating(true);
      scheduleInitializationPoll();
      return;
    }
    let mode = "continue";
    if (
      statusPayload.initialization
      && statusPayload.initialization.choice_required
    ) {
      mode = await chooseInitializationMode();
      if (!mode) {
        return;
      }
    }
    setStatus("");
    setGenerating(true);
    runtimeApi.modules.invoke("progress", "closeProgressEventStream");
    runtimeApi.modules.invoke("progress", "showProgressSnapshot", {
      entries: [],
    });
    let payload = null;
    try {
      const response = await runtimeApi.http.fetch(
        contextUrl("/api/code-learner/init"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode }),
        },
      );
      payload = await response.json().catch(() => ({ error: "load failed" }));
      if (!response.ok) {
        throw new Error(payload.error || "load failed");
      }
    } catch (error) {
      setGenerating(false);
      throw error;
    }
    if (mode === "replace") {
      resetLearnerUi(payload);
    } else {
      applyInitializationPayload(payload);
    }
    publishInitializationProgress();
    renderNavigationState();
    if (payload.status === "initialized") {
      setGenerating(false);
      openLearnerPane({ activate: false, refresh: true });
      setInitializedStatus();
      if (backgroundGenerationRunning()) {
        scheduleInitializationPoll();
      }
      return;
    }
    if (payload.status === "failed") {
      setGenerating(false);
      setStatus(payload.initialization.error || "Initialization failed.", "error");
      return;
    }
    scheduleInitializationPoll();
    setStatus("");
  }

  async function abortInitialization() {
    if (!contextId || !initializationRunning()) {
      return;
    }
    nav.abortInitialization.disabled = true;
    const response = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/init/abort"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      },
    );
    const payload = await response.json().catch(() => ({ error: "abort failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "abort failed");
    }
    applyInitializationPayload(payload);
    publishInitializationProgress();
    renderNavigationState();
    if (payload.status === "initializing") {
      scheduleInitializationPoll();
      return;
    }
    stopInitializationPolling();
    setGenerating(false);
    setStatus("Initialization stopped. Run Initialize to resume.");
  }

  async function pollInitializationStatus(options = {}) {
    if (!contextId || !(activeProjectRoot || activationRoot)) {
      stopInitializationPolling();
      return;
    }
    if (options.immediate) {
      stopInitializationPolling();
    }
    const response = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/init/status"),
      { cache: "no-store" },
    );
    const payload = await response.json().catch(() => ({ error: "status failed" }));
    if (!response.ok) {
      stopInitializationPolling();
      setGenerating(false);
      throw new Error(payload.error || "status failed");
    }
    const wasInitialized = learnerInitialized();
    applyInitializationPayload(payload);
    publishInitializationProgress();
    renderNavigationState();
    if (payload.status === "initialized") {
      setGenerating(false);
      if (!wasInitialized) {
        openLearnerPane({ activate: false, refresh: true });
      }
      setInitializedStatus();
      if (backgroundGenerationRunning()) {
        scheduleInitializationPoll();
      } else {
        stopInitializationPolling();
      }
    } else if (payload.status === "failed") {
      stopInitializationPolling();
      setGenerating(false);
      setStatus(payload.initialization.error || "Initialization failed.", "error");
    } else if (payload.status === "initializing") {
      setGenerating(true);
      scheduleInitializationPoll();
    } else if (payload.initialization.status === "aborted") {
      stopInitializationPolling();
      setGenerating(false);
      setStatus("Initialization stopped. Run Initialize to resume.");
    } else {
      stopInitializationPolling();
      setGenerating(false);
    }
  }

  function scheduleInitializationPoll() {
    if (initializationPollTimer !== null) {
      return;
    }
    initializationPollTimer = window.setTimeout(() => {
      initializationPollTimer = null;
      pollInitializationStatus().catch((error) => {
        setGenerating(false);
        setStatus(error.message || String(error), "error");
      });
    }, INITIALIZATION_POLL_INTERVAL_MS);
  }

  function stopInitializationPolling() {
    if (initializationPollTimer !== null) {
      window.clearTimeout(initializationPollTimer);
      initializationPollTimer = null;
    }
  }

  function setInitializedStatus() {
    const analysis = learnerState.analysis || {};
    const moduleCount = Array.isArray(analysis.modules) ? analysis.modules.length : 0;
    setStatus(`Architecture ready: ${moduleCount} modules discovered.`);
  }

  async function clearCourseCache() {
    if (!activeProjectRoot && !activationRoot) {
      runtimeApi.notifications.showBlockedAction("Activate a project first.");
      return;
    }
    nav.clearCache.disabled = true;
    setStatus("Clearing generated course cache...");
    const response = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/cache/clear"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      },
    );
    const payload = await response.json().catch(() => ({ error: "clear failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "course cache clear failed");
    }
    resetLearnerUi(payload);
    const count = Number(payload.cache && payload.cache.removed_file_count || 0);
    setStatus(`Course cache cleared (${count} files). Run Initialize to rebuild.`);
  }

  function resetLearnerUi(payload) {
    learnerState = emptyLearnerState();
    learnerContext = null;
    courseMode = "architecture";
    selectedModuleTarget = "";
    navigationExpanded.architecture = false;
    navigationExpanded.module = false;
    navigationExpanded.function = false;
    navigationExpanded.outline = false;
    nav.function.value = "";
    initializationState = payload.initialization || null;
    applyLearnerPayload(payload.code_learner || {});
    renderNavigationState();
    openLearnerPane({ activate: false, refresh: true, reset: true });
  }

  async function generateCourse(options = {}) {
    if (!activeProjectRoot && !activationRoot) {
      runtimeApi.notifications.showBlockedAction("Activate a project first.");
      return;
    }
    if (!learnerInitialized()) {
      runtimeApi.notifications.showBlockedAction("Initialize learning context first.");
      return;
    }
    const mode = normalizeCourseMode(options.mode || courseMode);
    courseMode = mode;
    const target = Object.hasOwn(options, "target") ? options.target : courseTarget(mode);
    if (mode === "module") {
      selectedModuleTarget = String(target || "");
    }
    if (mode !== "architecture" && !target) {
      runtimeApi.notifications.showBlockedAction(`${modeLabel(mode)} target required.`);
      return;
    }
    setGenerating(true);
    if (mode === "function") {
      setStatus(`Generating Function course for ${target}...`, "generating");
      const buildResponse = await runtimeApi.http.fetch(
        contextUrl("/api/code-learner/course/function"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query: target,
            audience: nav.audience.value.trim(),
          }),
        },
      );
      const build = await buildResponse.json().catch(() => ({
        error: "function generation failed",
      }));
      if (!buildResponse.ok) {
        setGenerating(false);
        throw new Error(`Failed: ${build.error || "function generation failed"}`);
      }
      setStatus("Function course is ready.", "ready");
    } else {
      setStatus(`Opening ${modeLabel(mode)} course...`, "generating");
    }
    const response = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/walkthrough"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          learning_mode: mode,
          target,
          intended_audience: nav.audience.value.trim(),
        }),
      },
    ).finally(() => {
      setGenerating(false);
    });
    const payload = await response.json().catch(() => ({ error: "generation failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "generation failed");
    }
    if (payload.course_target && payload.status !== "ready") {
      const state = String(payload.course_target.status || payload.status || "queued");
      learnerState.backgroundModules = payload.background_modules || learnerState.backgroundModules;
      renderNavigationState();
      setStatus(`Module course is ${state.replaceAll("_", " ")}.`, state);
      scheduleInitializationPoll();
      return;
    }
    applyLearnerPayload(payload);
    renderNavigationState();
    openLearnerPane({ refresh: true });
    setStatus(`Ready: ${payload.walkthrough.title || "course"}`, "ready");
  }

  function setGenerating(isGenerating) {
    if (!nav.learnActions) {
      return;
    }
    const hasProject = Boolean(activeProjectRoot || activationRoot);
    const initialized = learnerInitialized();
    const busy = isGenerating || initializationRunning();
    const modules = learnerModules();
    nav.initialize.disabled = busy || !hasProject;
    nav.architectureMenu.disabled = busy || !initialized;
    nav.architectureStart.disabled = busy || !initialized;
    nav.moduleMenu.disabled = busy || !initialized;
    nav.module.disabled = busy || !initialized || modules.length === 0;
    nav.functionMenu.disabled = busy || !initialized;
    nav.function.disabled = busy || !initialized;
    nav.audience.disabled = busy || !initialized;
    nav.startAgent.disabled = busy || !hasProject || !learnerState.currentWalkthrough;
    nav.moduleStart.disabled =
      busy || !initialized || modules.length === 0 || !nav.module.value.trim();
    nav.functionStart.disabled =
      busy || !initialized || !nav.function.value.trim();
  }

  function courseTarget(mode = courseMode) {
    if (mode === "module") {
      return selectedModuleTarget;
    }
    if (mode === "function") {
      return nav.function.value.trim();
    }
    return "";
  }

  function normalizeCourseMode(mode) {
    const normalized = String(mode || "").toLowerCase();
    return Object.hasOwn(MODE_LABELS, normalized) ? normalized : "architecture";
  }

  async function selectStep(stepId) {
    const walkthrough = learnerState.currentWalkthrough;
    if (!walkthrough || !stepId) {
      return;
    }
    const response = await runtimeApi.http.fetch(
      contextUrl("/api/code-learner/walkthrough/step"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          walkthrough_id: walkthrough.id,
          step_id: stepId,
        }),
      },
    );
    const payload = await response.json().catch(() => ({ error: "step failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "step failed");
    }
    applyLearnerPayload(payload);
    renderNavigationState();
    openLearnerPane({ refresh: true });
  }

  async function startTutor(runtime, options = {}) {
    bindRuntime(runtime);
    if (!activeProjectRoot && !activationRoot) {
      runtime.notifications.showBlockedAction("Activate a project first.");
      return null;
    }
    const walkthrough = learnerState.currentWalkthrough;
    if (!walkthrough) {
      runtime.notifications.showBlockedAction("Generate a course first.");
      return null;
    }
    const agentBinary = await window.ElectroBoyAgentPaneTools.chooseAgentForLaunch(
      contextUrl, options.agentBinary || "",
    );
    if (!agentBinary) return null;
    setStatus("Starting tutor...");
    runtime.ui.setAgentInputVisible(true);
    runtime.layout.ensurePane("agent", "code-learner", "row", {
      activate: false,
      ratio: 0.34,
    });
    const response = await runtime.http.fetch(
      contextUrl("/api/code-learner/agent/start"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          walkthrough_id: walkthrough.id,
          agent_binary: agentBinary,
          ...contextOptionsFromCurrent(),
        }),
      },
    );
    const payload = await response.json().catch(() => ({ error: "start failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "start failed");
    }
    runtime.project.update(payload);
    const sessionId = payload.session_id || runtime.getState().selectedSessionId;
    if (sessionId) {
      runtime.modules.invoke("agent-sessions", "connectSessionEvents", sessionId);
      runtime.agent.sendResize();
    }
    setStatus(payload.status === "running" ? "Tutor running." : "Tutor started.");
    return payload;
  }

  function openLearnerPane(options = {}) {
    if (!runtimeApi || !runtimeApi.layout) {
      return;
    }
    runtimeApi.layout.assignPane(
      "code-learner",
      learnerPaneItem(Boolean(options.refresh), Boolean(options.reset)),
      "",
      {
        targetPane: "agent",
        direction: "row",
        ratio: 0.66,
        activate: options.activate !== false,
      },
    );
  }

  function learnerPaneItem(refresh = false, reset = false) {
    const walkthrough = learnerState.currentWalkthrough;
    return {
      id: "code-learner-main",
      kind: "code-learner",
      title: walkthrough ? walkthrough.title : "Code Learner",
      walkthroughId: walkthrough ? walkthrough.id : "",
      updatedAt: refresh ? String(Date.now()) : "",
      reset,
    };
  }

  function applyLearnerPayload(payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    if (Object.hasOwn(payload, "state_path") && !Object.hasOwn(payload, "analysis")) {
      learnerState.analysis = null;
    }
    if (Object.hasOwn(payload, "analysis")) {
      learnerState.analysis = payload.analysis;
    }
    if (Object.hasOwn(payload, "initialized")) {
      learnerState.initialized = Boolean(payload.initialized);
    }
    if (Object.hasOwn(payload, "completion_status")) {
      learnerState.completionStatus = String(payload.completion_status || "");
      learnerState.warningCount = Number(payload.warning_count || 0);
      learnerState.failedScope = String(payload.failed_scope || "");
      learnerState.recoveryAction = String(payload.recovery_action || "");
    }
    if (Object.hasOwn(payload, "background_modules")) {
      learnerState.backgroundModules = payload.background_modules || null;
    }
    if (Array.isArray(payload.walkthroughs)) {
      learnerState.walkthroughs = payload.walkthroughs;
    }
    if (Object.hasOwn(payload, "current_walkthrough")) {
      learnerState.currentWalkthrough = payload.current_walkthrough || null;
    }
    if (Object.hasOwn(payload, "walkthrough")) {
      learnerState.currentWalkthrough = payload.walkthrough || null;
    }
    syncCourseTargetFromWalkthrough();
    if (Object.hasOwn(payload, "source")) {
      learnerState.source = payload.source;
      learnerContext = payload.source ? contextFromState() : null;
    }
    if (Object.hasOwn(payload, "course_artifact")) {
      learnerState.courseArtifact = payload.course_artifact || null;
    }
    if (Object.hasOwn(payload, "course_navigation")) {
      learnerState.courseNavigation = payload.course_navigation || null;
    }
  }

  function syncCourseTargetFromWalkthrough() {
    const walkthrough = learnerState.currentWalkthrough;
    if (!walkthrough) {
      return;
    }
    courseMode = normalizeCourseMode(walkthrough.learning_mode);
    if (courseMode === "module") {
      selectedModuleTarget = String(walkthrough.mode_target || "");
    } else if (courseMode === "function" && nav.function && !nav.function.value) {
      nav.function.value = String(walkthrough.mode_target || "");
    }
  }

  function currentStep() {
    return currentStepForWalkthrough(learnerState.currentWalkthrough);
  }

  function currentStepForWalkthrough(walkthrough) {
    const steps = walkthroughSteps(walkthrough);
    if (steps.length === 0) {
      return null;
    }
    return steps.find((step) => step.id === walkthrough.current_step_id) || steps[0];
  }

  function walkthroughSteps(walkthrough) {
    return walkthrough && Array.isArray(walkthrough.steps) ? walkthrough.steps : [];
  }

  function currentStepPosition(walkthrough, stepId) {
    const steps = walkthroughSteps(walkthrough);
    const index = steps.findIndex((step) => step.id === stepId);
    return index >= 0 ? `${index + 1}/${steps.length}` : `?/${steps.length}`;
  }

  function contextFromState() {
    const walkthrough = learnerState.currentWalkthrough;
    const step = currentStep();
    const source = learnerState.source || {};
    if (!walkthrough || !step) {
      return null;
    }
    const reference = step.primary_reference || {};
    const start = Number(reference.start_line || source.active_start_line || 1);
    const end = Number(reference.end_line || source.active_end_line || start);
    return {
      workflow: WORKFLOW_ID,
      walkthrough_id: walkthrough.id || "",
      learning_mode: walkthrough.learning_mode || "",
      mode_target: walkthrough.mode_target || "",
      step_id: step.id || "",
      step_title: step.title || "",
      step_position: currentStepPosition(walkthrough, step.id),
      file_path: reference.file_path || source.path || "",
      start_line: start,
      end_line: end,
      symbol: reference.symbol || "",
      selected_file_path: "",
      selected_start_line: null,
      selected_end_line: null,
      visible_start_line: source.window_start_line || null,
      visible_end_line: source.window_end_line || null,
      source_excerpt: excerptFromSource(source, start, end),
    };
  }

  function contextOptionsFromCurrent() {
    const context = learnerContext || contextFromState() || {};
    return {
      selected_file_path: context.selected_file_path || "",
      selected_start_line: context.selected_start_line || null,
      selected_end_line: context.selected_end_line || null,
      visible_start_line: context.visible_start_line || null,
      visible_end_line: context.visible_end_line || null,
    };
  }

  async function preparePrompt(runtime, message) {
    bindRuntime(runtime);
    await tutorContextWrite;
    return message;
  }

  function persistTutorContext(context) {
    if (!runtimeApi || !context || !context.walkthrough_id) {
      return tutorContextWrite;
    }
    tutorContextWrite = tutorContextWrite.catch(() => null).then(async () => {
      const response = await runtimeApi.http.fetch(
        contextUrl("/api/code-learner/context"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            walkthrough_id: context.walkthrough_id,
            selected_file_path: context.selected_file_path || "",
            selected_start_line: context.selected_start_line || null,
            selected_end_line: context.selected_end_line || null,
            visible_start_line: context.visible_start_line || null,
            visible_end_line: context.visible_end_line || null,
          }),
        },
      );
      const payload = await response.json().catch(() => ({ error: "context failed" }));
      if (!response.ok) {
        throw new Error(payload.error || "context failed");
      }
      return payload;
    });
    return tutorContextWrite;
  }

  function handleWindowMessage(runtime, data) {
    bindRuntime(runtime);
    if (!data || typeof data !== "object") {
      return false;
    }
    if (data.type === "electroboy-code-learner-context") {
      learnerContext = data.context || null;
      if (learnerContext && learnerContext.step_id && learnerState.currentWalkthrough) {
        learnerState.currentWalkthrough.current_step_id = learnerContext.step_id;
        renderNavigationState();
      }
      persistTutorContext(learnerContext).catch((error) => {
        setStatus(error.message || String(error), "error");
      });
      return true;
    }
    if (data.type === "electroboy-code-learner-start-agent") {
      startTutor(runtime).catch((error) => {
        setStatus(error.message || String(error), "error");
      });
      return true;
    }
    if (data.type === "electroboy-code-learner-course-artifact") {
      applyLearnerPayload(data.payload || {});
      return true;
    }
    return false;
  }

  function renderProjectStatus(runtime) {
    bindRuntime(runtime);
    const walkthrough = learnerState.currentWalkthrough;
    const lines = [];
    if (activeProjectRoot) {
      lines.push(`Project: ${activeProjectRoot}`);
    }
    if (walkthrough) {
      lines.push(`Course: ${walkthrough.title}`);
      lines.push(`Mode: ${modeLabel(walkthrough.learning_mode)}`);
      const step = currentStep();
      if (step) {
        lines.push(`Step: ${currentStepPosition(walkthrough, step.id)} ${step.title}`);
      }
    }
    runtime.project.renderStatus(lines.length ? lines : ["No project active."]);
  }

  function setStatus(message, kind = "") {
    if (!nav.status) {
      return;
    }
    nav.status.textContent = message || "";
    nav.status.dataset.kind = kind;
  }

  function referenceLabel(reference) {
    const path = String(reference && reference.file_path || "").trim();
    if (!path) {
      return "";
    }
    const start = reference.start_line;
    const end = reference.end_line;
    if (start === null || start === undefined || start === "") {
      return path;
    }
    if (end === null || end === undefined || end === "" || end === start) {
      return `${path}:${start}`;
    }
    return `${path}:${start}-${end}`;
  }

  function excerptFromSource(source, startLine, endLine) {
    const lines = source && Array.isArray(source.lines) ? source.lines : [];
    return lines
      .filter((line) => {
        const number = Number(line.number || 0);
        return number >= startLine && number <= endLine;
      })
      .map((line) => `${line.number}: ${line.text || ""}`)
      .join("\n");
  }

  function debounce(callback, delay) {
    let timer = null;
    return (...args) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => callback(...args), delay);
    };
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function highlightCodeLine(text, language) {
    const keywords = new Set(KEYWORDS[language] || []);
    const matcher = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[^\n]*|\/\/[^\n]*|\b\d+(?:\.\d+)?\b|\b[A-Za-z_$][\w$]*\b)/g;
    let cursor = 0;
    let html = "";
    String(text ?? "").replace(matcher, (match, _token, offset) => {
      html += escapeHtml(String(text ?? "").slice(cursor, offset));
      html += highlightedToken(match, keywords);
      cursor = offset + match.length;
      return match;
    });
    html += escapeHtml(String(text ?? "").slice(cursor));
    return html || " ";
  }

  function highlightedToken(token, keywords) {
    if (/^(#|\/\/)/.test(token)) {
      return `<span class="tok-comment">${escapeHtml(token)}</span>`;
    }
    if (/^("|')/.test(token)) {
      return `<span class="tok-string">${escapeHtml(token)}</span>`;
    }
    if (/^\d/.test(token)) {
      return `<span class="tok-number">${escapeHtml(token)}</span>`;
    }
    if (keywords.has(token)) {
      return `<span class="tok-keyword">${escapeHtml(token)}</span>`;
    }
    return escapeHtml(token);
  }

  function mountPane(options) {
    const host = options.host;
    const state = {
      host,
      toolbarHost: options.toolbarHost || null,
      toolsController: options.toolsController || null,
      fontControl: options.fontControl || null,
      canPop: options.canPop !== false,
      popOut: options.popOut || (() => {}),
      setTitle: options.setTitle || (() => {}),
      contextUrl: options.contextUrl,
      postMessage: options.postMessage || (() => {}),
      walkthrough: null,
      source: null,
      analysis: null,
      initialization: null,
      busy: false,
      error: "",
      selectedStartLine: null,
      selectedEndLine: null,
      lastSelectedLine: null,
      pendingActiveScroll: false,
      activeReferenceKey: "",
      toolbarControls: null,
      toolControls: null,
      courseArtifact: null,
      courseNavigation: null,
      loadSequence: 0,
      splitRatio: loadPaneSplitRatio(),
    };

    host.classList.add("code-learner-pane-host");
    mountPaneToolbar(state);
    mountPaneTools(state);
    renderPane(state);
    loadPaneState(state);
    return {
      refresh: () => loadPaneState(state),
      reset: () => resetPaneState(state),
    };
  }

  function resetPaneState(state) {
    state.loadSequence += 1;
    state.walkthrough = null;
    state.source = null;
    state.analysis = null;
    state.courseArtifact = null;
    state.courseNavigation = null;
    state.selectedStartLine = null;
    state.selectedEndLine = null;
    state.lastSelectedLine = null;
    state.pendingActiveScroll = false;
    state.activeReferenceKey = "";
    state.busy = false;
    state.error = "";
    renderPane(state);
  }

  function mountPaneToolbar(state) {
    if (!state.toolbarHost) {
      return;
    }
    const controls = document.createElement("div");
    controls.className = "code-learner-pane-toolbar-actions";
    controls.dataset.codeLearnerPaneToolbar = "";
    controls.innerHTML = `
      <button class="back" type="button"
              data-code-learner-toolbar="back">Back</button>
      <button class="previous" type="button"
              data-code-learner-toolbar="prev">Previous</button>
      <button class="next" type="button"
              data-code-learner-toolbar="next">Next</button>
    `;
    state.toolbarHost.prepend(controls);
    state.toolbarControls = {
      back: controls.querySelector('[data-code-learner-toolbar="back"]'),
      prev: controls.querySelector('[data-code-learner-toolbar="prev"]'),
      next: controls.querySelector('[data-code-learner-toolbar="next"]'),
    };
    state.toolbarControls.back.addEventListener(
      "click",
      () => navigatePaneCourse(state, "back"),
    );
    state.toolbarControls.prev.addEventListener(
      "click",
      () => selectAdjacentPaneStep(state, -1),
    );
    state.toolbarControls.next.addEventListener(
      "click",
      () => selectAdjacentPaneStep(state, 1),
    );
  }

  function mountPaneTools(state) {
    if (!state.toolsController) {
      return;
    }
    const view = state.toolsController.addSection("code-learner-view", "View");
    if (state.fontControl) {
      state.fontControl.hidden = false;
      state.fontControl.classList.add("pane-tool-font-row");
      view.append(state.fontControl);
    }
    const actions = state.toolsController.addSection(
      "code-learner-actions",
      "Actions",
    );
    const refresh = paneToolButton("Refresh lesson", () => loadPaneState(state));
    const tutor = paneToolButton("Start tutor", () => {
      notifyPaneContext(state);
      state.postMessage({ type: "electroboy-code-learner-start-agent" });
    });
    const popOut = paneToolButton("Pop out", () => state.popOut());
    popOut.hidden = !state.canPop;
    actions.append(refresh, tutor, popOut);
    state.toolControls = { refresh, tutor, popOut };
  }

  function paneToolButton(label, action, className = "") {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.className = `code-learner-tool-action ${className}`.trim();
    button.addEventListener("click", action);
    return button;
  }

  function updatePaneToolbar(state) {
    const walkthrough = state.walkthrough;
    const current = currentPaneStep(state);
    const steps = walkthroughSteps(walkthrough);
    const index = current ? steps.findIndex((step) => step.id === current.id) : -1;
    state.setTitle(walkthrough ? walkthrough.title : "Code Learner");
    if (!state.toolbarControls) {
      return;
    }
    state.toolbarControls.prev.disabled = state.busy || index <= 0;
    state.toolbarControls.next.disabled =
      state.busy || index < 0 || index >= steps.length - 1;
    state.toolbarControls.back.disabled =
      state.busy || !Boolean(walkthrough && walkthrough.can_go_back);
    if (state.toolControls) {
      state.toolControls.tutor.disabled = state.busy || !walkthrough;
      state.toolControls.refresh.disabled = state.busy;
    }
  }

  function selectAdjacentPaneStep(state, offset) {
    const steps = walkthroughSteps(state.walkthrough);
    const current = currentPaneStep(state);
    const index = current ? steps.findIndex((step) => step.id === current.id) : -1;
    const next = steps[index + offset];
    if (next) {
      selectPaneStep(state, next.id);
    }
  }

  async function loadPaneState(state) {
    const sequence = ++state.loadSequence;
    state.busy = true;
    state.error = "";
    renderPane(state);
    try {
      const response = await fetch(
        state.contextUrl("/api/code-learner/init/status"),
        { cache: "no-store" },
      );
      const payload = await response.json().catch(() => ({ error: "load failed" }));
      if (!response.ok) {
        throw new Error(payload.error || "load failed");
      }
      if (sequence !== state.loadSequence) {
        return;
      }
      if (payload.initialization) {
        state.initialization = payload.initialization;
      }
      applyPanePayload(state, payload.code_learner || payload);
    } catch (error) {
      if (sequence === state.loadSequence) {
        state.error = error.message || String(error);
      }
    } finally {
      if (sequence === state.loadSequence) {
        state.busy = false;
        renderPane(state);
        notifyPaneContext(state);
      }
    }
  }

  function applyPanePayload(state, payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    if (Object.hasOwn(payload, "state_path")) {
      state.analysis = null;
      state.walkthrough = null;
      state.source = null;
      state.courseArtifact = null;
      state.courseNavigation = null;
    }
    if (Object.hasOwn(payload, "analysis")) {
      state.analysis = payload.analysis || null;
    }
    if (payload.initialization) {
      state.initialization = payload.initialization;
    }
    if (Object.hasOwn(payload, "current_walkthrough")) {
      state.walkthrough = payload.current_walkthrough || null;
    }
    if (Object.hasOwn(payload, "walkthrough")) {
      state.walkthrough = payload.walkthrough || null;
    }
    if (Object.hasOwn(payload, "source")) {
      state.source = payload.source || null;
      state.selectedStartLine = null;
      state.selectedEndLine = null;
      state.lastSelectedLine = null;
      state.pendingActiveScroll = Boolean(state.source);
    }
    if (Object.hasOwn(payload, "course_artifact")) {
      state.courseArtifact = payload.course_artifact || null;
    }
    if (Object.hasOwn(payload, "course_navigation")) {
      state.courseNavigation = payload.course_navigation || null;
    }
    if (
      Object.hasOwn(payload, "walkthrough") ||
      Object.hasOwn(payload, "current_walkthrough") ||
      Object.hasOwn(payload, "source")
    ) {
      syncActivePaneReference(state);
    }
  }

  function renderPane(state) {
    const renderStarted = window.performance.now();
    const walkthrough = state.walkthrough;
    const step = currentPaneStep(state);
    state.host.innerHTML = `
      <article class="code-learner-pane">
        <div class="code-learner-pane-grid">
          <section class="code-learner-code-surface">
            ${renderPaneSource(state)}
          </section>
          <div class="code-learner-pane-divider" role="separator" tabindex="0"
               aria-label="Resize code and lesson panes"
               data-code-learner-pane-divider></div>
          <section class="code-learner-slide">
            ${renderPaneSlide(state, step)}
          </section>
        </div>
      </article>
    `;
    applyPaneSplit(state);
    bindPaneEvents(state);
    updatePaneToolbar(state);
    scrollToActivePaneLine(state);
    renderMermaidDiagrams(state.host);
    state.host.dataset.renderMilliseconds = (
      window.performance.now() - renderStarted
    ).toFixed(2);
  }

  function scrollToActivePaneLine(state) {
    if (!state.pendingActiveScroll) {
      return;
    }
    state.pendingActiveScroll = false;
    window.requestAnimationFrame(() => {
      const activeLine = state.host.querySelector(".code-learner-code-line.active");
      if (activeLine) {
        activeLine.scrollIntoView({ block: "center", inline: "nearest" });
      }
    });
  }

  function currentPaneStep(state) {
    return currentStepForWalkthrough(state.walkthrough);
  }

  function paneInitializationRunning(state) {
    const status = state.initialization && state.initialization.status;
    return status === "queued" || status === "running";
  }

  function renderPaneSource(state) {
    const source = state.source || {};
    const lines = Array.isArray(source.lines) ? source.lines : [];
    if (state.busy) {
      return `<div class="code-learner-empty">Loading source</div>`;
    }
    if (state.error) {
      return `<div class="code-learner-empty">${escapeHtml(state.error)}</div>`;
    }
    if (paneInitializationRunning(state)) {
      return `<div class="code-learner-empty">${escapeHtml(formatInitializationStatus(state.initialization))}</div>`;
    }
    if (!lines.length) {
      return `<div class="code-learner-empty">No source selected</div>`;
    }
    const language = source.language || "plain";
    return `
      <div class="code-learner-code-header">
        <span>${escapeHtml(source.path || "")}</span>
        <span>${escapeHtml(language)}</span>
      </div>
      <div class="code-learner-code-lines" role="list">
        ${lines.map((line) => renderPaneLine(state, line, language)).join("")}
      </div>
    `;
  }

  function renderPaneLine(state, line, language) {
    const number = Number(line.number || 0);
    const selected = lineSelected(state, number);
    const active = Boolean(line.active);
    return `
      <button class="code-learner-code-line${active ? " active" : ""}${selected ? " selected" : ""}"
              type="button" data-line="${number}" role="listitem">
        <span class="code-learner-line-number">${number}</span>
        <code>${highlightCodeLine(line.text || "", language)}</code>
      </button>
    `;
  }

  function lineSelected(state, number) {
    if (state.selectedStartLine === null || state.selectedEndLine === null) {
      return false;
    }
    return number >= state.selectedStartLine && number <= state.selectedEndLine;
  }

  function renderPaneSlide(state, step) {
    if (!state.walkthrough || !step) {
      return `
        <div class="code-learner-empty">
          <strong>${escapeHtml(paneInitializationRunning(state) ? "Initializing" : "No course loaded")}</strong>
        </div>
      `;
    }
    return `
      <div class="code-learner-slide-copy">
        <div class="code-learner-slide-kicker">
          ${escapeHtml(currentStepPosition(state.walkthrough, step.id))}
          ${escapeHtml(modeLabel(state.walkthrough.learning_mode))}
        </div>
        <div class="code-learner-slide-location">
          ${escapeHtml(courseLocationLabel(step))}
        </div>
        <h1>${escapeHtml(step.title || "Step")}</h1>
        <div class="code-learner-slide-body">
          ${step.explanation_html || ""}
        </div>
        ${renderSourceReferences(state, step)}
        ${renderDeepDiveActions(step)}
      </div>
    `;
  }

  function renderMermaidDiagrams(host) {
    if (!window.ElectroBoyMermaid) {
      return;
    }
    window.ElectroBoyMermaid.render(host);
  }

  function courseLocationLabel(step) {
    const concept = String(step && step.concept_title || "").trim();
    const lesson = String(step && step.lesson_title || "").trim();
    if (isOverviewLesson(lesson)) {
      return concept;
    }
    return [concept, lesson].filter(Boolean).join(": ");
  }

  function isOverviewLesson(title) {
    return String(title || "").trim().toLowerCase() === "overview";
  }

  function sourceReferences(step) {
    if (step && Array.isArray(step.source_references)) {
      return step.source_references.filter((reference) => referenceLabel(reference));
    }
    if (!step) {
      return [];
    }
    return [
      step.primary_reference,
      ...(Array.isArray(step.secondary_references) ? step.secondary_references : []),
    ].filter((reference) => referenceLabel(reference));
  }

  function referenceKey(reference) {
    if (!referenceLabel(reference)) {
      return "";
    }
    return [
      reference.file_path || "",
      reference.start_line ?? "",
      reference.end_line ?? "",
      reference.symbol || "",
    ].join(":");
  }

  function referenceMatchesSource(reference, source) {
    if (!reference || !source || reference.file_path !== source.path) {
      return false;
    }
    const sourceStart = Number(source.active_start_line || 0);
    const sourceEnd = Number(source.active_end_line || sourceStart);
    const referenceStart = Number(reference.start_line || 0);
    const referenceEnd = Number(reference.end_line || referenceStart);
    return !sourceStart || (
      sourceStart === referenceStart && sourceEnd === referenceEnd
    );
  }

  function syncActivePaneReference(state) {
    const references = sourceReferences(currentPaneStep(state));
    const match = references.find((reference) => (
      referenceMatchesSource(reference, state.source)
    ));
    state.activeReferenceKey = referenceKey(match || references[0] || {});
  }

  function activePaneReference(state, step) {
    const references = sourceReferences(step);
    return references.find((reference) => (
      referenceKey(reference) === state.activeReferenceKey
    )) || references.find((reference) => (
      referenceMatchesSource(reference, state.source)
    )) || references[0] || {};
  }

  function renderSourceReferences(state, step) {
    const references = sourceReferences(step);
    if (!references.length) {
      return "";
    }
    const activeKey = referenceKey(activePaneReference(state, step));
    return `
      <div class="code-learner-references" role="group" aria-label="Slide sources">
        ${references.map((reference, index) => {
          const key = referenceKey(reference);
          const detail = String(reference.label || reference.symbol || "").trim();
          return `
            <span class="code-learner-reference-group">
              <button class="code-learner-reference${key === activeKey ? " active" : ""}"
                      type="button" aria-pressed="${key === activeKey}"
                      data-code-learner-source-reference="${index}"
                      title="${escapeHtml(detail || referenceLabel(reference))}">
                ${escapeHtml(referenceLabel(reference))}
              </button>
              <button class="code-learner-reference-ide" type="button"
                      data-code-learner-open-ide="${index}"
                      title="Open in IDE" aria-label="Open ${escapeHtml(referenceLabel(reference))} in IDE">↗</button>
            </span>
          `;
        }).join("")}
      </div>
    `;
  }

  function renderDeepDiveActions(step) {
    const targets = Array.isArray(step.deep_dive_ids) ? step.deep_dive_ids : [];
    if (!targets.length) {
      return "";
    }
    return `
      <div class="code-learner-deep-dives">
        ${targets.map((target) => `
          <button type="button" data-code-learner-deep-dive="${escapeHtml(target)}">
            Deep Dive: ${escapeHtml(deepDiveLabel(target))}
          </button>
        `).join("")}
      </div>
    `;
  }

  function deepDiveLabel(target) {
    const value = String(target || "");
    const separator = value.startsWith("course:") ? ":" : ".";
    const parts = value.split(separator);
    return parts.slice(2).join(separator) || target;
  }

  function bindPaneEvents(state) {
    const divider = state.host.querySelector("[data-code-learner-pane-divider]");
    if (divider) {
      divider.addEventListener("pointerdown", (event) => {
        startPaneSplitResize(state, divider, event);
      });
      divider.addEventListener("keydown", (event) => {
        resizePaneSplitWithKeyboard(state, event);
      });
      divider.addEventListener("dblclick", () => {
        setPaneSplitRatio(state, DEFAULT_PANE_SPLIT_RATIO, true);
      });
    }
    state.host.querySelectorAll(".code-learner-code-line").forEach((line) => {
      line.addEventListener("click", (event) => {
        selectPaneLine(state, Number(line.dataset.line || "0"), event.shiftKey);
      });
    });
    state.host.querySelectorAll("[data-code-learner-source-reference]").forEach(
      (button) => {
        button.addEventListener("click", () => {
          selectPaneReference(
            state,
            Number(button.dataset.codeLearnerSourceReference || "0"),
          );
        });
      },
    );
    state.host.querySelectorAll("[data-code-learner-open-ide]").forEach((button) => {
      button.addEventListener("click", async () => {
        const references = sourceReferences(currentPaneStep(state));
        const reference = references[
          Number(button.dataset.codeLearnerOpenIde || "0")
        ];
        if (!reference || !window.ElectroBoyIDE) return;
        button.disabled = true;
        try {
          await window.ElectroBoyIDE.openLocation(
            state.contextUrl,
            {
              path: reference.file_path,
              line: reference.start_line,
              end_line: reference.end_line,
              symbol: reference.symbol || null,
            },
            {
              openPane: () => state.postMessage?.({
                type: "electroboy:pane-open-kind",
                kind: "ide",
              }),
            },
          );
        } catch (error) {
          state.error = error.message || String(error);
          renderPane(state);
        } finally {
          button.disabled = false;
        }
      });
    });
    state.host.querySelectorAll("[data-code-learner-deep-dive]").forEach((button) => {
      button.addEventListener("click", () => {
        navigatePaneCourse(
          state,
          "deep-dive",
          button.dataset.codeLearnerDeepDive || "",
        );
      });
    });
  }

  function loadPaneSplitRatio() {
    try {
      const stored = Number(window.localStorage.getItem(PANE_SPLIT_STORAGE_KEY));
      return Number.isFinite(stored)
        ? clampPaneSplitRatio(stored)
        : DEFAULT_PANE_SPLIT_RATIO;
    } catch (_error) {
      return DEFAULT_PANE_SPLIT_RATIO;
    }
  }

  function savePaneSplitRatio(ratio) {
    try {
      window.localStorage.setItem(PANE_SPLIT_STORAGE_KEY, String(ratio));
    } catch (_error) {
      // Storage may be unavailable in private or embedded browser contexts.
    }
  }

  function clampPaneSplitRatio(value) {
    return Math.max(0.2, Math.min(0.8, Number(value) || DEFAULT_PANE_SPLIT_RATIO));
  }

  function paneSplitIsHorizontal() {
    return window.matchMedia("(max-width: 860px)").matches;
  }

  function applyPaneSplit(state) {
    const grid = state.host.querySelector(".code-learner-pane-grid");
    const divider = state.host.querySelector("[data-code-learner-pane-divider]");
    if (!grid || !divider) {
      return;
    }
    const ratio = clampPaneSplitRatio(state.splitRatio);
    state.splitRatio = ratio;
    grid.style.setProperty("--code-learner-pane-split", `${ratio * 100}%`);
    divider.setAttribute(
      "aria-orientation",
      paneSplitIsHorizontal() ? "horizontal" : "vertical",
    );
    divider.setAttribute("aria-valuemin", "20");
    divider.setAttribute("aria-valuemax", "80");
    divider.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
  }

  function setPaneSplitRatio(state, ratio, persist = false) {
    state.splitRatio = clampPaneSplitRatio(ratio);
    applyPaneSplit(state);
    if (persist) {
      savePaneSplitRatio(state.splitRatio);
    }
  }

  function startPaneSplitResize(state, divider, event) {
    if (event.button !== 0) {
      return;
    }
    event.preventDefault();
    const pointerId = event.pointerId;
    const grid = divider.parentElement;
    divider.setPointerCapture(pointerId);
    divider.classList.add("resizing");
    const update = (moveEvent) => {
      const rect = grid.getBoundingClientRect();
      const horizontal = paneSplitIsHorizontal();
      const size = horizontal ? rect.height : rect.width;
      if (size <= 0) {
        return;
      }
      const position = horizontal
        ? moveEvent.clientY - rect.top
        : moveEvent.clientX - rect.left;
      setPaneSplitRatio(state, position / size);
    };
    const finish = () => {
      divider.classList.remove("resizing");
      divider.removeEventListener("pointermove", update);
      divider.removeEventListener("pointerup", finish);
      divider.removeEventListener("pointercancel", finish);
      try {
        divider.releasePointerCapture(pointerId);
      } catch (_error) {
        // Pointer capture may already have been released by the browser.
      }
      savePaneSplitRatio(state.splitRatio);
    };
    divider.addEventListener("pointermove", update);
    divider.addEventListener("pointerup", finish);
    divider.addEventListener("pointercancel", finish);
  }

  function resizePaneSplitWithKeyboard(state, event) {
    const horizontal = paneSplitIsHorizontal();
    const decrease = horizontal ? event.key === "ArrowUp" : event.key === "ArrowLeft";
    const increase = horizontal ? event.key === "ArrowDown" : event.key === "ArrowRight";
    let ratio = state.splitRatio;
    if (decrease) {
      ratio -= 0.05;
    } else if (increase) {
      ratio += 0.05;
    } else if (event.key === "Home") {
      ratio = 0.2;
    } else if (event.key === "End") {
      ratio = 0.8;
    } else {
      return;
    }
    event.preventDefault();
    setPaneSplitRatio(state, ratio, true);
  }

  function selectPaneLine(state, lineNumber, extending) {
    if (!lineNumber) {
      return;
    }
    if (extending && state.lastSelectedLine !== null) {
      state.selectedStartLine = Math.min(state.lastSelectedLine, lineNumber);
      state.selectedEndLine = Math.max(state.lastSelectedLine, lineNumber);
    } else {
      state.selectedStartLine = lineNumber;
      state.selectedEndLine = lineNumber;
      state.lastSelectedLine = lineNumber;
    }
    renderPane(state);
    notifyPaneContext(state);
  }

  async function selectPaneReference(state, referenceIndex) {
    const step = currentPaneStep(state);
    const reference = sourceReferences(step)[referenceIndex];
    if (!reference || state.busy) {
      return;
    }
    const query = new URLSearchParams({ path: reference.file_path });
    if (reference.start_line !== null && reference.start_line !== undefined) {
      query.set("start_line", String(reference.start_line));
    }
    if (reference.end_line !== null && reference.end_line !== undefined) {
      query.set("end_line", String(reference.end_line));
    }
    state.activeReferenceKey = referenceKey(reference);
    state.busy = true;
    state.error = "";
    renderPane(state);
    try {
      const response = await fetch(
        state.contextUrl(`/api/code-learner/source?${query.toString()}`),
        { cache: "no-store" },
      );
      const payload = await response.json().catch(() => ({ error: "source failed" }));
      if (!response.ok) {
        throw new Error(payload.error || "source failed");
      }
      applyPanePayload(state, payload);
      notifyPaneContext(state);
    } catch (error) {
      state.error = error.message || String(error);
    } finally {
      state.busy = false;
      renderPane(state);
    }
  }

  async function selectPaneStep(state, stepId) {
    if (!state.walkthrough || !stepId) {
      return;
    }
    state.busy = true;
    renderPane(state);
    try {
      const response = await fetch(
        state.contextUrl("/api/code-learner/walkthrough/step"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            walkthrough_id: state.walkthrough.id,
            step_id: stepId,
          }),
        },
      );
      const payload = await response.json().catch(() => ({ error: "step failed" }));
      if (!response.ok) {
        throw new Error(payload.error || "step failed");
      }
      applyPanePayload(state, payload);
      notifyPaneContext(state);
      notifyCourseArtifact(state);
    } catch (error) {
      state.error = error.message || String(error);
    } finally {
      state.busy = false;
      renderPane(state);
    }
  }

  async function navigatePaneCourse(state, action, targetId = "") {
    if (!state.walkthrough || state.busy) {
      return;
    }
    state.busy = true;
    renderPane(state);
    try {
      let payload = await requestPaneNavigation(state, action, targetId);
      const target = payload.course_navigation
        && payload.course_navigation.navigation
        && payload.course_navigation.navigation.target;
      if (
        action === "deep-dive" &&
        target &&
        target.status === "missing" &&
        (String(target.id || "").startsWith("course.function.") ||
          String(target.id || "").startsWith("course:function:"))
      ) {
        const targetId = String(target.id);
        const query = targetId.startsWith("course:function:")
          ? targetId.slice("course:function:".length)
          : targetId.slice("course.function.".length);
        const buildResponse = await fetch(
          state.contextUrl("/api/code-learner/course/function"),
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query }),
          },
        );
        const build = await buildResponse.json().catch(() => ({
          error: "function generation failed",
        }));
        if (!buildResponse.ok) {
          throw new Error(build.error || "function generation failed");
        }
        payload = await requestPaneNavigation(state, action, targetId);
      }
      applyPanePayload(state, payload);
      notifyPaneContext(state);
      notifyCourseArtifact(state);
    } catch (error) {
      state.error = error.message || String(error);
    } finally {
      state.busy = false;
      renderPane(state);
    }
  }

  async function requestPaneNavigation(state, action, targetId) {
    const response = await fetch(
      state.contextUrl("/api/code-learner/course/navigation"),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action,
          target_id: targetId,
        }),
      },
    );
    const payload = await response.json().catch(() => ({ error: "navigation failed" }));
    if (!response.ok) {
      throw new Error(payload.error || "navigation failed");
    }
    return payload;
  }

  function notifyPaneContext(state) {
    const context = paneContext(state);
    if (!context) {
      return;
    }
    state.postMessage({
      type: "electroboy-code-learner-context",
      context,
    });
  }

  function notifyCourseArtifact(state) {
    if (!state.courseArtifact) {
      return;
    }
    state.postMessage({
      type: "electroboy-code-learner-course-artifact",
      payload: { course_artifact: state.courseArtifact },
    });
  }

  function paneContextOptions(state) {
    const context = paneContext(state) || {};
    return {
      selected_file_path: context.selected_file_path || "",
      selected_start_line: context.selected_start_line || null,
      selected_end_line: context.selected_end_line || null,
      visible_start_line: context.visible_start_line || null,
      visible_end_line: context.visible_end_line || null,
    };
  }

  function paneContext(state) {
    const walkthrough = state.walkthrough;
    const step = currentPaneStep(state);
    const source = state.source || {};
    if (!walkthrough || !step) {
      return null;
    }
    const reference = activePaneReference(state, step);
    const hasSelection = state.selectedStartLine !== null;
    const start = hasSelection
      ? state.selectedStartLine
      : Number(reference.start_line || source.active_start_line || 1);
    const end = hasSelection
      ? state.selectedEndLine
      : Number(reference.end_line || source.active_end_line || start);
    const path = source.path || reference.file_path || "";
    return {
      workflow: WORKFLOW_ID,
      walkthrough_id: walkthrough.id || "",
      learning_mode: walkthrough.learning_mode || "",
      mode_target: walkthrough.mode_target || "",
      step_id: step.id || "",
      step_title: step.title || "",
      step_position: currentStepPosition(walkthrough, step.id),
      file_path: path,
      start_line: start,
      end_line: end,
      symbol: reference.symbol || "",
      selection_active: hasSelection,
      selected_file_path: path,
      selected_start_line: start,
      selected_end_line: end,
      visible_start_line: source.window_start_line || null,
      visible_end_line: source.window_end_line || null,
      source_excerpt: excerptFromSource(source, start, end),
    };
  }

  if (window.ElectroBoyFrontend) {
    window.ElectroBoyFrontend.registerWorkflow({
      id: WORKFLOW_ID,
      mode: WORKFLOW_ID,
      label: "Code Learner",
      order: 30,
      backendPackage: "electroboy.workflows.code_learner",
      navigation: "sidebar",
      defaultPaneLayout: {
        type: "split",
        direction: "row",
        ratio: 0.66,
        first: { type: "leaf", kind: "code-learner" },
        second: {
          type: "split",
          direction: "column",
          ratio: 0.62,
          first: { type: "leaf", kind: "agent" },
          second: { type: "leaf", kind: "input" },
        },
      },
      layoutClass: "code-learner-workflow",
      help: {
        summary:
          "Explore a project through generated architecture, module, and function lessons.",
        features: [
          "Generate source-linked course steps from a project scan.",
          "Select module and function targets for focused explanations.",
          "Keep learner questions grounded in the currently visible source range.",
        ],
      },
      recentProjectFilter: (project) => project.kind === "code-learner",
      projectEndpoint,
      projectChanged,
      renderProjectStatus,
      renderNavigation,
      refreshNavigation,
      activate,
      deactivate,
      handleWindowMessage,
      actions: {
        preparePrompt: (runtime, ...args) => invoke(runtime, preparePrompt, args),
        startAgent: (runtime, options = {}) => startTutor(runtime, options),
        startTutor: (runtime, ...args) => startTutor(runtime, ...args),
        initializeCodeLearner: (runtime, ...args) =>
          invoke(runtime, initializeCodeLearner, args),
        generateCourse: (runtime, ...args) => invoke(runtime, generateCourse, args),
      },
    });
  }

  window.ElectroBoyCodeLearnerPane = {
    mount: mountPane,
  };
})();
