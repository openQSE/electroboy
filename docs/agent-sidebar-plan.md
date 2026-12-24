# Agent sidebar implementation plan

The [design and acceptance matrix](agent-sidebar-design.md) define the requirements. This feature belongs to the shared agent sessions module. Core owns process lifetime and explicit terminal routing. No workflow should need its own sidebar implementation.

## 1. Session lifetime

Record immediate parent IDs, validate active ownership during creation, and route explicit stop and process exit through common descendant cleanup. Check restart and launch races. Verify root, intermediate and leaf termination on a branched tree with preserved history.

## 2. Context and launch

Resolve the recorded backend and parent conversation. Verify idle fork support and safe context delivery before offering either mode. Bound summary input, quote optional selection once, and prevent pending parent work from running. Test nesting, provider capability errors, and sibling isolation.

## 3. Interactive windows

Extend the agent sessions module and reuse the AI-Agent pane, session routes, terminal selection and popup conventions. Keep each window pinned to its child ID. Test menu choices, popup blocking, normal input, resizing, and recursive creation without changing the main selection.

## 4. Validation and documentation

Review each change and its tests. Run focused session tests, static frontend checks in tests/test_service.py, browser interaction tests, and the aggregate suite. Document supported providers, limits and verification results. Retain decisions, review findings and command results here.

## Initial inspection

- The existing workspace run was created August 16 and is waiting for requirements approval. Leave it untouched.
- Session status callbacks and explicit termination exist in service/app.py. Validate both PTY and tmux behavior.
- The agent_sessions module already registers session routes and assets. The shell popup supplies a window-opening pattern. The child must render the ordinary AI-Agent pane.
- The installed Codex CLI exposes fork. Its help alone does not establish safe idle inheritance or first-turn context delivery.

### Modular boundaries and baseline

Keep the pane, action and routes in the shared agent sessions capability. Reuse the agent pane URL with an explicit session ID. Avoid the existing pop-out action's parent layout mutation. Isolate provider behavior in backend adapters. Keep process cleanup workflow-neutral and verify package boundaries.

Before implementation, the following baseline passed 278 tests and 2 subtests.

```bash
source .electroboy/bin/activate
PYTHONPATH=src venv/bin/python3 -m pytest -q tests/test_service.py tests/test_ad_hoc_sessions.py tests/test_codex_session_discovery.py
```

## Implementation and review record

The operator approved the revised requirements, design and four phases. The existing requirements run was left intact. No live service restart was performed.

- **Lifetime.** PTY tests cover explicit stop, a clean exit and a killed process at all three levels with an additional sibling. Session records preserve history. Review identified the need to reconcile missing owners after restart and persist pending tmux stops. Those checks now live in the session service and session tree helper.
- **Context.** Codex CLI 0.179.0 supports idle thread creation, fork checkpoints and reference injection through app-server. The local extract uses the initial goal and recent messages and can miss intermediate decisions. The two modes were exercised against a local mock model endpoint with synthetic history. No model requests arrived before input. The first submitted request in each mode contained the expected source text, focus quote and operator message. No live model billing or response quality was measured.
- **Presentation.** Chromium exercised a parent, full-context child and summary grandchild on a temporary service using real Codex context preparation and an echo terminal for interactive I/O. A child message appeared only in that window. Stopping the child disabled its grandchild and left the parent usable. Review retained the existing shared agent event stream with per-window filtering. The sidebar avoids the parent layout mutation and shared draft channel.
- **Recovery.** A separate tmux trial started three nested processes. Stopping the middle session left only the root running. A launch race test ended the parent during context preparation and verified that no interactive child started.
- **Packaging.** The existing core package includes adapters and service helpers. The agent sessions contribution registers its own assets and endpoint. The modules distribution includes the JS and CSS via its existing package data patterns. No workflow imports were added.

### Verification commands

Run from the repository root. The focused Python suite passed 320 tests and two subtests. The sidebar browser test passed, as did the 20 IDE tests. The new Python modules and focused tests passed Ruff.

```bash
source .electroboy/bin/activate
export PYTHONPATH=src
venv/bin/python3 -m pytest -q tests/test_service.py tests/test_agent_sidebars.py tests/test_packaging.py tests/test_codex_session_discovery.py tests/test_live_transport.py tests/test_workspace_isolation.py
venv/bin/python3 -m pytest -q tests/test_browser_smoke.py -k sidebar
venv/bin/python3 -m pytest -q tests/test_ide_lifecycle.py tests/test_ide_network_sandbox.py
venv/bin/ruff check src/electroboy/modules/agent_sidebars.py src/electroboy/adapters/codex_sidebar.py src/electroboy/service/session_tree.py tests/test_agent_sidebars.py
git diff --check
```

The aggregate run used a home-directory temporary folder because Snap Chromium could not read test pages in the host /tmp. It reported 884 passed, 9 skipped, 10 failed and 18 passing subtests. Five IDE failures reported long Unix socket paths and passed with the normal temporary directory. The other five failures also occurred on a clean export of efec962. They covered LaTeX folder expansion, the corkboard default grid, two editable mind map interactions and nested Git worktree reuse. One artifact stream timing assertion failed during a separate focused run and passed on a complete focused rerun.

```bash
TMPDIR="$(mktemp -d "$HOME/electroboy-sidebar-test.XXXXXXXX")" PYTHONPATH=src venv/bin/python3 -m pytest -q tests
```
