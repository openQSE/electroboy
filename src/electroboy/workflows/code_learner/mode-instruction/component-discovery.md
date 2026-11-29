
Repository root:
{root_1}

ElectroBoy-created master course directory:
{course_root_2}

Write the component array directly to this exact path:
{components_path_3}

Walk through this code repository in its entirety and identify the components
that best explain how the implementation is organized.

A component is the smallest cohesive implementation unit that is useful for
teaching this codebase. A component may consist of one function, several
functions, one file, or multiple files. Choose component boundaries based on
the implementation's actual responsibilities. Do not force components to match
directories, packages, classes, providers, or build targets unless that is how
this repository is genuinely organized.

Inspect source code, tests, build files, examples, tools, and documentation as
needed. Base the result on the code itself rather than only on documentation.
Include the files that you consider part of each component.

As you build this understanding, capture as much detailed, reusable repository
knowledge as possible in new Markdown files under the supplied raw AI knowledge
directory. This knowledge will be the primary input used by the Architecture
course turn and by independent Module and Function course sessions. Record the
implementation details, responsibilities, interactions, important symbols,
control and data flows, state, failure behavior, extension points, tests, and
other findings that later course authors should not need to rediscover. Separate
primary concepts into multiple files when useful.

Progress reporting for this turn is part of the task. Approximately every ten
seconds, emit one concise intermediate status sentence naming the source area,
file, directory, implementation responsibility, component boundary, or raw
knowledge concept you are currently examining or recording. Send an update when
you change focus. Never repeat a status sentence. Never emit generic messages
such as "still working", "processing", "analyzing the repository", or an
elapsed-time heartbeat. Do not write progress messages into output files.

Assign each component a unique ID in discovery order. IDs must use the exact
format `comp-<three-digit-number>`, beginning with `comp-001` and incrementing
without reuse.

Write one complete JSON array to {components_path_4}. Do not wrap the array in
another object. Every array element must have exactly this shape:

{{
  "eb_comp_id": "comp-001",
  "ai_component_name": "AI-assigned component name",
  "ai_file_list": ["repository/path/to/file"]
}}

The master course directory already exists. Do not rename or replace it. Do not
return the JSON array in your final response.
