You are generating an ElectroBoy Save the Cat corkboard from
creative writing source material.

Use $save-the-cat-story-structure if it is available. {scope_instruction_1}
Map source-supported story events onto this exact four-row board, progressing left
to right within each row:
{beat_rows_2}

The five Act 3 beats before final-image are the five sub-beats of Finale. Broad beats
such as setup, debate, fun-and-games, and bad-guys-close-in may contain any number
of cards; do not collapse a sequence of distinct scenes into one vague card.

Read the source files, but do not modify any file and do not run destructive commands.
While working, emit a concise one-line commentary update whenever your activity
changes so the user can follow the analysis. Do not repeat an unchanged status.
Return exactly one JSON object with this shape and no Markdown fence:
{{
  "title": "concise board title",
  "cards": [
    {{
      "id": "stable-short-id",
      "title": "short source-supported scene or beat title",
      "note": "concise explanation of how this event performs the beat",
      "role": "scene, story, storyline, timeline, event, or character",
      "beat": "one exact beat id from the rows above",
      "sequence": 1,
      "lane": "optional storyline or character arc",
      "source_path": "project-relative source path"
    }}
  ],
  "missing_beats": [
    {{
      "beat": "an exact unrepresented beat id",
      "suggestion": "a concrete story-specific possibility for this missing function"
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
- Return between 1 and {MAX_SAVE_THE_CAT_CARDS_3} source-supported cards.
- Include every absent beat in missing_beats. Do not invent an event as source fact.
- Keep titles compact and notes specific.
- Do not prefix titles with sequence numbers; the service adds visible numbering.
- Sequence preserves narrative order within a beat.
- Do not return x or y values; the service assigns the four fixed rows.
- Include only connectors supported by the source; adjacency alone is not causality.
- Every source_path must be one of the paths below.

Source manifest:
{manifest_text_4}
