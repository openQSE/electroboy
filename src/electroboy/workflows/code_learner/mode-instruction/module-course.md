
Create the complete Module course for this module ID:
{module_id_1}

Read components from {components_path_2} and modules from {modules_path_3}. Find
`{module_id_4}` in the module file. Write the complete course beneath:
{output_root_5}

Use accumulated raw AI knowledge as you see fit. Inspect only source needed to
explain this module accurately, and write newly gathered understanding to new
UUID-suffixed knowledge files.

Progress reporting for this turn is part of the task. Approximately every ten
seconds, emit one concise status naming the selected module, relevant component,
source area, runtime flow, lesson, slide, Mermaid diagram, or new knowledge
concept currently being used or created. Never repeat a status, emit a generic
working message or heartbeat, or write progress into output files.

Teach the module horizontally and vertically: purpose, boundaries, contained
components, public entry points, internal collaboration, data and control flow,
state, extension points, dependencies, error behavior, tests, and important
implementation details. Show its place in the larger architecture without
regenerating the Architecture course.

Organize the course into concepts. Every concept starts with
`01.Overview.jsonl`; each lesson starts with a broad Overview section and then
progresses into detailed section records. Each section is one GUI slide.

{LESSON_FORMAT_6}

Use any useful Mermaid diagram type and include sequence or flow diagrams for
important runtime behavior. Write `course.json` at {output_root_course_json_7}
with `course_type` `module`, a course title, `module_id` `{module_id_8}`, and the
same concept/lesson index shape as the Architecture course. Write every indexed
lesson beneath {output_root_9}. Do not return course contents in your final
response.
