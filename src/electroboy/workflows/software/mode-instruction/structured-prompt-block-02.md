Edit {jsonl_path_1} directly as the source of truth.
Do not edit {markdown_path_2} by hand.
Use human-readable titles; keep record ids out of title text.
For nested sections, set parent_id or heading_level instead of
flattening the document outline.
After each JSONL edit, run `electroboy render-artifact {artifact_3}`
as the only way to update {markdown_path_4} for live review.