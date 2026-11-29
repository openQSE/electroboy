
You have already inspected this repository, identified its components, and
organized those components into modules.

Read the complete persisted component array from:
{components_path_1}

Read the complete persisted module array from:
{modules_path_2}

The accumulated raw AI knowledge directory is:
{raw_knowledge_3}

Write the complete Architecture course beneath this exact directory:
{output_root_4}

Before authoring the course, read and use the accumulated raw AI knowledge as
the primary source for the repository understanding gathered during component
and module discovery. Reuse the live context from those turns. Do not repeat a
repository-wide code dive. Inspect targeted source files only when accumulated
knowledge has a material gap that prevents a clear or accurate lesson.

Progress reporting for this turn is part of the task. Approximately every ten
seconds, emit one concise intermediate status sentence naming the raw knowledge
concept, architectural concept, lesson, slide, or Mermaid diagram you are
currently using or creating. Send an update when you change focus. Never repeat
a status sentence. Never emit generic messages or elapsed-time heartbeats. Do
not write progress messages into course or knowledge files.

Organize the course around the primary architectural concepts needed to
understand the system. Give every concept one or more lessons. Number concept
directory names in course order. Every concept's first lesson must be named
`01.Overview.jsonl`; number later lessons in order.

{LESSON_FORMAT_5}

Start every lesson with a broad Overview slide, then add progressively more
detailed slides and vertical deep dives. Ground the course in the implementation
knowledge already collected. Include concrete file paths, important symbols,
control and data flow, state changes, extension points, failure paths, tests,
and operational constraints wherever they improve the lesson.

Use fenced Mermaid diagrams in `body` fields whenever they increase clarity.
The first lesson of the first concept must include an architectural component or
flowchart diagram showing primary modules and their interactions, plus at least
one sequence diagram showing an important end-to-end runtime flow. Any Mermaid
diagram type may be used when useful.

Write `course.json` at {output_root_course_json_6} with this shape:
{{
  "course_type": "architecture",
  "course_title": "Repository Architecture",
  "concepts": [{{
    "directory_name": "01.Concept-Name",
    "concept_title": "Concept Name",
    "lessons": [{{
      "file_name": "01.Overview.jsonl",
      "lesson_title": "Overview"
    }}]
  }}]
}}

Write every indexed lesson beneath {output_root_7}. Create all required
directories and files. Do not return course contents in your final response.
