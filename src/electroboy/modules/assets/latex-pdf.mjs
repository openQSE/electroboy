// PDF rendering and coordinate conversion for the LaTeX workspace.
export async function renderPages({ pdf, pdfjs, container, scale, onDoubleClick, isCurrent }) {
  container.replaceChildren();
  for (let number = 1; number <= pdf.numPages; number++) {
    const page = await pdf.getPage(number);
    if (!isCurrent()) return;
    const viewport = page.getViewport({ scale });
    const wrapper = document.createElement("div");
    wrapper.className = "latex-pdf-page";
    wrapper.dataset.page = String(number);
    wrapper.style.width = `${viewport.width}px`;
    wrapper.style.height = `${viewport.height}px`;
    wrapper.style.setProperty("--scale-factor", String(viewport.scale));
    const canvas = document.createElement("canvas");
    canvas.width = viewport.width; canvas.height = viewport.height;
    const layer = document.createElement("div");
    layer.className = "latex-pdf-text-layer";
    wrapper.append(canvas, layer); container.append(wrapper);
    await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
    if (!isCurrent()) return;
    const text = new pdfjs.TextLayer({ textContentSource: page.streamTextContent(), container: layer, viewport });
    await text.render();
    if (!isCurrent()) return;
    wrapper.addEventListener("dblclick", event => {
      const rect = wrapper.getBoundingClientRect();
      const point = viewport.convertToPdfPoint((event.clientX - rect.left) * viewport.width / rect.width,
        (event.clientY - rect.top) * viewport.height / rect.height);
      onDoubleClick(number, point[0] - page.view[0], page.view[3] - point[1]);
    });
    wrapper._latexViewport = viewport;
    wrapper._latexView = page.view;
  }
}

export function revealLocation(container, location) {
  const page = container.querySelector(`.latex-pdf-page[data-page="${location.page}"]`);
  if (!page || !page._latexViewport) throw new Error("PDF page is unavailable");
  const view = page._latexView;
  const point = page._latexViewport.convertToViewportPoint(view[0] + location.x, view[3] - location.y);
  const marker = document.createElement("div");
  marker.className = "latex-pdf-location";
  marker.style.left = `${point[0]}px`; marker.style.top = `${point[1]}px`;
  page.append(marker);
  const bounds = container.getBoundingClientRect(), target = marker.getBoundingClientRect();
  container.scrollTop += target.top - bounds.top - bounds.height / 2;
  if (target.left < bounds.left) container.scrollLeft += target.left - bounds.left;
  else if (target.right > bounds.right) container.scrollLeft += target.right - bounds.right;
  setTimeout(() => marker.remove(), 3000);
}
