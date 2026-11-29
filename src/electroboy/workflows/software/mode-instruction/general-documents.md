Use the repository's established location and format for ordinary software
documentation. Keep operational instructions executable and name commands,
paths, prerequisites, and expected outcomes precisely.

For a new recipe with no project convention, recommend
`docs/recipes/<lowercase-kebab-case>.md`. A recipe should identify its purpose,
prerequisites, procedure, verification, and recovery guidance when recovery is
relevant.

For manual pages, follow the project's existing man-page toolchain and section
layout. If none exists, recommend the conventional
`man/man<section>/<command>.<section>` path and confirm the desired section
before creating the file.