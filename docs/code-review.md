# Code Review

Review scope: current `main` at `ed14bb4` across source, tests, README, and
pipeline design documents.

Verification run:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m ai_pipeline --help
```

Result: 61 unit tests passed and the CLI help loaded.

## Findings

### Blocker: Review commands invoke agents before stage gates pass

`document` invokes the configured documentation runtime before it evaluates the
documentation stage order gate. The gate check happens inside `_cmd_docs_review`,
after `_invoke_agent_role` has already run (`src/ai_pipeline/cli.py:770` and
`src/ai_pipeline/cli.py:786`). `design-review` has the same shape: it invokes
the design review runtime before `_cmd_stage(... design-review ...)` performs
the stage-order check (`src/ai_pipeline/cli.py:566` through
`src/ai_pipeline/cli.py:585`).

This violates the implementation-plan requirement that mutating commands pass
stage-order checks before invoking agents, and it lets a write-capable configured
runtime modify the workspace while the run is still at an earlier stage. I
reproduced this with a `documentation` generic CLI runtime that writes
`EARLY_WRITE`: running `ai-pipeline document` immediately after `init` failed
with `active stage is requirements, not docs-review`, but the file had already
been written.

Fix: perform the relevant `engine.stage_order(...)` and predecessor-gate checks
before invoking any review/documentation runtime. For `design-review`, complete
the design stage when appropriate, reload the manifest, then verify that
`design-review` is the active stage before invoking the design review agent.

### Blocker: Unstructured agent prose is treated as a passing review

The runtime parsers fail open for review agents. `GenericCliRuntime` returns
`AgentResult(ok=True)` for empty stdout and for any non-JSON stdout
(`src/ai_pipeline/adapters/generic_cli.py:70`). `CodexExecRuntime` also returns
`ok=True` when the final message is not structured JSON
(`src/ai_pipeline/adapters/codex_exec.py:47`). The orchestrator does not pass an
`output_schema` into `AgentInvocation` (`src/ai_pipeline/cli.py:1499`), and the
review prompts are currently one-line prompts rather than strict structured
contracts.

I reproduced the effect by configuring `design_review` to run a generic CLI that
prints `BLOCKER: design omits required workflow`. `ai-pipeline design-review`
advanced to `design-acceptance` because the parser treated the prose as a
successful result with no issues.

Fix: require structured output for review roles and fail closed when it cannot
be parsed. Pass a role-specific schema into `AgentInvocation`, include that
schema in the prompts, and reject plain prose for `design_review`, `code_review`,
`test_review`, `validation`, and `documentation_review` unless an explicit
manual override is recorded.

### Blocker: Phase review evidence is not tied to the committed diff

`code` records `code_review_event` and `test_review_event` when the review
runtimes complete (`src/ai_pipeline/cli.py:672` through
`src/ai_pipeline/cli.py:743`). Later, `phase commit` checks only that those event
ids exist, that the supplied SHA is reachable, that the message mentions the
phase/objective, and that changed paths are in scope
(`src/ai_pipeline/cli.py:1214` through `src/ai_pipeline/cli.py:1244`,
`src/ai_pipeline/cli.py:2607`).

The reviewed content is never bound to the commit SHA, tree, or diff. I
reproduced this by running `ai-pipeline code` with a manual runtime, then adding
and committing a new in-scope file after the review events were recorded.
`ai-pipeline phase commit 1 --sha <sha>` accepted the commit as reviewed even
though neither review agent saw that diff.

Fix: bind review evidence to a concrete reviewed diff. Practical options are to
review a target commit SHA, store the reviewed tree or diff checksum and compare
it at commit time, or invalidate review evidence whenever the working tree or
candidate commit changes after review.

### Major: Author confirmation is not tied to the approved artifact contents

Requirements and plan approval only require that some successful
`design_author` `agent-invoked` event exists for the stage
(`src/ai_pipeline/cli.py:2226` and `src/ai_pipeline/cli.py:2254`). The
authoring command records a later `authoring-session-recorded` event with paths,
but neither event stores an artifact checksum or snapshot that is checked at
approval time (`src/ai_pipeline/cli.py:536` through `src/ai_pipeline/cli.py:557`).

I reproduced this by running `requirements`, editing `docs/requirements.md`
after the successful authoring event, and then running `requirements-approve`.
The approval succeeded and snapshotted the edited content, even though the
Design Author Agent had not confirmed that version.

Fix: snapshot or checksum the artifact at authoring completion and require the
same checksum at approval, or invalidate the author-confirmation requirement
when the artifact changes after the successful authoring event.

### Major: Validation-fix phases cannot close validation blockers automatically

Validation failures create `validation-review.jsonl` blocker issues and reopen
implementation through a validation-fix phase (`src/ai_pipeline/cli.py:1290`
through `src/ai_pipeline/cli.py:1319`, `src/ai_pipeline/cli.py:2681`). After the
fix phase is reviewed and committed, a passing validation rerun still blocks if
the old validation issue remains open (`src/ai_pipeline/cli.py:1321`). The only
available route is manual issue resolution.

I reproduced this by failing validation, completing and committing the generated
validation-fix phase, changing the artifact validation command to pass, returning
to validation, and rerunning `validate`. The command still failed with
`blocking validation review issues remain`.

Fix: link validation issues to failing commands or requirement checks, and on a
passing rerun transition matching validation issues to `verified`. If manual
verification is intentional, the validation-fix workflow and README should state
that `issues resolve validation-review.jsonl <id>` is required after the fix
phase.

### Medium: The implementation artifact points to non-current phase commits

`docs/implementation-artifact.md` lists follow-up commits that are not ancestors
of current `HEAD`: `8d21012`, `070c8bd`, `b297058`, `14ad0a6`, and `3847e8d`
(`docs/implementation-artifact.md:9`, `docs/implementation-artifact.md:67`,
`docs/implementation-artifact.md:170`, `docs/implementation-artifact.md:232`,
`docs/implementation-artifact.md:309`, `docs/implementation-artifact.md:347`).
The current branch contains replacement commits with the same phase messages
(`b0e9fe6`, `ad7a417`, `b0075a0`, `aee0a71`, `104d57a`).

This document is the phase-by-phase review baseline, so stale non-HEAD commit
references make the implementation history hard to audit.

Fix: update the artifact to reference the commits reachable from current `HEAD`,
or explicitly mark older hashes as superseded.

### Low: Documentation still shows obsolete `debug` command paths

`docs/implementation-plan.md` documents lower-level commands as
`ai-pipeline debug gate`, `ai-pipeline debug phase start`, and related forms
(`docs/implementation-plan.md:450`). The actual parser exposes these as
top-level `gate`, `phase`, `validate`, and `docs-review` commands
(`src/ai_pipeline/cli.py:229` and `src/ai_pipeline/cli.py:232`).
`docs/api.md` has the current public shape, so the plan is the stale source.

Fix: update the implementation plan command examples to match the real CLI, or
add a `debug` namespace if that is still the intended public shape.

### Low: The generated implementation-plan template omits required metadata

`ArtifactManager` creates `docs/implementation-plan.md` with a phase heading,
`Scope`, and `Acceptance criteria`, but no `Requirements:` or `Paths:` metadata
(`src/ai_pipeline/artifacts.py:65`). Plan approval requires `Requirements:`
traceability, and phase commits require planned scope paths for commit-scope
validation (`src/ai_pipeline/planning.py:78`, `src/ai_pipeline/cli.py:2607`).

The template is not wrong as a placeholder, but it gives new projects a phase
shape that cannot pass the gates without knowing undocumented additions.

Fix: include empty `Requirements:` and `Paths:` lines in the template and point
operators at the accepted metadata format.

## Notes

The previous high-risk issues around missing full-suite validation, unreachable
phase SHAs, phase-drift review evidence, runtime environment allowlists, and
Codex `ok: false` parsing are fixed in the current code. The working tree also
contains an unrelated untracked `.README.md.swp`; I left it untouched.
