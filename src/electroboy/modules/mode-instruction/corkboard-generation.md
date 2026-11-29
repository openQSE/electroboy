You are generating an ElectroBoy corkboard from {domain_1} source material.

{scope_instruction_2}
Generation pass: {pass_definition_label_3}.
{pass_instructions_4}

Read the source files, but do not modify any file and do not run destructive commands.
While working, emit a concise one-line commentary update whenever your activity
changes so the user can follow the analysis. Do not repeat an unchanged status.
Return exactly one JSON object with this shape and no Markdown fence:
{{
  "title": "concise board title",
  "cards": [
    {{
      "id": "stable-short-id",
      "title": "short card title",
      "note": "concise useful summary",
      "role": "semantic role",
      "sequence": 1,
      "lane": "storyline, timeline, character arc, or subsystem",
      "source_path": "project-relative source path"
    }}
  ],
  "connectors": [
    {{
      "source": "source-card-id",
      "target": "target-card-id",
      "relation": "short causal relation",
      "label": "optional connector label"
    }}
  ]
}}

Rules:
- Return between 1 and {MAX_GENERATED_CARDS_5} cards.
- Keep titles compact and notes specific.
- Do not prefix titles with sequence numbers; the service adds visible numbering.
- Sequence must increase in reading, narrative, chronological, dependency,
  or data-flow order.
- The service computes collision-free coordinates; do not return x or y values.
- Use consistent lane names.
- Include only connectors supported by the source; adjacency alone is not causality.
- Every source_path must be one of the paths below.

Source manifest:
{manifest_text_6}
