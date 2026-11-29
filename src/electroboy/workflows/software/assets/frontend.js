(function () {
  "use strict";

  let runtimeApi = null;
  let scratchPad = null;
  let agentInput = null;
  let activationRoot = "";
  let activeProjectRoot = "";
  let currentWorkflowStage = "project";
  let requirementsApproved = false;
  let designApproved = false;
  let designReviewInteractive = false;
  let designReviewRunning = false;
  let artifactPreviewStage = "";
  let selectedSessionId = "";
  let adHocSessionDialog = null;
  let adHocClearDialog = null;
  let stageSessionDialog = null;
  let stageCompletionDialog = null;

  function bindRuntime(runtime) {
    runtimeApi = runtime;
    const state = runtime.getState();
    scratchPad = runtime.elements.scratchPad;
    agentInput = runtime.elements.agentInput;
    activationRoot = state.activationRoot || "";
    activeProjectRoot = state.activeProjectRoot || "";
    currentWorkflowStage = state.currentWorkflowStage || "project";
    requirementsApproved = Boolean(state.requirementsApproved);
    designApproved = Boolean(state.designApproved);
    designReviewInteractive = Boolean(state.designReviewInteractive);
    designReviewRunning = Boolean(state.designReviewRunning);
    artifactPreviewStage = state.artifactPreviewStage || "";
    selectedSessionId = state.selectedSessionId || "";
  }

  function resetSoftwareWorkflowState() {
    if (adHocSessionDialog) {
      adHocSessionDialog.remove();
      adHocSessionDialog = null;
    }
    if (adHocClearDialog) {
      adHocClearDialog.remove();
      adHocClearDialog = null;
    }
    if (stageSessionDialog) {
      stageSessionDialog.remove();
      stageSessionDialog = null;
    }
    if (stageCompletionDialog) {
      stageCompletionDialog.remove();
      stageCompletionDialog = null;
    }
    scratchPad = null;
    agentInput = null;
    activationRoot = "";
    activeProjectRoot = "";
    currentWorkflowStage = "project";
    requirementsApproved = false;
    designApproved = false;
    designReviewInteractive = false;
    designReviewRunning = false;
    artifactPreviewStage = "";
    selectedSessionId = "";
  }

  function deactivate(runtime) {
    bindRuntime(runtime);
    resetSoftwareWorkflowState();
  }

  function invoke(runtime, handler, args) {
    bindRuntime(runtime);
    return handler(...args);
  }

  function contextUrl(path) {
    return runtimeApi.http.contextUrl(path);
  }

  function appendOutput(text, kind) {
    runtimeApi.notifications.appendOutput(text, kind);
  }

  function updateProjectState(payload) {
    runtimeApi.project.update(payload);
    bindRuntime(runtimeApi);
  }

  function refreshProject() {
    return runtimeApi.project.refresh();
  }

  function restoreScratchPad() {
    return runtimeApi.scratch.restore();
  }

  function hideStageMenus() {
    runtimeApi.ui.hideStageMenus();
  }

  function setAgentInputVisible(visible) {
    runtimeApi.ui.setAgentInputVisible(visible);
  }

  function clearAgentOutput() {
    runtimeApi.agent.clearOutput();
  }

  function sendTerminalResize() {
    runtimeApi.agent.sendResize();
  }

  function closeAgentEventStream() {
    return runtimeApi.modules.invoke("agent-sessions", "closeAgentEventStream");
  }

  function connectAgentEvents(kind) {
    return runtimeApi.modules.invoke("agent-sessions", "connectAgentEvents", kind);
  }

  function connectSessionEvents(sessionId) {
    return runtimeApi.modules.invoke("agent-sessions", "connectSessionEvents", sessionId);
  }

  function renderSessionSwitcher() {
    return runtimeApi.modules.invoke("agent-sessions", "renderSessionSwitcher");
  }

  function selectAgentSession(sessionId) {
    return runtimeApi.modules.invoke("agent-sessions", "selectAgentSession", sessionId);
  }

  function setAgentRunning(kind, running) {
    return runtimeApi.modules.invoke("agent-sessions", "setAgentRunning", kind, running);
  }

  function showProgressPane(visible) {
    runtimeApi.layout.showProgressPane(visible);
  }

  function clearProgressOutput() {
    return runtimeApi.modules.invoke("progress", "clearProgressOutput");
  }

  function connectProgressEvents() {
    return runtimeApi.modules.invoke("progress", "connectProgressEvents");
  }

  function closeProgressEventStream() {
    return runtimeApi.modules.invoke("progress", "closeProgressEventStream");
  }

  function showStageArtifactPreview(stage) {
    return runtimeApi.modules.invoke("documents", "showStageArtifactPreview", stage);
  }

  function hideArtifactPreview() {
    return runtimeApi.modules.invoke("documents", "hideArtifactPreview");
  }

  function syncArtifactPreviewWithProject() {
    return runtimeApi.modules.invoke("documents", "syncArtifactPreviewWithProject");
  }

  function genericStageRun(stage) {
    return runtimeApi.workflows.stageRun(stage);
  }

  function workflowActions(runtime) {
    bindRuntime(runtime);
    return {
      approveDesignReviewStage,
      approveGenericStage,
      approveRequirementsStage,
      completeDesignAgent,
      deactivateProject: runtime.project.deactivate,
      genericStageRun,
      openProjectBrowser: runtime.browser.openProject,
      openWorkspace: runtime.workspaces.openSelector,
      recentProjectActions: runtime.recent.actions,
      removeMetaRepository: runtime.metaProject.removeRepository,
      repositoryLabel: runtime.metaProject.repositoryLabel,
      setWorkflowStage: setWorkflowStageFromMenu,
      showProjectPanel: runtime.ui.showProjectPanel,
      showWorkItemPanel: runtime.ui.showWorkItemPanel,
      skipDesignReviewApprovalStage,
      skipGenericStageApproval,
      skipRequirementsApprovalStage,
      startAdHocAgent,
      startAutomaticDesignReviewAgent,
      startDesignAgent,
      startGenericStageAgent,
      startInteractiveDesignReviewAgent,
      startMetaRepository: runtime.metaProject.startRepository,
      startRequirementsAgent,
      stopDesignReviewAgent,
      stopGenericStageAgent,
      switchBug: runtime.workItems.switchBug,
      switchFeature: runtime.workItems.switchFeature,
      workItemBugs: runtime.workItems.bugs,
      workItemFeatures: runtime.workItems.features,
    };
  }

  const STAGE_DESCRIPTIONS = {
    project: "Open an existing ElectroBoy project or create a new one.",
    requirements: "Author or resume the requirements document with the requirements agent.",
    design: "Author the detailed design from the approved requirements.",
    "design-review": "Review the detailed design and capture blocking design issues.",
    "implementation-plan": "Author the implementation plan and implementation units.",
    code: "Implement and commit the planned code changes.",
    "test-plan": "Author the test plan with validation commands and acceptance checks.",
    validate: "Run validation commands and tests, then write the validation report.",
    document: "Update final project documentation after validation passes.",
    corkboard: "Open or create a project corkboard for tasks and working notes.",
    "mind-map": "Open or create a planning mind map.",
  };

  const ARTIFACT_PREVIEWS = {
    requirements: [
      { id: "requirements", kind: "requirements", title: "Requirements" },
    ],
    design: [
      { id: "design", kind: "route", title: "Detailed Design", path: "/artifacts/design" },
    ],
    "design-review": [
      { id: "design", kind: "route", title: "Detailed Design", path: "/artifacts/design" },
      {
        id: "design-review",
        kind: "route",
        title: "Design Review",
        path: "/artifacts/design-review",
      },
    ],
    "implementation-plan": [
      {
        id: "implementation-plan",
        kind: "route",
        title: "Implementation Plan",
        path: "/artifacts/implementation-plan",
      },
    ],
    code: [
      {
        id: "implementation-report",
        kind: "route",
        title: "Implementation Report",
        path: "/artifacts/implementation-report",
      },
    ],
    "test-plan": [
      { id: "test-plan", kind: "route", title: "Test Plan", path: "/artifacts/test-plan" },
    ],
    validate: [
      {
        id: "validation-report",
        kind: "route",
        title: "Validation Report",
        path: "/artifacts/validation-report",
      },
    ],
  };

  function featureLabel(feature) {
    const label = feature.name || feature.slug || "Feature";
    return feature.parent_slug ? `${label} (subfeature)` : label;
  }

  function stageActions(stageId, runtime) {
    bindRuntime(runtime);
    const state = runtime.getState();
    const action = workflowActions(runtime);
    if (stageId === "project") {
      return projectStageActions(runtime, state);
    }
    if (stageId === "requirements") {
      const inStage = state.currentWorkflowStage === "requirements";
      return [
        {
          label: "Set stage",
          title: "Move the workflow to requirements without starting an agent.",
          disabled: !state.activeProjectRoot || inStage,
          run: () => action.setWorkflowStage("requirements"),
        },
        {
          label: "Start",
          title: "Launch or resume the interactive requirements authoring agent.",
          primary: true,
          disabled: !state.activeProjectRoot || !inStage,
          run: action.startRequirementsAgent,
        },
        {
          label: "Approve",
          title: "Record requirements approval and advance the workflow.",
          disabled: !state.activeProjectRoot || !inStage,
          run: action.approveRequirementsStage,
        },
        {
          label: "Skip approval",
          title: "Force requirements approval when the operator accepts the risk.",
          disabled: !state.activeProjectRoot || !inStage,
          run: action.skipRequirementsApprovalStage,
        },
      ];
    }
    if (stageId === "design") {
      const inStage = state.currentWorkflowStage === "design";
      return [
        {
          label: "Set stage",
          title: "Move the workflow to design without starting an agent.",
          disabled: !state.activeProjectRoot || inStage,
          run: () => action.setWorkflowStage("design"),
        },
        {
          label: "Start",
          title: "Launch or resume the interactive design authoring agent.",
          primary: true,
          disabled: !state.activeProjectRoot || !inStage,
          run: action.startDesignAgent,
        },
        {
          label: "Complete",
          title: "Finish design authoring and move to design review.",
          disabled: !state.activeProjectRoot || !inStage,
          run: action.completeDesignAgent,
        },
      ];
    }
    if (stageId === "design-review") {
      return automaticStageActions(runtime, {
        stage: "design-review",
        label: "design review",
        inStage: state.currentWorkflowStage === "design-review",
        running: state.designReviewRunning,
        setStage: () => action.setWorkflowStage("design-review"),
        startAutomatic: action.startAutomaticDesignReviewAgent,
        startInteractive: action.startInteractiveDesignReviewAgent,
        stop: action.stopDesignReviewAgent,
        approve: action.approveDesignReviewStage,
        skip: action.skipDesignReviewApprovalStage,
        automaticTitle: "Run the non-interactive design review and design-update loop.",
        interactiveTitle: "Open an interactive design-review agent session.",
      });
    }
    if (stageId === "implementation-plan") {
      return authoringStageActions(runtime, {
        stage: "implementation-plan",
        label: "implementation plan",
        setStage: () => action.setWorkflowStage("implementation-plan"),
        start: () => action.startGenericStageAgent(
          "implementation-plan",
          "$ electroboy implementation-plan",
          true,
        ),
        approve: () => action.approveGenericStage(
          "implementation-plan",
          "implementation plan",
        ),
        skip: () => action.skipGenericStageApproval(
          "implementation-plan",
          "Implementation plan",
        ),
        startTitle: "Launch or resume the interactive implementation-plan agent.",
      });
    }
    if (stageId === "code") {
      const actions = automaticStageActions(runtime, {
        stage: "code",
        label: "code",
        inStage: state.currentWorkflowStage === "code",
        running: action.genericStageRun("code").running,
        setStage: () => action.setWorkflowStage("code"),
        startAutomatic: () => action.startGenericStageAgent(
          "code",
          "$ electroboy code",
          false,
        ),
        startInteractive: () => action.startGenericStageAgent(
          "code",
          "$ electroboy code --interactive",
          true,
        ),
        stop: () => action.stopGenericStageAgent("code", "code"),
        approve: () => action.approveGenericStage("code", "code"),
        skip: () => action.skipGenericStageApproval("code", "Code"),
        automaticTitle: "Run the non-interactive coding and review cycle.",
        interactiveTitle: "Open an interactive coding agent session.",
      });
      actions.splice(3, 0, {
        label: "Start ad-hoc",
        title: "Start a plain interactive agent without staged workflow instructions.",
        disabled: !state.activeProjectRoot,
        run: action.startAdHocAgent,
      });
      return actions;
    }
    if (stageId === "test-plan") {
      return authoringStageActions(runtime, {
        stage: "test-plan",
        label: "test plan",
        setStage: () => action.setWorkflowStage("test-plan"),
        start: () => action.startGenericStageAgent(
          "test-plan",
          "$ electroboy test-plan",
          true,
        ),
        approve: () => action.approveGenericStage("test-plan", "test plan"),
        skip: () => action.skipGenericStageApproval("test-plan", "Test plan"),
        startTitle: "Launch or resume the interactive system test-plan agent.",
      });
    }
    if (stageId === "validate") {
      return automaticStageActions(runtime, {
        stage: "validate",
        label: "validation",
        inStage: state.currentWorkflowStage === "validate",
        running: action.genericStageRun("validate").running,
        setStage: () => action.setWorkflowStage("validate"),
        startAutomatic: () => action.startGenericStageAgent(
          "validate",
          "$ electroboy validate",
          false,
        ),
        startInteractive: () => action.startGenericStageAgent(
          "validate",
          "$ electroboy validate --interactive",
          true,
        ),
        stop: () => action.stopGenericStageAgent("validate", "validation"),
        approve: () => action.approveGenericStage("validate", "validation"),
        skip: () => action.skipGenericStageApproval("validate", "Validation"),
        automaticTitle: "Run the non-interactive validation command set.",
        interactiveTitle: "Open an interactive validation agent session.",
      });
    }
    if (stageId === "corkboard") {
      const actions = [
        {
          label: "Open",
          title: "Open an existing project corkboard.",
          disabled: !state.activeProjectRoot,
          run: openProjectCorkboard,
        },
        {
          label: "New",
          title: "Create and open a new project corkboard.",
          disabled: !state.activeProjectRoot,
          run: newProjectCorkboard,
        },
        {
          label: "Generate",
          title: "Generate a project corkboard with a non-interactive agent.",
          disabled: !state.activeProjectRoot,
          run: generateProjectCorkboard,
        },
        {
          label: "Delete",
          title: "Move one or more project corkboards to Trash.",
          disabled: !state.activeProjectRoot,
          danger: true,
          run: deleteProjectCorkboards,
        },
      ];
      const task = runtime.modules.invoke("corkboard", "generationTask");
      if (task) actions.splice(3, 0, { task });
      return actions;
    }
    if (stageId === "mind-map") {
      return [
        {
          label: "Open",
          title: "Open an existing project mind map.",
          disabled: !state.activeProjectRoot,
          run: () => runtime.modules.invoke("mind_map", "openDocument"),
        },
        {
          label: "New",
          title: "Create and open a new project mind map.",
          disabled: !state.activeProjectRoot,
          run: () => runtime.modules.invoke("mind_map", "newDocument"),
        },
      ];
    }
    return [];
  }

  async function openProjectCorkboard() {
    try {
      await runtimeApi.modules.invoke("corkboard", "openDocument", {
        stage: "corkboard",
      });
    } catch (error) {
      appendOutput(`${error.message || "corkboard open failed"}\n`, "error");
    }
  }

  async function newProjectCorkboard() {
    try {
      await runtimeApi.modules.invoke("corkboard", "newDocument", {
        stage: "corkboard",
      });
    } catch (error) {
      appendOutput(`${error.message || "corkboard creation failed"}\n`, "error");
    }
  }

  async function generateProjectCorkboard() {
    try {
      await runtimeApi.modules.invoke("corkboard", "generate", {
        scope: { type: "project" },
        stage: "corkboard",
      });
    } catch (error) {
      appendOutput(`${error.message || "corkboard generation failed"}\n`, "error");
    }
  }

  async function deleteProjectCorkboards() {
    try {
      await runtimeApi.modules.invoke("corkboard", "deleteDocuments");
    } catch (error) {
      appendOutput(`${error.message || "corkboard deletion failed"}\n`, "error");
    }
  }

  function projectStageActions(runtime, state) {
    const action = workflowActions(runtime);
    const hasContext = Boolean(state.activationRoot);
    const hasProject = Boolean(state.activeProjectRoot);
    const metaActions = [
      {
        label: "Open meta-project",
        title: "Activate an existing ElectroBoy meta-project.",
        disabled: hasContext,
        run: () => action.openProjectBrowser("open", true),
      },
      {
        label: "New meta-project",
        title: "Create and activate a new ElectroBoy meta-project.",
        disabled: hasContext,
        run: () => action.openProjectBrowser("meta-new", true),
      },
      {
        label: "Add",
        title: "Choose and register another repository with the active meta-project.",
        disabled: state.activeProjectMode !== "meta",
        run: () => action.openProjectBrowser("meta-add", true),
      },
    ];
    const startRepositoryActions = [];
    const removeRepositoryActions = [];
    for (const repository of state.registeredRepositories) {
      const label = action.repositoryLabel(repository);
      const isActive = label === state.activeRepositoryName;
      startRepositoryActions.push({
        label: isActive ? `Active: ${label}` : label,
        title: String(repository.path || label),
        disabled: state.activeProjectMode !== "meta" || isActive,
        run: () => action.startMetaRepository(repository),
      });
      removeRepositoryActions.push({
        label,
        title: String(repository.path || label),
        disabled: state.activeProjectMode !== "meta",
        run: () => action.removeMetaRepository(repository),
      });
    }
    if (startRepositoryActions.length === 0) {
      const emptyAction = {
        label: "No repositories added",
        title: "Use Add to register a repository first.",
        disabled: true,
      };
      startRepositoryActions.push(emptyAction);
      removeRepositoryActions.push({ ...emptyAction });
    }
    metaActions.push(
      {
        subgroup: "project-meta-remove",
        label: "Remove",
        title: "Remove a repository from this meta-project.",
        disabled: state.activeProjectMode !== "meta",
        actions: removeRepositoryActions,
      },
      {
        subgroup: "project-meta-start",
        label: "Start",
        title: "Start or switch to a registered repository.",
        disabled: state.activeProjectMode !== "meta",
        actions: startRepositoryActions,
      },
    );

    const workItemActions = [
      {
        label: "Add feature",
        title: "Start a new feature workflow in the active project.",
        disabled: !hasProject,
        run: () => action.showWorkItemPanel("feature-new"),
      },
      {
        label: "Add bug resolution",
        title: "Start a new bug-resolution workflow in the active project.",
        disabled: !hasProject,
        run: () => action.showWorkItemPanel("bug-new"),
      },
    ];
    for (const feature of action.workItemFeatures()) {
      workItemActions.push({
        label: `Switch feature: ${featureLabel(feature)}`,
        title: feature.title || feature.slug || "",
        disabled: !hasProject ||
          feature.slug === state.workItemState.active_feature_slug,
        run: () => action.switchFeature(feature.slug),
      });
    }
    for (const bug of action.workItemBugs()) {
      workItemActions.push({
        label: `Switch bug: ${bug.title || bug.slug || "Bug"}`,
        title: bug.reference || bug.slug || "",
        disabled: !hasProject || bug.slug === state.workItemState.active_bug_slug,
        run: () => action.switchBug(bug.slug),
      });
    }

    return [
      {
        label: "Open project",
        title: "Activate an existing ElectroBoy project.",
        disabled: hasContext,
        run: () => action.openProjectBrowser("open", true),
      },
      {
        label: "New project",
        title: "Create and activate a new ElectroBoy project.",
        disabled: hasContext,
        run: () => action.openProjectBrowser("new", true),
      },
      {
        label: "Workspace",
        title: "Attach a detached ElectroBoy workspace.",
        run: action.openWorkspace,
      },
      {
        subgroup: "project-recent",
        label: "Recent projects",
        title: "Open a recently used project.",
        actions: action.recentProjectActions(),
      },
      {
        subgroup: "project-meta",
        label: "Meta project",
        title: "Open, create, or manage repositories in a meta-project.",
        actions: metaActions,
      },
      {
        subgroup: "project-work-items",
        label: "Work items",
        title: "Start or switch feature and bug-resolution workflows.",
        actions: workItemActions,
      },
      {
        label: "Deactivate",
        title: "Deactivate this browser context's active project.",
        disabled: !hasContext,
        run: action.deactivateProject,
      },
    ];
  }

  function authoringStageActions(runtime, options) {
    const state = runtime.getState();
    const inStage = state.currentWorkflowStage === options.stage;
    const runState = genericStageRun(options.stage);
    return [
      {
        label: "Set stage",
        title: `Move the workflow to ${options.stage} without starting an agent.`,
        disabled: !state.activeProjectRoot || inStage,
        run: options.setStage,
      },
      {
        label: "Start",
        title: options.startTitle,
        primary: true,
        disabled: !state.activeProjectRoot || !inStage,
        run: options.start,
      },
      {
        label: "Approve",
        title: `Approve ${options.label} and advance the workflow.`,
        disabled: !state.activeProjectRoot || !inStage,
        run: options.approve,
      },
      {
        label: "Skip approval",
        title: `Force ${options.label} approval when the operator accepts the risk.`,
        disabled: !state.activeProjectRoot || !inStage,
        run: options.skip,
      },
    ];
  }

  function automaticStageActions(runtime, options) {
    const hasProject = Boolean(runtime.getState().activeProjectRoot);
    return [
      {
        label: "Set stage",
        title: `Move the workflow to ${options.stage} without starting an agent.`,
        disabled: !hasProject || options.inStage,
        run: options.setStage,
      },
      {
        label: "Start automatic",
        title: options.automaticTitle,
        primary: true,
        disabled: !hasProject || !options.inStage || options.running,
        run: options.startAutomatic,
      },
      {
        label: "Start interactive",
        title: options.interactiveTitle,
        disabled: !hasProject || !options.inStage,
        run: options.startInteractive,
      },
      {
        label: "Stop",
        title: `Stop the running ${options.label} agent.`,
        disabled: !hasProject || !options.inStage || !options.running,
        run: options.stop,
      },
      {
        label: "Approve",
        title: `Approve ${options.label} and advance the workflow.`,
        disabled: !hasProject || !options.inStage,
        run: options.approve,
      },
      {
        label: "Skip approval",
        title: `Force ${options.label} approval when the operator accepts the risk.`,
        disabled: !hasProject || !options.inStage,
        run: options.skip,
      },
    ];
  }

    function restoreSoftwareWorkspace() {
      scratchPad.spellcheck = true;
      restoreScratchPad();
      syncArtifactPreviewWithProject();
    }

    async function selectWorkflowStage(stageId) {
      if (!activeProjectRoot || stageId === "project") {
        return false;
      }
      const response = await fetch(contextUrl("/api/workflow/stage"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage: stageId }),
      });
      const payload = await response.json().catch(() => ({ error: "stage update failed" }));
      if (!response.ok) {
        appendOutput(`${payload.error || "stage update failed"}\n`, "error");
        return false;
      }
      if (payload.terminated_agent || payload.workflow_stage !== "requirements") {
        closeAgentEventStream();
        showProgressPane(false);
        setAgentInputVisible(true);
        setRequirementsRunning(false);
        agentInput.value = "";
      }
      updateProjectState(payload);
      return true;
    }

    async function setWorkflowStageFromMenu(stageId) {
      if (!activeProjectRoot || currentWorkflowStage === stageId) {
        return;
      }
      hideStageMenus();
      const selected = await selectWorkflowStage(stageId);
      if (selected) {
        appendOutput(`stage set: ${stageId}\n`, "system");
      }
    }

    function ensureStageCompletionDialog() {
      if (stageCompletionDialog) {
        return stageCompletionDialog;
      }
      const dialog = document.createElement("dialog");
      dialog.className = "ad-hoc-session-dialog stage-completion-dialog";
      dialog.innerHTML = `
        <form method="dialog" class="ad-hoc-session-form stage-completion-form">
          <header class="ad-hoc-session-header">
            <div>
              <h2 class="stage-completion-title"></h2>
              <p class="stage-completion-summary"></p>
            </div>
            <button class="ad-hoc-session-close" type="button"
                    aria-label="Close">&times;</button>
          </header>
          <p class="stage-completion-details"></p>
          <footer class="ad-hoc-session-footer">
            <button class="stage-completion-cancel" type="button">Cancel</button>
            <button class="stage-completion-submit" type="submit">OK</button>
          </footer>
        </form>
      `;
      document.body.append(dialog);
      stageCompletionDialog = dialog;
      return dialog;
    }

    function showStageCompletionDialog(options) {
      const dialog = ensureStageCompletionDialog();
      const cancel = dialog.querySelector(".stage-completion-cancel");
      const submit = dialog.querySelector(".stage-completion-submit");
      dialog.classList.toggle("stage-completion-error", Boolean(options.error));
      dialog.querySelector(".stage-completion-title").textContent = options.title;
      dialog.querySelector(".stage-completion-summary").textContent = options.summary;
      dialog.querySelector(".stage-completion-details").textContent =
        options.details || "";
      cancel.hidden = options.cancel === false;
      submit.textContent = options.submitLabel || "OK";
      return new Promise((resolve) => {
        const finish = (value) => {
          dialog.close();
          resolve(value);
        };
        dialog.querySelector(".ad-hoc-session-close").onclick = () => {
          finish(options.cancel === false);
        };
        cancel.onclick = () => finish(false);
        dialog.oncancel = (event) => {
          event.preventDefault();
          finish(options.cancel === false);
        };
        dialog.querySelector("form").onsubmit = (event) => {
          event.preventDefault();
          finish(true);
        };
        dialog.showModal();
      });
    }

    function confirmStageCompletion(label, nextStage, skipApproval) {
      const approvalWarning = skipApproval
        ? "Explicit approval will be skipped and recorded as a forced approval. "
        : "";
      return showStageCompletionDialog({
        title: `Complete ${label}?`,
        summary: `${approvalWarning}This action advances the workflow to ${nextStage}.`,
        details: `After the stage completes successfully, all active ${label} agents will be terminated.`,
        submitLabel: "OK",
      });
    }

    function showStageFailure(label, message) {
      return showStageCompletionDialog({
        title: `${label} did not complete`,
        summary: "The workflow did not advance and active agents were preserved.",
        details: message,
        cancel: false,
        error: true,
        submitLabel: "OK",
      });
    }

    function showStageLaunchFailure(stage, message) {
      return showStageCompletionDialog({
        title: `${stage.replaceAll("-", " ")} did not start`,
        summary: "The selected session could not be started or resumed.",
        details: message,
        cancel: false,
        error: true,
        submitLabel: "OK",
      });
    }

    async function requestStageCompletion(endpoint, label, fallbackError) {
      let response;
      try {
        response = await fetch(contextUrl(endpoint), { method: "POST" });
      } catch (error) {
        const message = error.message || fallbackError;
        appendOutput(`${message}\n`, "error");
        await showStageFailure(label, message);
        return null;
      }
      const payload = await response.json().catch(() => ({ error: fallbackError }));
      if (response.ok) {
        return payload;
      }
      const message = payload.error || fallbackError;
      appendOutput(`${message}\n`, "error");
      if (payload.output) {
        appendOutput(`${payload.output}\n`, "error");
      }
      await showStageFailure(label, message);
      return null;
    }

    async function approveRequirementsStage(skipApproval = false) {
      if (!activeProjectRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      if (currentWorkflowStage !== "requirements") {
        return;
      }
      if (!await confirmStageCompletion(
        "Requirements",
        "Design",
        skipApproval,
      )) {
        return;
      }
      hideStageMenus();
      const endpoint = skipApproval
        ? "/api/agents/requirements/skip-approval"
        : "/api/agents/requirements/approve";
      const payload = await requestStageCompletion(
        endpoint,
        "Requirements",
        "approval failed",
      );
      if (!payload) {
        return;
      }
      closeAgentEventStream();
      setRequirementsRunning(false);
      agentInput.value = "";
      clearAgentOutput();
      if (payload.output) {
        appendOutput(`${payload.output}\n`, "system");
      }
      if (payload.warning) {
        appendOutput(`${payload.warning}\n`, "system");
      }
      appendOutput(
        skipApproval
          ? "requirements approval skipped; next: design\n"
          : "requirements approved; next: design\n",
        "system",
      );
      updateProjectState(payload);
    }

    async function skipRequirementsApprovalStage() {
      await approveRequirementsStage(true);
    }

    function setRequirementsRunning(isRunning) {
      setAgentRunning("requirements", isRunning);
    }

    async function runStageAgent(
      kind,
      endpoint,
      label,
      clearOutput = false,
      acceptsInput = true,
      choice = null,
    ) {
      if (!activeProjectRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      hideStageMenus();
      closeAgentEventStream();
      if (acceptsInput) {
        showProgressPane(false);
      } else {
        showProgressPane(true);
        clearProgressOutput();
      }
      showStageArtifactPreview(kind);
      setAgentInputVisible(acceptsInput);
      if (clearOutput) {
        clearAgentOutput();
      }
      setAgentRunning(kind, true);
      agentInput.disabled = !acceptsInput;
      if (acceptsInput) {
        agentInput.focus();
      }
      appendOutput(`${label}\n`, "system");
      let response;
      try {
        response = await fetch(contextUrl(endpoint), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(choice || {}),
        });
      } catch (error) {
        const message = error.message || "start failed";
        appendOutput(`${message}\n`, "error");
        setAgentRunning(kind, false);
        await showStageLaunchFailure(kind, message);
        return;
      }
      const payload = await response.json().catch(() => ({ error: "start failed" }));
      if (!response.ok) {
        const message = payload.error || "start failed";
        appendOutput(`${message}\n`, "error");
        if (!acceptsInput) {
          closeProgressEventStream();
          showProgressPane(false);
          setAgentInputVisible(true);
        }
        if (artifactPreviewStage === kind) {
          hideArtifactPreview();
        }
        setAgentRunning(kind, false);
        await showStageLaunchFailure(kind, message);
        return;
      }
      updateProjectState(payload);
      setAgentRunning(kind, true);
      agentInput.disabled = !acceptsInput;
      connectAgentEvents(kind);
      if (!acceptsInput) {
        connectProgressEvents();
      }
      sendTerminalResize();
    }

    function adHocSessionDate(session) {
      const value = String(session.updated_at || session.created_at || "");
      const parsed = new Date(value);
      return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
    }

    function ensureStageSessionDialog() {
      if (stageSessionDialog) {
        return stageSessionDialog;
      }
      const dialog = document.createElement("dialog");
      dialog.className = "ad-hoc-session-dialog";
      dialog.innerHTML = `
        <form method="dialog" class="ad-hoc-session-form">
          <header class="ad-hoc-session-header">
            <div>
              <h2 class="stage-session-title">Start stage agent</h2>
              <p>Start fresh, resume history, or focus a running session.</p>
            </div>
            <button type="button" class="ad-hoc-session-close" aria-label="Close">&times;</button>
          </header>
          <fieldset class="ad-hoc-session-options">
            <legend>Session</legend>
            <div class="ad-hoc-session-list"></div>
          </fieldset>
          <label class="ad-hoc-session-name-field">
            <span>Name</span>
            <input class="ad-hoc-session-name" type="text" autocomplete="off"
              maxlength="120" required>
          </label>
          <p class="ad-hoc-session-error" role="alert" hidden></p>
          <footer class="ad-hoc-session-footer">
            <button type="button" class="ad-hoc-session-cancel">Cancel</button>
            <button type="submit" class="ad-hoc-session-submit">Start</button>
          </footer>
        </form>`;
      document.body.append(dialog);
      stageSessionDialog = dialog;
      return dialog;
    }

    function stageSessionOption(session, index) {
      const option = document.createElement("label");
      option.className = "ad-hoc-session-option";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "stage-session";
      input.value = String(session.electroboy_session_id || session.session_id || "");
      input.dataset.providerSessionId = String(session.provider_session_id || "");
      input.dataset.sessionName = String(session.name || session.title || "Stage session");
      input.dataset.agentBinary = String(session.provider_binary || session.metadata?.provider_binary || "");
      input.dataset.selectionStatus = String(session.selection_status || session.metadata?.selection_status || "");
      const copy = document.createElement("span");
      copy.className = "ad-hoc-session-option-copy";
      const title = document.createElement("strong");
      title.textContent = input.dataset.sessionName;
      const details = document.createElement("span");
      details.className = "ad-hoc-session-details";
      const status = session.status === "running" ? "running" : "resumable";
      details.textContent = `${status} · ${adHocSessionDate(session)} · ${input.dataset.agentBinary || session.provider || "agent"}`;
      copy.append(title, details);
      option.append(input, copy);
      return option;
    }

    async function chooseStageSession(stage, label, options = {}) {
      const dialog = ensureStageSessionDialog();
      dialog.querySelector(".stage-session-title").textContent = `Start ${label}`;
      const list = dialog.querySelector(".ad-hoc-session-list");
      const nameInput = dialog.querySelector(".ad-hoc-session-name");
      const submit = dialog.querySelector(".ad-hoc-session-submit");
      const error = dialog.querySelector(".ad-hoc-session-error");
      const newOption = document.createElement("label");
      newOption.className = "ad-hoc-session-option";
      newOption.innerHTML = `
        <input type="radio" name="stage-session" value="" checked>
        <span class="ad-hoc-session-option-copy">
          <strong>New session</strong>
          <span class="ad-hoc-session-details">Start with a clean ${label} context.</span>
        </span>`;
      let historyRevision = 0;
      async function refreshHistory(binary) {
        const revision = ++historyRevision;
        submit.disabled = true;
        const parameters = new URLSearchParams({ stage, agent_binary: binary });
        const response = await fetch(
          contextUrl(`/api/agents/stage-sessions?${parameters}`), { cache: "no-store" },
        );
        const payload = await response.json().catch(() => ({ error: "session history failed" }));
        if (!response.ok) throw new Error(payload.error || "session history failed");
        if (revision !== historyRevision) return;
        const sessions = Array.isArray(payload.sessions) ? payload.sessions : [];
        list.replaceChildren(newOption,
          ...sessions.map((session, index) => stageSessionOption(session, index)));
        newOption.querySelector("input").checked = true;
        submit.textContent = "Start";
        submit.disabled = false;
      }
      const agentSelect = await window.ElectroBoyAgentPaneTools.configureAgentChoice(
        dialog, contextUrl, options.agentBinary || "", (binary) => {
          refreshHistory(binary).catch((failure) => {
            error.textContent = failure.message;
            error.hidden = false;
          });
        },
      );
      await refreshHistory(agentSelect.value);
      nameInput.value = `${label} session`;
      error.hidden = true;
      submit.textContent = "Start";
      dialog.querySelector(".ad-hoc-session-options").onchange = (event) => {
        if (event.target.name !== "stage-session") return;
        nameInput.value = event.target.dataset.sessionName || `${label} session`;
        submit.textContent = event.target.value ? "Resume" : "Start";
        const recorded = event.target.dataset.agentBinary || "";
        agentSelect.disabled = Boolean(event.target.value && recorded);
        if (recorded) agentSelect.value = recorded;
      };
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
        dialog.querySelector("form").onsubmit = async (event) => {
          event.preventDefault();
          const selected = dialog.querySelector('input[name="stage-session"]:checked');
          if (selected?.dataset.selectionStatus === "unresolved" &&
              !await window.ElectroBoyAgentPaneTools.confirmUnresolvedAgent(agentSelect.value)) {
            return;
          }
          const name = nameInput.value.trim();
          if (!name) {
            error.textContent = "Enter a session name.";
            error.hidden = false;
            return;
          }
          finish({
            session_id: selected ? selected.value : "",
            provider_session_id: selected ? selected.dataset.providerSessionId || "" : "",
            name,
            agent_binary: agentSelect.value,
          });
        };
        dialog.showModal();
      });
    }

    function ensureAdHocSessionDialog() {
      if (adHocSessionDialog) {
        return adHocSessionDialog;
      }
      const dialog = document.createElement("dialog");
      dialog.className = "ad-hoc-session-dialog";
      dialog.innerHTML = `
        <form method="dialog" class="ad-hoc-session-form">
          <header class="ad-hoc-session-header">
            <div>
              <h2>Start ad-hoc agent</h2>
              <p>Start fresh or resume a session from this project.</p>
            </div>
            <button
              type="button"
              class="ad-hoc-session-close"
              aria-label="Close"
            >&times;</button>
          </header>
          <fieldset class="ad-hoc-session-options">
            <legend>Session</legend>
            <div class="ad-hoc-session-list"></div>
            <label class="ad-hoc-session-option ad-hoc-session-custom">
              <input type="radio" name="ad-hoc-session" value="custom">
              <span class="ad-hoc-session-option-copy">
                <strong>Resume by session ID</strong>
                <input
                  class="ad-hoc-session-uuid"
                  type="text"
                  autocomplete="off"
                  spellcheck="false"
                  placeholder="00000000-0000-0000-0000-000000000000"
                >
              </span>
            </label>
          </fieldset>
          <label class="ad-hoc-session-name-field">
            <span>Name</span>
            <input
              class="ad-hoc-session-name"
              type="text"
              autocomplete="off"
              maxlength="120"
              required
              placeholder="What is this session for?"
            >
          </label>
          <p class="ad-hoc-session-error" role="alert" hidden></p>
          <footer class="ad-hoc-session-footer">
            <button type="button" class="ad-hoc-clear-open">Clear history</button>
            <button type="button" class="ad-hoc-session-cancel">Cancel</button>
            <button type="submit" class="ad-hoc-session-submit">Start</button>
          </footer>
        </form>
      `;
      document.body.append(dialog);
      adHocSessionDialog = dialog;
      return dialog;
    }

    function ensureAdHocClearDialog() {
      if (adHocClearDialog) return adHocClearDialog;
      const dialog = document.createElement("dialog");
      dialog.className = "ad-hoc-session-dialog ad-hoc-clear-dialog";
      dialog.setAttribute("aria-labelledby", "ad-hoc-clear-title");
      dialog.innerHTML = `
        <div class="ad-hoc-session-form ad-hoc-clear-form">
          <header class="ad-hoc-session-header">
            <div><h2 id="ad-hoc-clear-title">Clear session history</h2>
              <p>Select completed sessions for this project and agent.</p></div>
          </header>
          <div class="ad-hoc-clear-content">
            <p>Selected sessions will be removed from the list. Running sessions are kept.
              Conversations and transcripts are kept unless the box below is checked.</p>
            <button type="button" class="ad-hoc-clear-select-all">Select all</button>
            <div class="ad-hoc-session-list ad-hoc-clear-list"></div>
            <label class="ad-hoc-delete-label"><input type="checkbox" class="ad-hoc-delete-history"> Also delete session history</label>
            <p class="ad-hoc-delete-warning" hidden>Permanent deletion removes provider conversations,
              child sessions, and ElectroBoy transcripts, including children that are not selected.
              This cannot be undone.</p>
            <p class="ad-hoc-clear-error" role="alert" hidden></p>
          </div>
          <footer class="ad-hoc-session-footer">
            <button type="button" class="ad-hoc-clear-cancel">Cancel</button>
            <button type="button" class="ad-hoc-clear-confirm" disabled>Clear selected</button>
          </footer>
        </div>`;
      document.body.append(dialog);
      adHocClearDialog = dialog;
      return dialog;
    }

    function adHocSessionOption(session, index) {
      const label = document.createElement("label");
      label.className = "ad-hoc-session-option";
      const input = document.createElement("input");
      input.type = "radio";
      input.disabled = Boolean(session.deletion_pending);
      input.name = "ad-hoc-session";
      input.value = String(session.provider_session_id || "");
      input.id = `ad-hoc-session-${index}`;
      input.dataset.selectionStatus = String(session.selection_status || session.metadata?.selection_status || "");
      const copy = document.createElement("span");
      copy.className = "ad-hoc-session-option-copy";
      const title = document.createElement("strong");
      title.textContent = String(session.name || session.title || "Ad-hoc session");
      input.dataset.sessionName = title.textContent;
      const details = document.createElement("span");
      details.className = "ad-hoc-session-details";
      details.textContent = session.deletion_pending
        ? `Deletion incomplete · ${input.value}` : `${adHocSessionDate(session)} · ${input.value}`;
      copy.append(title, details);
      label.append(input, copy);
      return label;
    }

    async function chooseAdHocSession(options = {}) {
      const dialog = ensureAdHocSessionDialog();
      const list = dialog.querySelector(".ad-hoc-session-list");
      const customInput = dialog.querySelector(".ad-hoc-session-uuid");
      const customRadio = dialog.querySelector('input[value="custom"]');
      const nameInput = dialog.querySelector(".ad-hoc-session-name");
      const error = dialog.querySelector(".ad-hoc-session-error");
      const submit = dialog.querySelector(".ad-hoc-session-submit");
      const clearButton = dialog.querySelector(".ad-hoc-clear-open");
      const clearDialog = ensureAdHocClearDialog();
      const clearList = clearDialog.querySelector(".ad-hoc-clear-list");
      const selectAll = clearDialog.querySelector(".ad-hoc-clear-select-all");
      const clearError = clearDialog.querySelector(".ad-hoc-clear-error");
      const deleteBox = clearDialog.querySelector(".ad-hoc-delete-history");
      const deleteWarning = clearDialog.querySelector(".ad-hoc-delete-warning");
      const confirmClear = clearDialog.querySelector(".ad-hoc-clear-confirm");
      const cancelClear = clearDialog.querySelector(".ad-hoc-clear-cancel");
      let visibleSessions = [];
      let clearing = false;
      const newOption = document.createElement("label");
      newOption.className = "ad-hoc-session-option";
      newOption.innerHTML = `
        <input type="radio" name="ad-hoc-session" value="" checked
          data-session-name="">
        <span class="ad-hoc-session-option-copy">
          <strong>New session</strong>
          <span class="ad-hoc-session-details">
            Start with a clean ad-hoc context.
          </span>
        </span>
      `;
      let historyRevision = 0;
      async function refreshHistory(binary) {
        const revision = ++historyRevision;
        submit.disabled = true;
        clearButton.disabled = true;
        if (clearDialog.open) clearDialog.close();
        visibleSessions = [];
        const params = new URLSearchParams({ agent_binary: binary });
        const response = await fetch(contextUrl(`/api/agents/ad-hoc/sessions?${params}`),
          { cache: "no-store" });
        const payload = await response.json().catch(() => ({ error: "session history failed" }));
        if (!response.ok) throw new Error(payload.error || "session history failed");
        if (revision !== historyRevision) return;
        const sessions = Array.isArray(payload.sessions) ? payload.sessions : [];
        visibleSessions = sessions;
        clearButton.disabled = clearing || sessions.length === 0;
        list.replaceChildren(newOption,
          ...sessions.map((session, index) => adHocSessionOption(session, index)));
        newOption.querySelector("input").checked = true;
        submit.textContent = "Start";
        submit.disabled = false;
      }
      const agentSelect = await window.ElectroBoyAgentPaneTools.configureAgentChoice(
        dialog, contextUrl, options.agentBinary || "", (binary) => {
          refreshHistory(binary).catch((failure) => {
            error.textContent = failure.message;
            error.hidden = false;
          });
        },
      );
      // The Agent menu already chooses the harness for the next start.
      agentSelect.closest(".agent-launch-selection").hidden = true;
      await refreshHistory(agentSelect.value);
      function selectedClearIds() {
        return [...new Set([...clearList.querySelectorAll('input[type="checkbox"]:checked')]
          .map((input) => input.value).filter(Boolean))];
      }
      function updateClearSelection() {
        confirmClear.disabled = clearing || selectedClearIds().length === 0;
      }
      clearButton.onclick = () => {
        clearList.replaceChildren(...visibleSessions.map((session, index) => {
          const option = adHocSessionOption(session, index);
          const input = option.querySelector("input");
          input.type = "checkbox";
          input.name = "clear-ad-hoc-session";
          input.id = `clear-ad-hoc-session-${index}`;
          input.disabled = false;
          input.checked = false;
          return option;
        }));
        deleteBox.checked = false;
        deleteWarning.hidden = true;
        clearError.hidden = true;
        updateClearSelection();
        clearDialog.showModal();
      };
      clearList.onchange = updateClearSelection;
      selectAll.onclick = () => {
        clearList.querySelectorAll('input[type="checkbox"]').forEach((input) => { input.checked = true; });
        updateClearSelection();
      };
      deleteBox.onchange = () => { deleteWarning.hidden = !deleteBox.checked; };
      cancelClear.onclick = () => { if (!clearing) clearDialog.close(); };
      clearDialog.oncancel = (event) => { if (clearing) event.preventDefault(); };
      confirmClear.onclick = async () => {
        const workspace = String(runtimeApi.getState().contextId || "");
        const binary = agentSelect.value;
        const ids = selectedClearIds();
        if (!ids.length || clearing) return;
        clearing = true;
        confirmClear.disabled = true;
        cancelClear.disabled = true;
        selectAll.disabled = true;
        clearList.querySelectorAll("input").forEach((input) => { input.disabled = true; });
        clearButton.disabled = true;
        submit.disabled = true;
        agentSelect.disabled = true;
        deleteBox.disabled = true;
        clearError.hidden = true;
        error.hidden = true;
        try {
          const response = await fetch(contextUrl("/api/agents/ad-hoc/sessions/clear"), {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({agent_binary: binary, session_ids: ids, delete_history: deleteBox.checked}),
          });
          const payload = await response.json().catch(() => ({error: "Could not clear sessions."}));
          if (!response.ok) throw new Error(payload.error || "Could not clear sessions.");
          if (workspace !== String(runtimeApi.getState().contextId || "")) return;
          clearDialog.close();
          await refreshHistory(binary);
          if (Array.isArray(payload.failed) && payload.failed.length) {
            error.textContent = payload.failed.map((item) => `${item.session_id}: ${item.error}`).join("; ");
            error.hidden = false;
          }
        } catch (failure) {
          const target = clearDialog.open ? clearError : error;
          target.textContent = failure.message || "Could not clear sessions.";
          target.hidden = false;
        } finally {
          clearing = false;
          cancelClear.disabled = false;
          selectAll.disabled = false;
          clearList.querySelectorAll("input").forEach((input) => { input.disabled = false; });
          updateClearSelection();
          clearButton.disabled = visibleSessions.length === 0;
          submit.disabled = false;
          agentSelect.disabled = false;
          deleteBox.disabled = false;
        }
      };
      customInput.value = "";
      customRadio.dataset.sessionName = "";
      nameInput.value = "";
      error.hidden = true;
      submit.textContent = "Start";
      dialog.querySelector(".ad-hoc-session-options").onchange = (event) => {
        if (event.target.name !== "ad-hoc-session") {
          return;
        }
        submit.textContent = event.target.value ? "Resume" : "Start";
        nameInput.value = event.target.dataset.sessionName || "";
        error.hidden = true;
      };
      customInput.onfocus = () => {
        if (!customRadio.checked) {
          nameInput.value = "";
        }
        customRadio.checked = true;
        submit.textContent = "Resume";
      };

      return new Promise((resolve) => {
        const finish = (choice) => {
          if (clearing) return;
          if (clearDialog.open) clearDialog.close();
          dialog.close();
          resolve(choice);
        };
        dialog.querySelector(".ad-hoc-session-close").onclick = () => {
          finish(null);
        };
        dialog.querySelector(".ad-hoc-session-cancel").onclick = () => {
          finish(null);
        };
        dialog.oncancel = (event) => {
          event.preventDefault();
          finish(null);
        };
        dialog.querySelector("form").onsubmit = async (event) => {
          event.preventDefault();
          const selected = dialog.querySelector(
            'input[name="ad-hoc-session"]:checked',
          );
          if (selected?.dataset.selectionStatus === "unresolved" &&
              !await window.ElectroBoyAgentPaneTools.confirmUnresolvedAgent(agentSelect.value)) {
            return;
          }
          let providerSessionId = selected ? selected.value : "";
          if (providerSessionId === "custom") {
            providerSessionId = customInput.value.trim().toLowerCase();
            const validSessionId = /^ses_[a-zA-Z0-9_-]+$/.test(providerSessionId) || (
              /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
            ).test(providerSessionId);
            if (!validSessionId) {
              error.textContent = "Enter a valid Codex or OpenCode session ID.";
              error.hidden = false;
              return;
            }
          }
          const name = nameInput.value.trim();
          if (!name) {
            error.textContent = "Enter a session name.";
            error.hidden = false;
            nameInput.focus();
            return;
          }
          finish({ providerSessionId, name, agentBinary: agentSelect.value });
        };
        dialog.showModal();
      });
    }

    async function startAdHocAgent(options = {}) {
      if (!activationRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      let choice = { providerSessionId: "" };
      try {
        choice = await chooseAdHocSession(options);
      } catch (error) {
        appendOutput(`${error.message || "session history failed"}\n`, "error");
        return;
      }
      if (!choice) {
        return;
      }
      hideStageMenus();
      closeAgentEventStream();
      closeProgressEventStream();
      showProgressPane(false);
      setAgentInputVisible(true);
      clearAgentOutput();
      agentInput.disabled = false;
      agentInput.focus();
      appendOutput(
        choice.providerSessionId
          ? `$ codex resume ${choice.providerSessionId}\n`
          : "$ codex ad-hoc\n",
        "system",
      );
      const response = await fetch(contextUrl("/api/agents/ad-hoc/start"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider_session_id: choice.providerSessionId || "",
          name: choice.name || "",
          agent_binary: choice.agentBinary || options.agentBinary || "",
        }),
      });
      const payload = await response.json().catch(() => ({ error: "start failed" }));
      if (!response.ok) {
        appendOutput(`${payload.error || "start failed"}\n`, "error");
        return;
      }
      updateProjectState(payload);
      const sessionId = payload.session_id || selectedSessionId;
      selectedSessionId = sessionId;
      runtimeApi.updateState({ selectedSessionId });
      renderSessionSwitcher();
      await selectAgentSession(sessionId);
    }

    async function runRequirementsAgent(endpoint, label, clearOutput = false) {
      await runStageAgent("requirements", endpoint, label, clearOutput, true);
    }

    async function startRequirementsAgent() {
      if (currentWorkflowStage !== "requirements") {
        return;
      }
      let choice;
      try {
        choice = await chooseStageSession("requirements", "requirements");
      } catch (error) {
        appendOutput(`${error.message || "session history failed"}\n`, "error");
        return;
      }
      if (!choice) return;
      await runStageAgent(
        "requirements",
        "/api/agents/requirements/start",
        "$ electroboy requirements",
        false,
        true,
        choice,
      );
    }

    async function completeRequirementsAgent() {
      await approveRequirementsStage(false);
    }

    async function startDesignAgent() {
      if (currentWorkflowStage !== "design") {
        return;
      }
      let choice;
      try {
        choice = await chooseStageSession("design", "design");
      } catch (error) {
        appendOutput(`${error.message || "session history failed"}\n`, "error");
        return;
      }
      if (!choice) return;
      await runStageAgent(
        "design",
        "/api/agents/design/start",
        "$ electroboy design",
        false,
        true,
        choice,
      );
    }

    async function completeDesignAgent() {
      if (!activeProjectRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      if (currentWorkflowStage !== "design") {
        return;
      }
      if (!await confirmStageCompletion("Design", "Design review", false)) {
        return;
      }
      hideStageMenus();
      const payload = await requestStageCompletion(
        "/api/agents/design/complete",
        "Design",
        "complete failed",
      );
      if (!payload) {
        return;
      }
      closeAgentEventStream();
      setAgentRunning("design", false);
      agentInput.value = "";
      clearAgentOutput();
      updateProjectState(payload);
    }

    async function startAutomaticDesignReviewAgent() {
      if (currentWorkflowStage !== "design-review") {
        return;
      }
      designReviewInteractive = false;
      runtimeApi.updateState({ designReviewInteractive });
      await runStageAgent(
        "design-review",
        "/api/agents/design-review/start",
        "$ electroboy design-review",
        true,
        false,
      );
    }

    async function startInteractiveDesignReviewAgent() {
      if (currentWorkflowStage !== "design-review") {
        return;
      }
      let choice;
      try {
        choice = await chooseStageSession("design-review", "design review");
      } catch (error) {
        appendOutput(`${error.message || "session history failed"}\n`, "error");
        return;
      }
      if (!choice) return;
      designReviewInteractive = true;
      runtimeApi.updateState({ designReviewInteractive });
      await runStageAgent(
        "design-review",
        "/api/agents/design-review/start-interactive",
        "$ electroboy design-review --interactive",
        true,
        true,
        choice,
      );
    }

    async function stopDesignReviewAgent() {
      if (currentWorkflowStage !== "design-review" || !designReviewRunning) {
        return;
      }
      hideStageMenus();
      const response = await fetch(contextUrl("/api/agents/design-review/stop"), {
        method: "POST",
      });
      const payload = await response.json().catch(() => ({ error: "stop failed" }));
      if (!response.ok) {
        appendOutput(`${payload.error || "stop failed"}\n`, "error");
        return;
      }
      closeAgentEventStream();
      closeProgressEventStream();
      setAgentRunning("design-review", false);
      appendOutput("design review stopped\n", "system");
      updateProjectState(payload);
    }

    async function completeDesignReviewAgent() {
      await approveDesignReviewStage(false);
    }

    async function approveDesignReviewStage(skipApproval = false) {
      if (!activeProjectRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      if (currentWorkflowStage !== "design-review") {
        return;
      }
      if (!await confirmStageCompletion(
        "Design review",
        "Implementation plan",
        skipApproval,
      )) {
        return;
      }
      hideStageMenus();
      const endpoint = skipApproval
        ? "/api/agents/design-review/skip-approval"
        : "/api/agents/design-review/approve";
      const payload = await requestStageCompletion(
        endpoint,
        "Design review",
        "approval failed",
      );
      if (!payload) {
        return;
      }
      closeAgentEventStream();
      closeProgressEventStream();
      setAgentRunning("design-review", false);
      if (payload.output) {
        appendOutput(`${payload.output}\n`, "system");
      }
      if (payload.warning) {
        appendOutput(`${payload.warning}\n`, "system");
      }
      appendOutput(
        skipApproval
          ? "design approval skipped; next: implementation-plan\n"
          : "design approved; next: implementation-plan\n",
        "system",
      );
      updateProjectState(payload);
    }

    async function skipDesignReviewApprovalStage() {
      await approveDesignReviewStage(true);
    }

    async function startGenericStageAgent(stage, label, acceptsInput = true) {
      if (currentWorkflowStage !== stage) {
        return;
      }
      let choice = null;
      if (acceptsInput) {
        try {
          choice = await chooseStageSession(stage, label);
        } catch (error) {
          appendOutput(`${error.message || "session history failed"}\n`, "error");
          return;
        }
        if (!choice) return;
      }
      const endpoint = acceptsInput
        ? `/api/agents/${stage}/start-interactive`
        : `/api/agents/${stage}/start`;
      await runStageAgent(
        stage,
        endpoint,
        label,
        acceptsInput === false,
        acceptsInput,
        choice,
      );
    }

    async function stopGenericStageAgent(stage, label) {
      const runState = genericStageRun(stage);
      if (currentWorkflowStage !== stage || !runState.running) {
        return;
      }
      hideStageMenus();
      const response = await fetch(contextUrl(`/api/agents/${stage}/stop`), {
        method: "POST",
      });
      const payload = await response.json().catch(() => ({ error: "stop failed" }));
      if (!response.ok) {
        appendOutput(`${payload.error || "stop failed"}\n`, "error");
        return;
      }
      closeAgentEventStream();
      closeProgressEventStream();
      setAgentRunning(stage, false);
      appendOutput(`${label} stopped\n`, "system");
      updateProjectState(payload);
    }

    async function approveGenericStage(stage, label, skipApproval = false) {
      if (!activeProjectRoot) {
        appendOutput("activate a project first\n", "error");
        return;
      }
      if (currentWorkflowStage !== stage) {
        return;
      }
      if (!await confirmStageCompletion(
        label,
        "the next stage",
        skipApproval,
      )) {
        return;
      }
      hideStageMenus();
      const endpoint = skipApproval
        ? `/api/agents/${stage}/skip-approval`
        : `/api/agents/${stage}/approve`;
      const payload = await requestStageCompletion(
        endpoint,
        label,
        "approval failed",
      );
      if (!payload) {
        return;
      }
      closeAgentEventStream();
      closeProgressEventStream();
      setAgentRunning(stage, false);
      if (payload.output) {
        appendOutput(`${payload.output}\n`, "system");
      }
      if (payload.warning) {
        appendOutput(`${payload.warning}\n`, "system");
      }
      appendOutput(
        skipApproval
          ? `${label} approval skipped\n`
          : `${label} approved\n`,
        "system",
      );
      updateProjectState(payload);
    }

    async function skipGenericStageApproval(stage, label) {
      await approveGenericStage(stage, label, true);
    }

  window.ElectroBoyFrontend.registerWorkflow({
    id: "software",
    mode: "software",
    label: "Software engineering",
    order: 10,
    backendPackage: "electroboy.workflows.software",
    navigation: "stages",
    defaultPaneLayout: {
      type: "split",
      direction: "row",
      ratio: 0.72,
      first: { type: "leaf", kind: "agent" },
      second: {
        type: "split",
        direction: "column",
        ratio: 0.62,
        first: { type: "leaf", kind: "scratch" },
        second: { type: "leaf", kind: "status" },
      },
    },
    paneKinds: [
      "agent",
      "artifact",
      "ide",
      "corkboard",
      {
        kind: "agenda",
        disabled: true,
        title: "Agenda is not available for software projects yet.",
      },
      {
        kind: "calendar",
        disabled: true,
        title: "Calendar is not available for software projects yet.",
      },
      "mind-map",
      "progress",
      "scratch",
      "shell",
      "status",
    ],
    sidecarStages: ["document", "corkboard", "mind-map"],
    hiddenActionStages: ["document"],
    stageDescriptions: STAGE_DESCRIPTIONS,
    artifactPreviews: ARTIFACT_PREVIEWS,
    splashImage: "__SPLASH_IMAGE_ROUTE__",
    help: {
      summary:
        "Guide a software project through structured stages with agents and reviewable artifacts.",
      features: [
        "Move through requirements, design, implementation, testing, and validation.",
        "Run and monitor multiple agent sessions while keeping project context visible.",
        "Review, edit, navigate, and export project documents from the File pane.",
        "Plan project ideas in editable mind maps with linked files and documents.",
      ],
    },
    recentProjectFilter: (project) =>
      project.kind === "project" || project.kind === "meta",
    activate(runtime) {
      bindRuntime(runtime);
      restoreSoftwareWorkspace();
    },
    deactivate,
    stageActions,
    actions: {
      restoreSoftwareWorkspace: (runtime, ...args) => invoke(runtime, restoreSoftwareWorkspace, args),
      selectWorkflowStage: (runtime, ...args) => invoke(runtime, selectWorkflowStage, args),
      setWorkflowStageFromMenu: (runtime, ...args) => invoke(runtime, setWorkflowStageFromMenu, args),
      approveRequirementsStage: (runtime, ...args) => invoke(runtime, approveRequirementsStage, args),
      skipRequirementsApprovalStage: (runtime, ...args) => invoke(runtime, skipRequirementsApprovalStage, args),
      setRequirementsRunning: (runtime, ...args) => invoke(runtime, setRequirementsRunning, args),
      runStageAgent: (runtime, ...args) => invoke(runtime, runStageAgent, args),
      startAgent: (runtime, ...args) => invoke(runtime, startAdHocAgent, args),
      startAdHocAgent: (runtime, ...args) => invoke(runtime, startAdHocAgent, args),
      runRequirementsAgent: (runtime, ...args) => invoke(runtime, runRequirementsAgent, args),
      startRequirementsAgent: (runtime, ...args) => invoke(runtime, startRequirementsAgent, args),
      completeRequirementsAgent: (runtime, ...args) => invoke(runtime, completeRequirementsAgent, args),
      startDesignAgent: (runtime, ...args) => invoke(runtime, startDesignAgent, args),
      completeDesignAgent: (runtime, ...args) => invoke(runtime, completeDesignAgent, args),
      startAutomaticDesignReviewAgent: (runtime, ...args) => invoke(runtime, startAutomaticDesignReviewAgent, args),
      startInteractiveDesignReviewAgent: (runtime, ...args) => invoke(runtime, startInteractiveDesignReviewAgent, args),
      stopDesignReviewAgent: (runtime, ...args) => invoke(runtime, stopDesignReviewAgent, args),
      completeDesignReviewAgent: (runtime, ...args) => invoke(runtime, completeDesignReviewAgent, args),
      approveDesignReviewStage: (runtime, ...args) => invoke(runtime, approveDesignReviewStage, args),
      skipDesignReviewApprovalStage: (runtime, ...args) => invoke(runtime, skipDesignReviewApprovalStage, args),
      startGenericStageAgent: (runtime, ...args) => invoke(runtime, startGenericStageAgent, args),
      stopGenericStageAgent: (runtime, ...args) => invoke(runtime, stopGenericStageAgent, args),
      approveGenericStage: (runtime, ...args) => invoke(runtime, approveGenericStage, args),
      skipGenericStageApproval: (runtime, ...args) => invoke(runtime, skipGenericStageApproval, args),
    },
  });
})();
