import base64
import tempfile
import unittest
from pathlib import Path

from electroboy.markdown_rendering import render_markdown
from electroboy.modules.html_previews import prepare_html_previews


class HtmlPreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.doc = self.root / "docs" / "readme.md"
        self.doc.parent.mkdir(parents=True)

    def preview(self, markdown):
        return prepare_html_previews(render_markdown(markdown), self.root, self.doc)

    def test_relative_images_are_inert_and_labeled(self):
        content = "<script>alert('π')</script>"
        (self.root / "a b.html").write_text(content, encoding="utf-8")
        page = self.preview("![A & B](../a%20b.html)\n\n![Other](../a%20b.html)")
        self.assertEqual(page.count(base64.b64encode(content.encode()).decode()), 2)
        self.assertIn("A &amp; B", page)
        self.assertNotIn("<script>", page)

    def test_unavailable_or_disallowed_targets(self):
        outside = self.root.parent / "private.html"
        outside.write_text("private", encoding="utf-8")
        (self.root / "escape.html").symlink_to(outside)
        (self.root / "bad.htm").write_bytes(b"\xff")
        for path in ("missing.html", "../bad.htm", "../escape.html",
                     "../../private.html", "%2Fprivate.html", str(outside),
                     outside.as_uri(), "https://example.org/a.html", "//host/a.html"):
            with self.subTest(path=path):
                page = self.preview(f"![Example]({path})")
                self.assertIn("HTML preview unavailable", page)
                self.assertNotIn("data-html-preview", page)

    def test_other_markdown_is_unchanged(self):
        text = ("[Link](a.html) ![Image](image.png) `![Code](a.html)`\n\n"
                "```markdown\n![Code](a.html)\n```\n\n```mermaid\ngraph TD\n```")
        self.assertEqual(self.preview(text), render_markdown(text))
