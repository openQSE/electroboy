Commit implementation phase {phase_number_1}: {objective_2}.

Use {requirements_path_3}, {design_path_4}, {plan_path_5}, and
{test_plan_path_6} when present as the approved context.
Use {code_review_path_7} as review context.
Inspect git status before committing.
Commit all uncommitted phase changes according to the commit breakdown
recorded for phase {phase_number_8} in {plan_path_9}. If no explicit
breakdown is present, create one clear phase commit.
Commit only changes that belong to this active phase. Do not stage or
commit work for earlier or later implementation phases. If unrelated
or out-of-phase changes prevent a clean phase commit, stop and report
the conflicting paths.
Do not stage or commit generated review reports such as
docs/code-review*.md, docs/test-review*.md, or docs/reviews/*.md.
Those files are human-readable pipeline output for the operator and
should remain outside phase implementation commits.
If phase changes are in nested git repositories, first ensure each
nested repository is on the active feature branch, commit the nested
repository changes there, then commit the active target repository
changes that record pointers or top-level artifacts.
Never stage or commit .electroboy/ or .agent-pipeline/ internal
runtime state.
The final HEAD commit in the active target repository must identify
phase {phase_number_10} and the phase objective.
Report the commit SHA or SHAs, files committed, and concise
commit_message when finished.