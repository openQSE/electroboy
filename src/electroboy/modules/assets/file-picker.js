(function () {
  "use strict";

  let sequence = 0;

  function pick(mode, { path, projectRoot, contextUrl = url => url } = {}) {
    return new Promise((resolve, reject) => {
      const channel = "picker-" + ++sequence;
      const popup = window.open("", "_blank", "popup,width=980,height=720,resizable=yes");
      if (!popup) return reject(new Error("File browser popup blocked"));

      function finish(value, error) {
        clearInterval(timer);
        window.removeEventListener("message", receive);
        window.removeEventListener("pagehide", cancel);
        if (!popup.closed) popup.close();
        if (error) reject(error);
        else resolve(value);
      }
      function cancel() {
        finish(null);
      }
      function receive(event) {
        const data = event.data;
        if (event.origin !== location.origin || event.source !== popup ||
            data?.type !== "electroboy-file-browser-select" ||
            data.mode !== mode || data.selection_channel !== channel ||
            typeof data.path !== "string" || !data.path) return;
        finish(data.path);
      }
      const timer = setInterval(() => {
        if (popup.closed) cancel();
      }, 250);
      window.addEventListener("message", receive);
      window.addEventListener("pagehide", cancel);
      // Reserve the popup during the user gesture, before resolving the project.
      async function navigate() {
        const root = await (typeof projectRoot === "function" ? projectRoot() : projectRoot);
        const directory = await (typeof path === "function" ? path() : path);
        if (popup.closed) return;
        const params = new URLSearchParams({
          mode, path: directory || root || ".", selection_channel: channel,
        });
        if (root) params.set("history_project", root);
        popup.location.replace(contextUrl("/file-browser?" + params));
      }
      navigate().catch(error => finish(null, error));
    });
  }

  window.ElectroBoyFilePicker = {
    pickFile: options => pick("file-open", options),
    pickFolder: options => pick("folder-open", options),
  };
})();
