(function () {
  "use strict";

  const viewerUrl = document.currentScript.src;
  const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
    "img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'";

  // This function runs inside the opaque sandbox. Keep it independent of the host.
  function insideFrame(preview) {
    if (!preview) return;
    addEventListener("load", () => {
      const drawings = document.querySelectorAll("main svg[viewBox]");
      const drawing = drawings[0];
      const target = document.querySelector("[data-electroboy-preview]") ||
        (drawings.length === 1 && drawing.viewBox.baseVal.width >= 400 &&
          drawing.getBoundingClientRect().width >= innerWidth / 2 ? drawing : null);
      const style = document.createElement("style");
      style.textContent = "html { overflow: hidden !important }";
      if (target) {
        // Retain the DOM and script references while removing surrounding layout.
        for (let node = target; node.parentElement; node = node.parentElement) {
          for (const sibling of node.parentElement.children) {
            if (sibling !== node) sibling.style.setProperty("display", "none", "important");
          }
          node.parentElement.setAttribute("data-preview-container", "");
        }
        target.setAttribute("data-preview-content", "");
        style.textContent += `
          [data-preview-container], [data-preview-content] {
            display: block !important; position: static !important;
            width: 100% !important; height: auto !important;
            min-width: 0 !important; min-height: 0 !important;
            max-width: none !important; max-height: none !important;
            margin: 0 !important; padding: 0 !important; border: none !important;
            overflow: hidden !important;
          }`;
      }
      document.head.append(style);
      let lastHeight;
      const measure = () => {
        const height = Math.ceil(target ? target.getBoundingClientRect().height :
          Math.max(document.body.scrollHeight, document.body.getBoundingClientRect().bottom));
        if (height > 0 && height !== lastHeight) {
          lastHeight = height;
          parent.postMessage({ type: "electroboy:preview-size", height }, "*");
        }
      };
      new ResizeObserver(measure).observe(target || document.body);
      measure();
    });
  }

  function mount(host, source, title, preview) {
    const frame = document.createElement("iframe");
    frame.title = title;
    frame.setAttribute("sandbox", "allow-scripts");
    frame.style.cssText = "display:block;border:0;width:100%;height:100%";
    if (preview) {
      frame.inert = true;
      frame.tabIndex = -1;
      frame.style.cssText += ";pointer-events:none;transform-origin:top left;width:1280px";
      let height = 720;
      function fit() {
        if (!host.clientWidth) return;
        const scale = host.clientWidth / 1280;
        frame.style.transform = `scale(${scale})`;
        frame.style.height = `${height}px`;
        host.style.height = `${Math.ceil(height * scale)}px`;
      }
      function receive(event) {
        if (event.source !== frame.contentWindow || event.origin !== "null" ||
            event.data?.type !== "electroboy:preview-size") return;
        const value = event.data.height;
        if (!Number.isFinite(value) || value <= 0) return;
        height = Math.min(value, 4096);
        fit();
      }
      const observer = new ResizeObserver(fit);
      observer.observe(host);
      addEventListener("message", receive);
      addEventListener("pagehide", (event) => {
        if (event.persisted) return;
        observer.disconnect();
        removeEventListener("message", receive);
      });
    }
    frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${policy}">
      <script>(${insideFrame})(${preview})<\/script>` + source;
    host.append(frame);
  }

  function openViewer(encoded, title, error) {
    const popup = window.open("", "_blank", "popup=yes,width=1280,height=850,resizable=yes");
    if (!popup) {
      error.textContent = "Allow popups to open this HTML preview.";
      return;
    }
    error.textContent = "";
    popup.opener = null;
    const doc = popup.document;
    doc.title = title;
    doc.body.style.cssText = "margin:0;height:100vh";
    doc.body.dataset.htmlInteractive = encoded;
    // Load in the popup's own realm so it survives navigation in the file pane.
    const script = doc.createElement("script");
    script.src = viewerUrl;
    doc.head.append(script);
  }

  function decode(data) {
    return new TextDecoder().decode(Uint8Array.from(atob(data), c => c.charCodeAt(0)));
  }

  if (document.body.hasAttribute("data-html-interactive")) {
    mount(document.body, decode(document.body.dataset.htmlInteractive), document.title, false);
    return;
  }
  for (const host of document.querySelectorAll("[data-html-preview]")) {
    const title = host.textContent || "HTML preview";
    const encoded = host.dataset.htmlPreview;
    host.replaceChildren();
    host.style.cssText = "display:block;position:relative;overflow:hidden;width:100%;height:1px";
    const button = document.createElement("button");
    button.type = "button";
    button.title = `Open ${title} in a new window`;
    button.setAttribute("aria-label", button.title);
    button.style.cssText = `position:absolute;inset:0;z-index:1;width:100%;cursor:zoom-in;
      background:transparent;border:1px solid var(--doc-border);outline-offset:-3px`;
    const error = document.createElement("span");
    error.setAttribute("role", "alert");
    button.addEventListener("click", () => openViewer(encoded, title, error));
    host.append(button);
    host.after(error);
    mount(host, decode(encoded), title, true);
  }
})();
