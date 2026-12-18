(function () {
  "use strict";

  function create({ source, request, report }) {
    const host = document.createElement("div");
    host.className = "latex-source-host";
    const overlay = document.createElement("div");
    overlay.className = "latex-spell-overlay";
    overlay.setAttribute("aria-hidden", "true");
    const content = document.createElement("div");
    content.className = "latex-spell-content";
    overlay.append(content);
    host.append(overlay, source);
    let timer = null, version = 0, disposed = false, marks = [], checkedText = "";

    function sync() {
      const style = getComputedStyle(source);
      for (const name of ["fontFamily", "fontSize", "fontWeight", "fontStyle", "lineHeight",
        "letterSpacing", "wordSpacing", "textTransform", "paddingTop", "paddingRight",
        "paddingBottom", "paddingLeft", "tabSize"]) content.style[name] = style[name];
      overlay.style.width = source.clientWidth + "px";
      overlay.style.height = source.clientHeight + "px";
      content.style.transform = `translate(${-source.scrollLeft}px, ${-source.scrollTop}px)`;
    }

    function render(text, words) {
      content.replaceChildren();
      marks = []; checkedText = text;
      let offset = 0;
      for (const item of words) {
        if (!Number.isInteger(item.start) || !Number.isInteger(item.end) ||
            item.start < offset || item.end <= item.start || item.end > text.length) continue;
        content.append(document.createTextNode(text.slice(offset, item.start)));
        const mark = document.createElement("span");
        mark.className = "latex-spelling-error";
        mark.textContent = text.slice(item.start, item.end);
        content.append(mark);
        marks.push({ ...item, element: mark });
        offset = item.end;
      }
      content.append(document.createTextNode(text.slice(offset) + "\n"));
      sync();
    }

    function schedule() {
      const current = ++version;
      clearTimeout(timer);
      const text = source.value;
      render(text, []);
      if (source.disabled || !text) { report(""); return; }
      timer = setTimeout(async () => {
        try {
          const result = await request(text);
          if (disposed || current !== version || source.value !== text) return;
          render(text, result.misspellings || []);
          report("");
        } catch (error) {
          if (!disposed && current === version) report("Spell check unavailable: " + (error.message || String(error)));
        }
      }, 600);
    }
    source.addEventListener("input", schedule);
    source.addEventListener("scroll", sync);
    const resize = typeof ResizeObserver === "function" ? new ResizeObserver(sync) : null;
    resize?.observe(source);
    function atPoint(x, y) {
      if (source.value !== checkedText) return null;
      for (const item of marks) {
        for (const rect of item.element.getClientRects()) {
          if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) {
            return { start: item.start, end: item.end, word: source.value.slice(item.start, item.end),
              suggestions: Array.isArray(item.suggestions) ? item.suggestions : [], text: checkedText };
          }
        }
      }
      return null;
    }
    return { host, schedule, sync, atPoint, dispose() {
      disposed = true; version++; clearTimeout(timer); resize?.disconnect();
      source.removeEventListener("input", schedule); source.removeEventListener("scroll", sync);
    } };
  }

  window.ElectroBoyLatexSpellcheck = { create };
})();
