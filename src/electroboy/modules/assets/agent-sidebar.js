(function () {
  "use strict";

  let dismiss = () => {};

  const titleKey = id => "electroboy.sidebar.title:" + id;

  function readTitle(id) {
    try { return sessionStorage.getItem(titleKey(id)); }
    catch { return ""; }
  }

  function saveTitle(target, id, title) {
    try { target.sessionStorage.setItem(titleKey(id), title); }
    catch { /* The sidebar still works when browser storage is disabled. */ }
  }

  function sidebarTopic(api, session, focus) {
    const scope = api.historyScope?.();
    const recent = scope?.projectRoot && scope.localSessionId === session.session_id
      ? window.ElectroBoyInputHistory?.loadEntries(scope).at(-1) : "";
    const text = focus.trim() || recent || readTitle(session.session_id) ||
      session.name || session.label || "Sidebar";
    const topic = text.trim().replace(/\s+/g, " ");
    return topic.length > 80 ? topic.slice(0, 79).trimEnd() + "…" : topic;
  }

  function installTitle(header, id) {
    let topic = readTitle(id) || "Sidebar";
    const label = document.createElement("span");
    header.classList.add("agent-sidebar-title");
    header.textContent += ": ";
    header.append(label);
    label.tabIndex = 0;
    label.setAttribute("role", "button");

    function render() {
      label.textContent = topic;
      label.setAttribute("aria-label", "Rename sidebar: " + topic);
      label.title = topic + " — Double-click or press Enter to rename";
    }
    function edit() {
      const input = document.createElement("input");
      input.setAttribute("aria-label", "Sidebar title");
      input.maxLength = 80;
      input.value = topic;
      label.replaceWith(input);
      input.onkeydown = event => {
        event.stopPropagation();
        if (event.key === "Escape") input.value = topic;
        if (event.key === "Enter" || event.key === "Escape") {
          event.preventDefault();
          input.blur();
          label.focus();
        }
      };
      input.onblur = () => {
        topic = input.value.trim() || topic;
        saveTitle(window, id, topic);
        render();
        input.replaceWith(label);
      };
      input.focus();
      input.select();
    }
    header.ondblclick = () => { if (label.parentNode === header) edit(); };
    label.onkeydown = event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        event.stopPropagation();
        edit();
      }
    };
    render();
  }

  function install(host, terminal, api) {
    function paste(session, text) {
      if (!text || api.current()?.session_id !== session.session_id) return;
      const input = api.composer;
      if (session.metadata?.provider !== "codex" || !input) return api.paste(text);
      if (input.disabled || api.current()?.status !== "running") return;
      input.setRangeText(text, input.selectionStart, input.selectionEnd, "end");
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus({ preventScroll: true });
    }

    host.addEventListener("paste", (event) => {
      const session = api.current();
      if (session?.metadata?.provider !== "codex") return;
      event.preventDefault();
      event.stopPropagation();
      paste(session, event.clipboardData?.getData("text/plain"));
    }, true);

    let captured = null;
    host.addEventListener("mousedown", (event) => {
      captured = event.button === 2
        ? { session: api.current(), focus: terminal.getSelection() }
        : null;
    }, true);

    host.addEventListener("contextmenu", (event) => {
      const { session, focus } = captured || { session: api.current(), focus: terminal.getSelection() };
      captured = null;
      if (!session || !session.interactive || session.status !== "running") return;
      event.preventDefault();
      event.stopPropagation();
      dismiss();
      const menu = document.createElement("div");
      menu.className = "agent-sidebar-menu";
      menu.setAttribute("role", "menu");
      const listeners = new AbortController();
      const close = () => {
        listeners.abort();
        menu.remove();
      };
      dismiss = close;
      document.addEventListener("pointerdown", (e) => {
        if (!menu.contains(e.target)) close();
      }, { capture: true, signal: listeners.signal });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") close();
      }, { signal: listeners.signal });
      window.addEventListener("blur", close, { signal: listeners.signal });

      function position() {
        menu.style.left = Math.max(0, Math.min(event.clientX, innerWidth - menu.offsetWidth)) + "px";
        menu.style.top = Math.max(0, Math.min(event.clientY, innerHeight - menu.offsetHeight)) + "px";
      }
      function action(label, run, reason = "") {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.setAttribute("role", "menuitem");
        button.disabled = Boolean(reason);
        button.title = reason;
        button.onclick = async () => {
          if (api.current()?.session_id !== session.session_id) return close();
          try {
            await run();
          } catch (error) {
            api.error(error.message);
          }
        };
        menu.append(button);
      }
      action("Copy", () => {
        close();
        return navigator.clipboard.writeText(focus);
      }, focus ? "" : "Select text to copy");
      action("Paste", async () => {
        close();
        const text = await navigator.clipboard.readText();
        paste(session, text);
      });
      action("Open Sidebar", () => {
        menu.replaceChildren();
        const reason = session.metadata?.provider === "codex"
          ? "" : "This provider does not support idle sidebar creation.";
        for (const [label, mode] of [["Inherit entire context", "inherit"], ["Summary", "summary"]]) {
          action(label, () => {
            close();
            return openWindow(api, session.session_id, mode, focus, sidebarTopic(api, session, focus));
          }, reason);
        }
        position();
      });
      document.body.append(menu);
      position();
    }, true);
  }

  async function openWindow(api, parent, mode, focus, topic) {
    const popup = window.open("", "_blank", "popup=yes,width=1000,height=780,resizable=yes");
    if (!popup) throw new Error("Allow popups to open a sidebar.");
    try {
      const url = new URL(api.paneUrl(), location.origin);
      const response = await fetch(api.contextUrl("/api/agent/sidebars"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          request_id: crypto.randomUUID(), parent_session_id: parent, mode, focus,
        }),
      });
      const result = await response.json();
      if (!response.ok || !result.session_id) throw new Error(result.error || "Sidebar launch failed.");
      url.searchParams.delete("pane_instance_id");
      url.searchParams.set("embedded", "1");
      url.searchParams.set("popped", "1");
      url.searchParams.set("sidebar", "1");
      url.searchParams.set("session_id", result.session_id);
      if (!popup.closed) {
        saveTitle(popup, result.session_id, topic);
        popup.location.replace(url.href);
      }
      api.refresh();
    } catch (error) {
      popup.close();
      throw error;
    }
  }

  window.ElectroBoyAgentSidebar = Object.freeze({ install, installTitle });
})();
