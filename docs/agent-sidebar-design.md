# Opening a forked AI-Agent pane

**Approved design** · Applies to interactive agent terminals across ElectroBoy workflows.

**Open Sidebar** launches another instance of the existing AI-Agent pane in its own browser window. Each fork has its own conversation history and depends on its parent for its lifetime. The new terminal opens idle with an empty prompt. The operator types a request and presses Enter to start the first turn. From that point the agent operates exactly like any other interactive AI-Agent session.

The term *parent* always means the terminal where the operator opened the menu. The existing Agent navigation menu remains in place. No terminal is split or replaced.

## Operator experience

1. Optionally select text in xterm.js. Right-clicking inside the terminal preserves the selection and opens the context menu. Keep existing copy and paste actions available.
2. **Open Sidebar** offers exactly two choices.

   | Choice | What the new agent receives |
   | --- | --- |
   | **Inherit entire context** | A provider fork of the parent's available conversation context at creation. |
   | **Summary** | A fresh conversation seeded with a short local extract of the initial goal and recent messages. |

3. Render the same AI-Agent pane with its usual appearance, controls, terminal, keyboard behavior and prompt. Do not add a sidebar header, quotation panel, separate composer or special chat view.
4. Load the chosen context and optional highlighted passage as background. Leave the input buffer empty. Opening the window, focusing it, typing and pasting text must never submit an initial request. The operator decides what to ask or have the agent do by typing in the terminal and pressing Enter.
5. The parent keeps its terminal size, scroll position, input buffer, selected session and running task. The operator can move between windows and ask questions in either one without waiting for the other to finish.

For example, during a review the operator highlights “The last consumer releases the session” and chooses **Summary**. They type “What if that consumer crashes?” The agent receives the short summary and the exact quotation, even if the summary omitted that sentence. Later the operator highlights part of the answer and opens a full-context sidebar to explore recovery options.

## What a child inherits

```text
Main A     ── decision ──●── further implementation ── validation
                         │ Summary
Sidebar B                └── question ── answer ──●── follow-up
                                                  │ Inherit entire context
Sidebar C                                         └── recovery discussion
```

C inherits B's initial summary, question and answer. It cannot recover details omitted when B was created, and it does not see A's later implementation or B's later follow-up. A full-context child of A would inherit A's available context instead. A summary child of B summarizes B, including B's starting context. The same rules apply at every depth and to multiple children of one parent.

Each child has a distinct ElectroBoy session ID, provider conversation ID, transcript and input stream. Store only the immediate parent link. Creating a child never sends a command or message to the parent's terminal. No automatic synchronization, merge, or write-back occurs. Explicit re-sync is deferred.

### Snapshot and focus

Capture the source session ID and selection when the context menu opens, before focus changes or terminal output moves. Bind the choice to that session. If the terminal switches sessions before the choice, dismiss the menu. At creation, resolve the latest consistent provider checkpoint for that parent, including any pending background context from an idle fork. The checkpoint can lag a streaming response. Record the launch time as an approximate snapshot timestamp. Always carry the selected text separately so a highlighted passage still reaches the child during streaming.

### First turn and normal operation

Prepare the fork without submitting a prompt, resuming an active goal, executing a tool or continuing unfinished parent work. Inherited instructions, outstanding approvals and highlighted text are historical context. The child has no pending assignment. It can remain idle indefinitely.

Use provider-supported context initialization. If the provider requires the summary or quotation to accompany the first request, keep it pending and attach it exactly once to the first operator-submitted model turn. Preserve ordinary terminal editing, multiline input, cancellation and local slash commands. Do not intercept raw Enter keystrokes as a substitute for a provider submission boundary. If the provider cannot support idle initialization or safe first-turn delivery, leave that mode unavailable.

The highlighted passage tells the agent which text the operator is referring to. Preserve it verbatim as quoted data, separate from the operator’s instructions. Keep it out of shell commands, URLs and simulated keystrokes. If it exceeds the input limit, ask the operator to shorten it before launching.

After submission the operator can ask questions, request edits, run tests or assign any other task supported by the ordinary agent. Use its standard tools, permissions and approval flow. There is no persistent sidebar role or restriction to answering questions.

## Context preparation and cost

### Inherit entire context

Use the provider's native fork from the recorded parent conversation ID. Preserve the parent's provider, executable, project and working directory. A change to the workspace default must not redirect a fork. A fork inherits what the provider can still supply after any compaction. It cannot promise verbatim recovery of discarded turns.

ElectroBoy should pass a conversation reference to the provider and avoid reconstructing history from terminal output. This avoids replaying a transcript through ElectroBoy. The provider may still process inherited tokens. Cache reuse and cost must be measured separately.

Codex CLI 0.179.0 implements its [side thread as a fork](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/app_server_session.rs#L1754-L1780) with [special instructions](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/context-fragments/src/side_conversation.rs). The [built-in side chat](https://developers.openai.com/codex/cli/slash-commands/) runs within its terminal and restricts nesting. ElectroBoy needs independently addressable children. The [Codex adapter](../src/electroboy/adapters/codex_sidebar.py) calls `thread/fork` with goal continuation deferred, checks for an inherited goal and clears it on the child. It prepares context via `thread/inject_items` and opens the normal CLI with `resume` on the child ID. No `turn/start` is issued. This uses experimental Codex app-server methods verified on 0.179.0.

### Summary

The adapter captures the local rollout size and follows any inherited fork checkpoints. It extracts up to 480 characters from the initial goal or starting background and 260 characters each from up to four recent conversational fragments. Tool logs are excluded. Long conversations may lose intermediate decisions. This mode favors predictable size and idle startup. It does not run a summarization model.

The extract seeds a fresh Codex thread. In either mode the exact selection is carried separately as quoted background up to 32 KiB. If a provider cannot supply history, opening fails visibly. OpenCode is disabled until an equivalent adapter is available.

## Integration with ElectroBoy

| Existing area | Proposed responsibility |
| --- | --- |
| [Terminal behavior](../src/electroboy/assets/service/js/core/terminal-behavior.js) | Share the xterm.js selection and context menu behavior across main and sidebar terminals. |
| [Project shell windows](../src/electroboy/modules/assets/project-shell.js) | Reuse the popup and focus pattern only. Mount the actual AI-Agent pane inside the window. Give every child a unique window and bind it to one session. |
| [Agent session routes](../src/electroboy/modules/agent_sessions.py) | Add one creation operation and reuse explicit session IDs for terminal streams, input, resize, interrupt and stop. |
| [Session services](../src/electroboy/service/services.py) | Validate ownership, record lineage, start an independent interactive session and preserve the current workflow selection. |
| [Backend selection](../src/electroboy/service/agent_backend.py) | Resolve the parent's recorded executable. Keep provider-specific context preparation and launch details behind the existing runtime boundary. |

### Creation sequence

1. Open a blank popup synchronously on the mode click so the browser associates it with a user gesture. If blocked, explain how to retry and create no agent. Request a separate window. Browser settings can force a tab.
2. Send a `POST /api/agent/sidebars` using the existing workspace connection and lease. The body contains `parent_session_id`, `mode` (`inherit` or `summary`), optional `focus`, and a per-click `request_id` for retry deduplication. Keep focus out of persisted session metadata.
3. Under the context lock, validate the workspace, parent, requested capability and launch settings. Reserve one child ID per request and link it to the live parent under the same lock. Release the lock before provider I/O or summarization so the main terminal remains responsive.
4. Prepare the context and launch through the session service. Recheck ownership and parent liveness under the lock before publishing the child. If the branch is stopping or the parent has exited, cancel the launch and stop any process already started. Return the child session ID and snapshot details. Store `parent_session_id`, `context_mode` and the snapshot time in existing session metadata. Record the child's own provider ID as soon as resolved. Never resume the parent's ID in a second process.
5. Attach the standard AI-Agent pane to the child with explicit session routing and existing workspace authorization. Never fall back to the selected agent if the ID is invalid. Reuse the same pane and Open Sidebar action at every depth.

Creating a fork leaves the parent’s workflow ownership, approvals and selection unchanged. Route the child’s own tool requests and approvals through the usual interactive session paths. A slow launch or a pending question in one window must not block another window.

### Recursive termination

**Ending any agent session ends that session and every descendant at every depth.** This applies to explicit Stop, normal process exit and unexpected termination, in both context modes. Ancestors and sibling branches keep running. Completing a turn or interrupting a request while the interactive agent stays alive leaves the tree intact. Termination preserves each conversation’s history.

For a chain `Parent → Sidebar 1 → Sidebar 2`, each row starts with all three sessions running.

| Session that ends | Sessions terminated | Sessions still running |
| --- | --- | --- |
| Parent | Parent, Sidebar 1, Sidebar 2 | None |
| Sidebar 1 | Sidebar 1, Sidebar 2 | Parent |
| Sidebar 2 | Sidebar 2 | Parent, Sidebar 1 |

If Parent also has a second direct child, that child and its descendants survive either sidebar’s termination. Ending Parent terminates both branches.

The session service owns termination even when no browser window is attached.

1. Route Stop and process exit notifications through the same cleanup path. Under the context lock, follow `parent_session_id` links downward from the affected session. Mark the entire branch as stopping, cancel pending forks and reject new forks within it.
2. Release the lock before stopping processes. Stop live descendants deepest first, then stop the selected session if still running. Repeated Stop requests and exit notifications must be safe during cleanup.
3. Confirm each exit and update its session record and attached terminal. Report failures and retry cleanup for any surviving processes. Preserve transcripts and provider conversations.
4. On service restart, verify backend liveness and reconcile parent links before allowing reattachment. Finish interrupted cleanup and terminate surviving descendants of ended sessions.

### Session defaults

- **Permissions.** Use the same permission rules as a normal interactive agent in the workspace. Independent conversation histories can share a working directory. Operator-requested edits in either session may therefore be visible in both.
- **Closing and reopening.** Closing a browser window detaches its terminal while the agent keeps running. List running sidebars under the existing Agent menu so the operator can reopen or stop them. If the agent itself exits, apply recursive termination.
- **Launch failure.** Release the reservation and clean up any partially started process. Repeated requests with the same ID resolve to the same launch.
- **Capability gaps.** Show both choices and disable an unavailable mode with a reason. A missing provider ID, an unsupported live fork or an inaccessible summary source must never cause a different mode to run without the operator's choice.

## Validation before acceptance

| Scenario | Expected result |
| --- | --- |
| Both modes, with and without a selection | Compare all four windows to the normal AI-Agent pane. Same controls and layout, empty prompt, no extra panels. |
| Idle launch with unfinished parent work | Before operator submission, observe zero new model turns, tool calls or automatic submissions. Typing and clearing a draft leaves the agent idle. |
| First Enter and later turns | The first submitted request receives the requested context and exact optional quote once. Follow-ups, edits, tests and approvals behave as in the ordinary pane. |
| Parent streams while the operator selects text | The original quote survives scrolling. Parent input and output continue during child startup. |
| Two siblings and a grandchild | Each receives the correct immediate parent's snapshot. Later messages stay local. Interrupting one terminal affects only that terminal. |
| Summary followed by full inheritance | The grandchild knows the summary and sidebar discussion. Omitted root details remain unavailable. |
| Long parent history | Summary preparation respects its budget. Full mode uses a native fork. Record measured costs and any unavailable metrics. |
| Popup blocked, duplicate click, failed fork, stale lease or changed project | No duplicate, orphaned or cross-workspace agent. No input reaches the main terminal. |
| Stop, normal exit and crash at each level | For each trigger, verify all three rows of the termination table with an additional sibling branch. Preserve every history. |
| Stop during a fork or repeated exit notifications | No pending child survives the branch. Unrelated agents remain responsive. |
| Window detach, reopen and service restart | Detaching alone leaves sessions alive. Restart completes interrupted termination before reattachment. |
| Quoted commands and control sequences | The quote remains data. Opening the window never executes the selection. |

Include static frontend assertions in `tests/test_service.py`, service tests for ownership and routing, and browser tests for real selection, separate windows, focus and recursive creation. Provider trials must verify context fidelity and usage before advertising support.

## Scope

The two context choices, optional focus, identical AI-Agent pane in a separate window, idle startup, normal interactive behavior, independent history, recursive creation and recursive termination define the requested behavior. Parent re-sync is outside this design.
