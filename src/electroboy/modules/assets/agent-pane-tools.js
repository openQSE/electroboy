(function () {
  "use strict";

  function button(label, action, className = "", options = {}) {
    if (window.ElectroBoyPaneTools?.actionButton) {
      return window.ElectroBoyPaneTools.actionButton(label, action, {
        ...options,
        className,
        primary: className.split(/\s+/).includes("primary"),
        danger: className.split(/\s+/).includes("danger"),
      });
    }
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = label;
    if (className) element.className = className;
    element.addEventListener("click", action);
    return element;
  }

  function menu(label, className = "") {
    const details = document.createElement("details");
    details.className = `pane-tool-menu ${className}`.trim();
    const summary = document.createElement("summary");
    summary.className = "pane-tool-menu-trigger";
    const text = document.createElement("span");
    text.textContent = label;
    const chevron = document.createElement("span");
    chevron.className = "pane-tool-menu-chevron";
    chevron.setAttribute("aria-hidden", "true");
    summary.append(text, chevron);
    const list = document.createElement("div");
    list.className = "pane-tool-menu-list";
    details.append(summary, list);
    return { details, list };
  }

  function menuButton(label, action, className = "") {
    return button(label, action, `pane-tool-menu-button ${className}`.trim());
  }

  async function loadAgentConfig(contextUrl) {
    const response = await fetch(contextUrl("/api/workspaces/agent-config"));
    if (!response.ok) throw new Error("Could not load agent selections.");
    return response.json();
  }

  async function configureAgentChoice(dialog, contextUrl, initialBinary, onChange) {
    const config = await loadAgentConfig(contextUrl);
    let label = dialog.querySelector(".agent-launch-selection");
    if (!label) {
      label = document.createElement("label");
      label.className = "agent-launch-selection";
      label.append(document.createTextNode("Agent "));
      const select = document.createElement("select");
      select.setAttribute("aria-label", "Agent for this session");
      label.append(select);
      const form = dialog.querySelector("form");
      form.insertBefore(label, form.querySelector("fieldset"));
    }
    const select = label.querySelector("select");
    select.replaceChildren(...(config.backends || []).map((binary) => {
      const option = document.createElement("option");
      option.value = binary;
      option.textContent = binary.split("/").pop();
      option.disabled = config.availability?.[binary] === false;
      return option;
    }));
    select.value = initialBinary || config.backend;
    if (!select.value) throw new Error("Selected agent is unavailable.");
    select.onchange = () => onChange(select.value);
    return select;
  }

  async function chooseAgentForLaunch(contextUrl, initialBinary = "") {
    const dialog = document.createElement("dialog");
    dialog.className = "agent-focus-session-dialog";
    dialog.innerHTML = `<form method="dialog"><h2>Start agent</h2>
      <fieldset><legend>Agent selection</legend></fieldset>
      <button type="button" class="cancel">Cancel</button>
      <button type="submit">Start</button></form>`;
    document.body.append(dialog);
    let selection;
    try {
      selection = await configureAgentChoice(dialog, contextUrl, initialBinary, () => {});
    } catch (error) {
      dialog.remove();
      throw error;
    }
    return new Promise((resolve) => {
      const finish = (value) => { dialog.close(); dialog.remove(); resolve(value); };
      dialog.querySelector(".cancel").onclick = () => finish(null);
      dialog.oncancel = (event) => { event.preventDefault(); finish(null); };
      dialog.querySelector("form").onsubmit = (event) => {
        event.preventDefault(); finish(selection.value);
      };
      dialog.showModal();
    });
  }

  function confirmUnresolvedAgent(binary) {
    const dialog = document.createElement("dialog");
    dialog.className = "agent-focus-session-dialog";
    dialog.innerHTML = `<form method="dialog"><h2>Confirm session agent</h2>
      <p></p><button type="button" class="cancel">Cancel</button>
      <button type="submit">Resume</button></form>`;
    dialog.querySelector("p").textContent =
      `This session has no saved agent. Resume it with ${binary}?`;
    document.body.append(dialog);
    return new Promise((resolve) => {
      const finish = (value) => { dialog.close(); dialog.remove(); resolve(value); };
      dialog.querySelector(".cancel").onclick = () => finish(false);
      dialog.oncancel = (event) => { event.preventDefault(); finish(false); };
      dialog.querySelector("form").onsubmit = (event) => {
        event.preventDefault(); finish(true);
      };
      dialog.showModal();
    });
  }

  function mount(options) {
    const controller = options.controller;
    const controls = options.controls || {};
    const actions = options.actions || {};
    const getSession = typeof options.getSession === "function"
      ? options.getSession
      : () => null;
    const getTarget = typeof options.getTarget === "function"
      ? options.getTarget
      : () => ({});
    const getSessions = typeof options.getSessions === "function"
      ? options.getSessions
      : () => [];
    const displayLabel = typeof options.displayLabel === "function"
      ? options.displayLabel
      : (session) => `${session.kind || "agent"} · ${session.status || "done"}`;
    const getWorkspaceId = options.getWorkspaceId || (() => "");
    let configuredWorkspace = "";
    let selectedBinary = "";
    let selectionChanged = false;

    function session() {
      return getSession() || null;
    }

    function sessions() {
      const value = getSessions();
      return Array.isArray(value) ? value : [];
    }

    function runningSessions() {
      return sessions().filter((candidate) =>
        candidate && candidate.session_id && candidate.status === "running"
      );
    }

    function target() {
      return getTarget() || {};
    }

    function actionErrorMessage(error) {
      return error && error.message ? error.message : String(error);
    }

    function setActionStatus(text, isError = false) {
      actionStatus.textContent = text || "";
      actionStatus.classList.toggle("error", Boolean(isError));
    }

    function runAction(name, fallback, ...args) {
      try {
        const currentSession = session();
        const result = typeof actions[name] === "function"
          ? actions[name](currentSession, target(), ...args)
          : fallback(currentSession, target(), ...args);
        Promise.resolve(result)
          .then((value) => {
            if (typeof value === "string") {
              setActionStatus(value);
            } else if (name === "terminate" && value) {
              setActionStatus("Agent closed");
            } else if (name === "interrupt") {
              setActionStatus("Interrupt sent");
            } else if (name === "export") {
              setActionStatus("");
            }
            refresh();
          })
          .catch((error) => {
            setActionStatus(actionErrorMessage(error), true);
            refresh();
          });
      } catch (error) {
        setActionStatus(actionErrorMessage(error), true);
        refresh();
      }
    }

    function sessionLabel(candidate) {
      return String(displayLabel(candidate) || candidate.session_id || "agent");
    }

    function chooseRunningSession() {
      const choices = runningSessions();
      if (choices.length === 0) {
        setActionStatus("No running sessions", true);
        return Promise.resolve("");
      }
      const dialog = document.createElement("dialog");
      dialog.className = "agent-focus-session-dialog";
      dialog.innerHTML = `
        <form method="dialog" class="agent-focus-session-form">
          <header class="agent-focus-session-header">
            <div>
              <h2>Focus session</h2>
              <p>Select a running agent session.</p>
            </div>
            <button
              type="button"
              class="agent-focus-session-close"
              aria-label="Close"
            >x</button>
          </header>
          <fieldset class="agent-focus-session-options">
            <legend>Running sessions</legend>
            <div class="agent-focus-session-list"></div>
          </fieldset>
          <footer class="agent-focus-session-footer">
            <button type="button" class="agent-focus-session-cancel">Cancel</button>
            <button type="submit" class="agent-focus-session-submit">Focus</button>
          </footer>
        </form>
      `;
      const list = dialog.querySelector(".agent-focus-session-list");
      const currentSessionId = session()?.session_id || "";
      choices.forEach((candidate, index) => {
        const label = document.createElement("label");
        label.className = "agent-focus-session-option";
        const input = document.createElement("input");
        input.type = "radio";
        input.name = "agent-focus-session";
        input.value = String(candidate.session_id || "");
        input.checked = currentSessionId
          ? candidate.session_id === currentSessionId
          : index === 0;
        const copy = document.createElement("span");
        copy.className = "agent-focus-session-option-copy";
        const title = document.createElement("strong");
        title.textContent = sessionLabel(candidate);
        const details = document.createElement("span");
        details.textContent = String(candidate.session_id || "");
        copy.append(title, details);
        label.append(input, copy);
        list.append(label);
      });
      document.body.append(dialog);
      return new Promise((resolve) => {
        const finish = (sessionId) => {
          dialog.close();
          dialog.remove();
          resolve(sessionId);
        };
        dialog.querySelector(".agent-focus-session-close").onclick = () => {
          finish("");
        };
        dialog.querySelector(".agent-focus-session-cancel").onclick = () => {
          finish("");
        };
        dialog.oncancel = (event) => {
          event.preventDefault();
          finish("");
        };
        dialog.querySelector("form").onsubmit = (event) => {
          event.preventDefault();
          const selected = dialog.querySelector(
            'input[name="agent-focus-session"]:checked',
          );
          finish(selected ? selected.value : "");
        };
        dialog.showModal();
      });
    }

    function focusRunningSession() {
      chooseRunningSession()
        .then((sessionId) => {
          if (sessionId) {
            runAction("focus", () => {}, sessionId);
          }
        })
        .catch((error) => {
          setActionStatus(actionErrorMessage(error), true);
          refresh();
        });
    }

    function confirmTerminateSession(candidate) {
      const running = candidate && candidate.status === "running";
      const action = running ? "Terminate" : "Close";
      const dialog = document.createElement("dialog");
      dialog.className = "agent-focus-session-dialog agent-terminate-dialog";
      dialog.innerHTML = `
        <form method="dialog" class="agent-focus-session-form">
          <header class="agent-focus-session-header">
            <div>
              <h2>${action} agent?</h2>
              <p></p>
            </div>
            <button
              type="button"
              class="agent-focus-session-close"
              aria-label="Close"
            >&times;</button>
          </header>
          <section class="agent-terminate-session-body">
            <p>${running
              ? "The running process will be stopped and its pane will be closed."
              : "The completed session will be removed from this workspace."}</p>
          </section>
          <footer class="agent-focus-session-footer">
            <button type="button" class="agent-focus-session-cancel">Cancel</button>
            <button
              type="submit"
              class="agent-focus-session-submit agent-terminate-session-submit"
            >${action}</button>
          </footer>
        </form>
      `;
      dialog.querySelector(".agent-focus-session-header p").textContent =
        sessionLabel(candidate);
      document.body.append(dialog);
      return new Promise((resolve) => {
        const finish = (confirmed) => {
          dialog.close();
          dialog.remove();
          resolve(confirmed);
        };
        dialog.querySelector(".agent-focus-session-close").onclick = () => {
          finish(false);
        };
        dialog.querySelector(".agent-focus-session-cancel").onclick = () => {
          finish(false);
        };
        dialog.oncancel = (event) => {
          event.preventDefault();
          finish(false);
        };
        dialog.querySelector("form").onsubmit = (event) => {
          event.preventDefault();
          finish(true);
        };
        dialog.showModal();
      });
    }

    function terminateSession() {
      const candidate = session();
      if (!candidate) {
        setActionStatus("Select an agent session first", true);
        return;
      }
      confirmTerminateSession(candidate)
        .then((confirmed) => {
          if (confirmed) runAction("terminate", () => {});
        })
        .catch((error) => {
          setActionStatus(actionErrorMessage(error), true);
        });
    }

    const viewBody = controller.addSection("agent-view", "View");
    if (controls.font) {
      controls.font.hidden = false;
      controls.font.classList.add("pane-tool-font-row");
      viewBody.append(controls.font);
    }

    const actionsBody = controller.addSection("agent-actions", "Actions");
    const exportButton = button("Export transcript", () => {
      runAction("export", () => controls.exportButton?.click());
    }, "primary");

    const paneMenu = menu("Pane", "pane-tool-agent-pane-menu");
    const pop = menuButton("Pop", () => {
      runAction("pop", () => controls.popButton?.click());
    });
    const dock = menuButton("Dock", () => {
      runAction("dock", () => controls.dockButton?.click());
    });
    const closePane = menuButton("Close pane", () => {
      runAction("closePane", () => {});
    });
    paneMenu.list.append(pop, dock, closePane);

    const agentMenu = menu("Agent", "pane-tool-agent-session-menu");
    const selectionLabel = document.createElement("label");
    selectionLabel.textContent = "Agent for next start";
    const selection = document.createElement("select");
    selection.setAttribute("aria-label", "Agent for next start");
    selection.disabled = true;
    selectionLabel.append(selection);
    selection.addEventListener("change", () => {
      selectedBinary = selection.value;
      selectionChanged = true;
    });
    async function refreshAgentSelection() {
      if (typeof options.loadAgentConfig !== "function") return;
      const workspace = String(getWorkspaceId() || "");
      if (!workspace) return;
      const config = await options.loadAgentConfig();
      if (workspace !== String(getWorkspaceId() || "")) return;
      if (configuredWorkspace !== workspace) {
        configuredWorkspace = workspace;
        selectedBinary = "";
        selectionChanged = false;
      }
      if (!selectionChanged) selectedBinary = String(config.backend || "");
      selection.replaceChildren(...(config.backends || []).map((binary) => {
        const option = document.createElement("option");
        option.value = binary;
        option.textContent = binary.split("/").pop();
        option.disabled = config.availability?.[binary] === false;
        return option;
      }));
      selection.value = selectedBinary;
      selection.disabled = false;
    }
    agentMenu.details.addEventListener("toggle", () => {
      if (agentMenu.details.open) {
        refreshAgentSelection().catch((error) => setActionStatus(actionErrorMessage(error), true));
      }
    });
    const start = menuButton("Start agent", () => {
      const binary = configuredWorkspace === String(getWorkspaceId() || "")
        ? selectedBinary : "";
      runAction("start", () => {}, { agentBinary: binary });
    });
    const info = menuButton("Info", async () => {
      const current = session();
      const workspace = String(getWorkspaceId() || "");
      const dialog = document.createElement("dialog");
      dialog.className = "agent-focus-session-dialog";
      const title = document.createElement("h2");
      title.textContent = "Agent info";
      const details = document.createElement("p");
      const list = document.createElement("ul");
      const metadata = current?.metadata || {};
      const provider = String(metadata.provider || "");
      const binary = String(metadata.provider_binary || "");
      details.textContent = current
        ? [sessionLabel(current), `Status: ${current.status || "unknown"}`,
          `Provider: ${provider || "unresolved"}`,
          `Agent: ${binary || "unresolved"}`,
          `Binary: ${metadata.provider_executable || "unavailable"}`,
          `Workspace: ${getWorkspaceId() || "unknown"}`,
          `Project: ${target().projectRoot || "unknown"}`,
          `Session: ${current.session_id || "unknown"}`,
          `Provider session: ${metadata.provider_session_id || "unknown"}`].join(" · ")
        : "No agent session selected.";
      if (current && binary && provider) {
        try {
          const entries = typeof options.loadAgentSessions === "function"
            ? await options.loadAgentSessions() : [];
          if (workspace !== String(getWorkspaceId() || "")) return;
          for (const entry of entries) {
            if (entry.provider !== provider || entry.provider_binary !== binary) continue;
            const item = document.createElement("li");
            item.textContent = `${entry.name || "Agent"} · ${entry.status || "unknown"} · ${entry.session_id || ""}`;
            list.append(item);
          }
        } catch (error) {
          const item = document.createElement("li");
          item.textContent = `Could not load sessions: ${actionErrorMessage(error)}`;
          list.append(item);
        }
      }
      const close = button("Close", () => { dialog.close(); dialog.remove(); });
      dialog.append(title, details, list, close);
      dialog.addEventListener("cancel", () => dialog.remove(), { once: true });
      document.body.append(dialog);
      dialog.showModal();
    });
    const focus = menuButton("Focus session", focusRunningSession);
    const interrupt = menuButton("Interrupt", () => {
      runAction("interrupt", () => {});
    });
    const terminate = menuButton("Terminate agent", terminateSession, "danger");
    agentMenu.list.append(selectionLabel, start, info, focus, interrupt, terminate);

    const actionStatus = document.createElement("div");
    actionStatus.className = "pane-tool-status";
    actionsBody.append(
      exportButton,
      paneMenu.details,
      agentMenu.details,
      actionStatus,
    );

    function hideLegacyControls() {
      if (controls.exportButton) controls.exportButton.hidden = true;
      if (controls.popButton) controls.popButton.hidden = true;
      if (controls.dockButton) controls.dockButton.hidden = true;
    }

    function refresh() {
      hideLegacyControls();
      const currentSession = session();
      const currentTarget = target();
      const runningSessionCount = runningSessions().length;
      const hasSession = Boolean(currentSession);
      const isRunning = currentSession && currentSession.status === "running";
      const canPop = currentTarget.canPop !== false;
      const canDock = Boolean(currentTarget.canDock);
      const canClosePane = currentTarget.canClosePane !== false;
      const canStart = typeof actions.start === "function"
        && currentTarget.canStart !== false;
      exportButton.disabled = !hasSession;
      start.disabled = !canStart;
      focus.disabled = runningSessionCount === 0;
      interrupt.disabled = !isRunning;
      terminate.disabled = !hasSession;
      pop.hidden = !canPop;
      dock.hidden = !canDock;
      closePane.hidden = !canClosePane;
      const paneMenuVisible = !pop.hidden || !dock.hidden || !closePane.hidden;
      paneMenu.details.hidden = !paneMenuVisible;
      agentMenu.details.hidden = !canStart && !hasSession && runningSessionCount === 0;
      const hasControls = (
        Boolean(controls.font) ||
        canStart ||
        hasSession ||
        runningSessionCount > 0 ||
        paneMenuVisible
      );
      controller.setEnabled(hasControls);
    }

    refresh();

    return { refresh };
  }

  let dismissSessionChooser = () => {};

  function sessionOption(session) {
    const label = document.createElement("label");
    label.className = "ad-hoc-session-option";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = "ad-hoc-session";
    input.value = session.provider_session_id || session.electroboy_session_id || session.session_id || "";
    input.disabled = Boolean(session.deletion_pending);
    input.dataset.providerSession = session.provider_session_id || "";
    input.dataset.selectionStatus = session.selection_status || session.metadata?.selection_status || "";
    const copy = document.createElement("span");
    copy.className = "ad-hoc-session-option-copy";
    const title = document.createElement("strong");
    title.textContent = session.name || session.title || "Agent session";
    input.dataset.sessionName = title.textContent;
    const details = document.createElement("span");
    details.className = "ad-hoc-session-details";
    const timestamp = session.updated_at || session.created_at || "";
    const date = new Date(timestamp);
    details.textContent = session.deletion_pending
      ? `Deletion incomplete · ${input.value}`
      : [Number.isNaN(date.getTime()) ? timestamp : date.toLocaleString(), input.value]
        .filter(Boolean).join(" · ");
    copy.append(title, details);
    label.append(input, copy);
    return label;
  }

  function sessionChoice(selected, manualId, supportsServiceSessions) {
    if (!selected.value) return { startNew: true };
    if (selected.value === "custom") {
      const providerId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(manualId) ||
        /^ses_[a-z0-9_-]+$/i.test(manualId);
      if (providerId) return { providerSessionId: manualId, startNew: false };
      if (supportsServiceSessions && manualId) return { sessionId: manualId, startNew: false };
      return null;
    }
    return selected.dataset.providerSession
      ? { providerSessionId: selected.value, startNew: false }
      : { sessionId: selected.value, startNew: false };
  }

  async function chooseSession({
    contextUrl, getContextId, historyEndpoint, agentBinary = "",
    scope = {}, historyQuery = {}, supportsServiceSessions = false,
  }) {
    const workspace = getContextId();
    const config = await loadAgentConfig(contextUrl);
    const binary = agentBinary || config.backend;
    if (!config.backends?.includes(binary)) throw new Error("Selected agent is unavailable.");
    if (workspace !== getContextId()) return null;

    const dialog = document.createElement("dialog");
    dialog.className = "ad-hoc-session-dialog agent-session-chooser";
    dialog.setAttribute("aria-label", "Start agent");
    dialog.innerHTML = `
      <form method="dialog" class="ad-hoc-session-form">
        <header class="ad-hoc-session-header">
          <div>
            <h2>Start agent</h2>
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
                placeholder="Session ID"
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
    const form = dialog.querySelector("form");
    const summary = dialog.querySelector(".ad-hoc-session-header p");
    const list = dialog.querySelector(".ad-hoc-session-list");
    const customInput = dialog.querySelector(".ad-hoc-session-uuid");
    const customRadio = dialog.querySelector('input[value="custom"]');
    const nameInput = dialog.querySelector(".ad-hoc-session-name");
    const error = dialog.querySelector(".ad-hoc-session-error");
    const submit = dialog.querySelector(".ad-hoc-session-submit");
    function showError(message) {
      error.textContent = message;
      error.hidden = false;
    }
    async function refreshHistory() {
      const params = new URLSearchParams({ ...historyQuery, agent_binary: binary });
      const response = await fetch(contextUrl(`${historyEndpoint}?${params}`), { cache: "no-store" });
      const payload = await response.json().catch(() => ({ error: "Session history failed." }));
      if (!response.ok) throw new Error(payload.error || "Session history failed.");
      const sessions = (Array.isArray(payload.sessions) ? payload.sessions : [])
        .filter(session => session.status !== "running" && session.status !== "created" &&
          session.resumable !== false);
      if (payload.document_path) summary.textContent = `Sessions scoped to ${payload.document_path}.`;
      clearHistory.setSessions(sessions);
      const newSession = sessionOption({ name: "New session" });
      newSession.querySelector("input").checked = true;
      list.replaceChildren(newSession, ...sessions.map(sessionOption));
      nameInput.value = "";
      submit.textContent = "Start";
    }

    const clearHistory = configureClearHistory({
      dialog, submit, error, contextUrl, refreshHistory, binary, getContextId,
      endpoint: `${historyEndpoint}/clear`, scope,
    });
    await refreshHistory();
    if (workspace !== getContextId()) return null;
    document.body.append(dialog);

    form.onchange = ({ target }) => {
      if (target.name !== "ad-hoc-session") return;
      submit.textContent = target.value ? "Resume" : "Start";
      nameInput.value = target.dataset.sessionName || "";
      error.hidden = true;
    };
    customInput.onfocus = () => {
      if (!customRadio.checked) nameInput.value = "";
      customRadio.checked = true;
      submit.textContent = "Resume";
      error.hidden = true;
    };

    return new Promise(resolve => {
      const finish = choice => {
        dialog.close();
        dialog.remove();
        dismissSessionChooser = () => {};
        resolve(choice);
      };
      dismissSessionChooser = () => finish(null);
      const cancel = () => { if (clearHistory.dismiss()) finish(null); };
      dialog.querySelector(".ad-hoc-session-close").onclick = cancel;
      dialog.querySelector(".ad-hoc-session-cancel").onclick = cancel;
      dialog.oncancel = event => { event.preventDefault(); cancel(); };
      form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled) return;
        const selected = form.querySelector('input[name="ad-hoc-session"]:checked');
        const choice = sessionChoice(selected, customInput.value.trim(), supportsServiceSessions);
        if (!choice) {
          showError(supportsServiceSessions ? "Enter a session ID." : "Enter a valid Codex or OpenCode session ID.");
          return;
        }
        const name = nameInput.value.trim();
        if (!name) {
          showError("Enter a session name.");
          nameInput.focus();
          return;
        }
        if (selected.dataset.selectionStatus === "unresolved" && !await confirmUnresolvedAgent(binary)) {
          return;
        }
        if (workspace !== getContextId() || !dialog.open) return;
        finish({ ...choice, name, agentBinary: binary });
      };
      dialog.showModal();
    });
  }

  function chooseCreativeSession({
    contextUrl, getContextId, agentBinary,
    scope = "general", documentPath = "", activeTarget = null,
  }) {
    return chooseSession({
      contextUrl, getContextId, agentBinary, supportsServiceSessions: true,
      historyEndpoint: "/api/creative/agent/sessions",
      scope: { scope, active_document: documentPath, active_target: activeTarget },
      historyQuery: {
        scope, active_document: documentPath,
        target_type: activeTarget?.type || "", target_path: activeTarget?.path || "",
      },
    });
  }

  function ensureClearHistoryDialog(chooser) {
    const existing = chooser.querySelector(".ad-hoc-clear-dialog");
    if (existing) return existing;
    const dialog = document.createElement("dialog");
    dialog.className = "ad-hoc-session-dialog ad-hoc-clear-dialog";
    dialog.setAttribute("aria-label", "Clear session history");
    dialog.innerHTML = `
      <div class="ad-hoc-session-form ad-hoc-clear-form">
        <header class="ad-hoc-session-header">
          <div><h2>Clear session history</h2>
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
    chooser.append(dialog);
    return dialog;
  }


  function configureClearHistory({
    dialog, submit, error, contextUrl, refreshHistory, endpoint, scope = {},
    getContextId, binary,
  }) {
    const workspace = getContextId();
    const clearButton = dialog.querySelector(".ad-hoc-clear-open");
    const clearDialog = ensureClearHistoryDialog(dialog);
    const clearList = clearDialog.querySelector(".ad-hoc-clear-list");
    const selectAll = clearDialog.querySelector(".ad-hoc-clear-select-all");
    const clearError = clearDialog.querySelector(".ad-hoc-clear-error");
    const deleteBox = clearDialog.querySelector(".ad-hoc-delete-history");
    const deleteWarning = clearDialog.querySelector(".ad-hoc-delete-warning");
    const confirmClear = clearDialog.querySelector(".ad-hoc-clear-confirm");
    const cancelClear = clearDialog.querySelector(".ad-hoc-clear-cancel");
    let visibleSessions = [];
    let clearing = false;
    function selectedClearIds() {
      return [...new Set([...clearList.querySelectorAll('input[type="checkbox"]:checked')]
        .map((input) => input.value).filter(Boolean))];
    }
    function updateClearSelection() {
      confirmClear.disabled = clearing || selectedClearIds().length === 0;
    }
    clearButton.onclick = () => {
      clearList.replaceChildren(...visibleSessions.map((session, index) => {
        const option = sessionOption(session);
        const input = option.querySelector("input");
        input.type = "checkbox";
        input.value = session.provider_session_id;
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
      if (workspace !== getContextId()) return;
      const ids = selectedClearIds();
      if (!ids.length || clearing) return;
      clearing = true;
      confirmClear.disabled = true;
      cancelClear.disabled = true;
      selectAll.disabled = true;
      clearList.querySelectorAll("input").forEach((input) => { input.disabled = true; });
      clearButton.disabled = true;
      submit.disabled = true;
      deleteBox.disabled = true;
      clearError.hidden = true;
      error.hidden = true;
      try {
        const response = await fetch(contextUrl(endpoint), {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({agent_binary: binary, session_ids: ids, delete_history: deleteBox.checked, ...scope}),
        });
        const payload = await response.json().catch(() => ({error: "Could not clear sessions."}));
        if (!response.ok) throw new Error(payload.error || "Could not clear sessions.");
        if (workspace !== getContextId()) return;
        clearDialog.close();
        await refreshHistory();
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
        deleteBox.disabled = false;
      }
    };
    return {
      setSessions(sessions) {
        if (clearDialog.open) clearDialog.close();
        const byId = new Map();
        for (const session of sessions) {
          if (session.provider_session_id && session.resumable !== false &&
              session.status !== "running" && session.status !== "created") {
            byId.set(session.provider_session_id, session);
          }
        }
        visibleSessions = [...byId.values()];
        clearButton.disabled = clearing || visibleSessions.length === 0;
      },
      dismiss() {
        if (clearing) return false;
        if (clearDialog.open) clearDialog.close();
        return true;
      },
    };
  }

  window.ElectroBoyAgentPaneTools = {
    mount, configureAgentChoice, chooseAgentForLaunch, confirmUnresolvedAgent,
    chooseSession, chooseCreativeSession, dismissSessionChooser: () => dismissSessionChooser(),
  };
})();
