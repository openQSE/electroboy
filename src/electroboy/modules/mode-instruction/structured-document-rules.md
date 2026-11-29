The following rules are required when a document has a JSONL source and a
generated Markdown companion.

- Edit the JSONL file as the source of truth. Do not edit its generated
  Markdown companion by hand.
- Keep stable record identifiers in record fields rather than title text. Use
  human-readable titles.
- Preserve hierarchy with `parent_id` or `heading_level` instead of flattening
  the outline.
- Put prose, lists, tables, and Mermaid diagrams in Markdown-capable body
  fields.
- After changing a source, run `electroboy render-artifact <artifact>` to
  validate the JSONL and regenerate the Markdown companion.
- Inspect the existing records before editing. Preserve schema fields and
  record identifiers that are unrelated to the requested change.

These rules apply regardless of the agent role that performs the edit.