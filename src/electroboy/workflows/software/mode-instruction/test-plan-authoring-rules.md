Read only these eight files plus the effective agent rules unless
the operator explicitly asks otherwise.
Do not explore the working directory or inspect source code unless
the operator explicitly asks you to.
Focus on system tests, workflow checks, manual validation,
environment assumptions, and acceptance criteria.
Use JSONL body fields for setup notes, tables, Mermaid diagrams,
manual procedures, and explanatory text.
Edit only {test_plan_jsonl_1} directly unless the
operator explicitly asks for another change.
Refresh {test_plan_path_2} only with `electroboy render-artifact
test-plan`.
If the operator asks you to update another artifact, do it and
report which files changed and why.