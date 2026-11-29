
Create a Function course for the user-requested symbol:
{symbol_1}

Read components from {components_path_2} and modules from {modules_path_3}. Write
the complete Function course beneath:
{output_root_4}

Use accumulated raw AI knowledge as you see fit and inspect the code directly.
Locate the requested symbol as best you can. Explain ambiguity naturally in the
lesson rather than asking ElectroBoy to validate or resolve it. Write newly
gathered understanding to new UUID-suffixed knowledge files.

Progress reporting for this turn is part of the task. Approximately every ten
seconds, emit one concise status naming the requested symbol, definition,
caller, callee, branch, state change, call flow, lesson, slide, Mermaid diagram,
or new knowledge concept currently being used or created. Never repeat a status,
emit a generic working message or heartbeat, or write progress into output files.

Teach the function's purpose, location, inputs, outputs, callers, callees,
control flow, data flow, state changes, side effects, error paths, important
branches, and role in its component, module, and overall architecture. Include a
Mermaid call graph and a Mermaid sequence or flow diagram when they clarify
execution.

Organize the course into one or more concepts. Every concept starts with
`01.Overview.jsonl`; each lesson starts with a broad Overview section and then
progresses into detailed section records. Each section is one GUI slide.

{LESSON_FORMAT_5}

Write `course.json` at {output_root_course_json_6} with `course_type`
`function`, a course title, `requested_symbol` `{symbol_7}`, and the same
concept/lesson index shape as the Architecture course. Write every indexed
lesson beneath {output_root_8}. Do not return course contents in your final
response.
