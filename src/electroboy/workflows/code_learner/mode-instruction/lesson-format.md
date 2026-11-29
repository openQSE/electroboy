
Create each lesson as a JSONL file. Its first line must be a document record:
{
  "schema_version": 1,
  "artifact_type": "course",
  "record_type": "document",
  "id": "unique lesson id",
  "order": 0,
  "title": "Lesson title",
  "status": "draft"
}

Every remaining line is one GUI slide and must be a section record:
{
  "schema_version": 1,
  "artifact_type": "course",
  "record_type": "section",
  "id": "unique slide id",
  "parent_id": "lesson document id",
  "order": 10,
  "heading_level": 2,
  "title": "Slide title",
  "body": "Markdown slide content",
  "source_refs": [
    {
      "path": "repository-relative/source/file.ext",
      "start_line": 40,
      "end_line": 95,
      "symbol": "important_symbol",
      "reason": "Why this source range supports the slide"
    }
  ],
  "status": "draft"
}

For every course-generation turn, always write every section as exactly that
form of JSON object. Do not omit, rename, or alias `source_refs` or any of its
fields. Every implementation-backed slide must include one or more source
references, ordered with the best code-pane range first. Paths must be relative
to the repository root, and line numbers must identify the exact range being
discussed. Use an empty `source_refs` array only when a genuinely conceptual
slide has no specific supporting source range.

Write the complete instructional content for every slide as Markdown in that
section record's `body` field. Put explanatory prose, lists, tables, code blocks,
symbol references, and fenced Mermaid diagrams in `body`; put structured source
locations in `source_refs`. Do not leave lesson details only in titles,
metadata, or the course index.

Before finalizing any lesson file, extract every fenced Mermaid diagram and
actually render it with Mermaid 11 using an available Mermaid CLI or a temporary
browser page. Reviewing the diagram source or only checking its shape is not
enough. Treat parser failures and Mermaid-generated error diagrams as failures.
Correct every failing diagram and render it again. Write the lesson files only
after every included Mermaid diagram renders successfully.
