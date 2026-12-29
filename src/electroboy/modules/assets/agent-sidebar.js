(function () {
  "use strict";

  let dismiss = () => {};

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
            return openWindow(api, session.session_id, mode, focus);
          }, reason);
        }
        position();
      });
      document.body.append(menu);
      position();
    }, true);
  }

  async function openWindow(api, parent, mode, focus) {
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
      if (!popup.closed) popup.location.replace(url.href);
      api.refresh();
    } catch (error) {
      popup.close();
      throw error;
    }
  }

  window.ElectroBoyAgentSidebar = Object.freeze({ install });
})();
