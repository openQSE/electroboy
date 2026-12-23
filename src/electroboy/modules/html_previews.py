"""Prepare local HTML image references for the sandboxed document viewer."""

import base64
import html
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


def prepare_html_previews(rendered: str, root: Path, document: Path) -> str:
    if "<img" not in rendered.lower():
        return rendered

    offsets = [0]
    for line in rendered.split("\n"):
        offsets.append(offsets[-1] + len(line) + 1)
    parts = []
    cursor = 0

    class ImageParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            nonlocal cursor
            if tag != "img":
                return
            attributes = dict(attrs)
            source = attributes.get("src") or ""
            try:
                url = urlsplit(source)
            except ValueError:
                return
            path = Path(unquote(url.path))
            if path.suffix.lower() not in {".html", ".htm"}:
                return
            title = html.escape(attributes.get("alt") or path.name)
            try:
                if url.scheme or url.netloc or path.is_absolute():
                    raise ValueError
                target = (document.parent / path).resolve(strict=True)
                if not target.is_relative_to(root) or not target.is_file():
                    raise ValueError
                content = target.read_bytes()
                content.decode("utf-8")
            except (OSError, RuntimeError, ValueError):
                replacement = f'<span role="alert">{title} — HTML preview unavailable</span>'
            else:
                data = base64.b64encode(content).decode("ascii")
                replacement = f'<span data-html-preview="{data}">{title}</span>'
            # Preserve every other byte of the rendered Markdown.
            line, column = self.getpos()
            start = offsets[line - 1] + column
            parts.extend((rendered[cursor:start], replacement))
            cursor = start + len(self.get_starttag_text())

    parser = ImageParser()
    parser.feed(rendered)
    parser.close()
    parts.append(rendered[cursor:])
    return "".join(parts)
