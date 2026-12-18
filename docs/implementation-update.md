# Implementation Update Plan

## Commit Ownership

ElectroBoy remains responsible for stage movement, policy enforcement, gate
checks, durable state, and commit verification. AI agents remain responsible
for implementation work and complex git judgment during code phases, including
conflict resolution and granular implementation commits.

Baseline documentation commits happen at human approval points. These commits
capture the accepted state of each planning artifact after the user has
approved it.

## Approval-Time Baseline Commits

`electroboy requirements-approve` commits the accepted requirements baseline:

- `docs/requirements.md`

`electroboy design-approve` commits the accepted design baseline and the latest
design-review summary:

- `docs/detailed-design.md`
- `docs/design-review.md`

`electroboy plan-approve` commits the accepted implementation plan baseline:

- `docs/implementation-plan.md`

`electroboy validation-approve` commits the accepted implementation and
validation handoff artifacts:

- `docs/implementation-log.md`
- `docs/implementation-report.md`
- `docs/validation-report.md`

Each approval command should record the resulting commit SHA in the activity
log. The command should not advance the pipeline if the expected baseline
artifact cannot be committed or verified.

## Design Review Stage

`electroboy design-review` should keep the Rich/plain progress output and keep
generating `docs/design-review.md`.

It should not create a git commit during the review stage. The review stage
produces the summary artifact; `electroboy design-approve` commits that summary
with the accepted design baseline.

## Code Stage Artifacts

`electroboy code` should generate two implementation artifacts:

- `docs/implementation-log.md`
- `docs/implementation-report.md`

`docs/implementation-log.md` is the chronological audit trail. It should record
phase starts, coding events, review events, test-review events, files changed,
review findings, fixes, reruns, phase commit SHAs, and design or plan drift
found during implementation.

`docs/implementation-report.md` is the end-of-code handoff summary. It should
describe what is currently implemented, completed phases and commits, important
review notes, known limitations before validation, and any design or plan
deviations.

Neither implementation artifact should include smoke test or final validation
results.

## Validation Stage Artifact

`electroboy validate` remains responsible for validation results. Its
validation report should be written to `docs/validation-report.md` and should
include full-suite results, smoke tests when configured, artifact-declared
validation commands, operator-supplied validation commands, failures, and
validation issues.

Validation results belong in the validation report, not in
`docs/implementation-log.md` or `docs/implementation-report.md`.

Passing validation should prove that the implementation is ready for approval,
but the accepted validation baseline is recorded by `electroboy
validation-approve`. That command commits the implementation log, implementation
report, and validation report together.

## Policy Summary

- Authoring and review commands produce or update artifacts.
- Human approval commands commit accepted baselines.
- Code phases rely on AI agents for implementation commits and complex git
  judgment.
- ElectroBoy verifies required commits and records commit SHAs before advancing
  gates.
