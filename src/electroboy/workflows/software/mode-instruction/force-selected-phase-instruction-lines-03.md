- Before any file edits, inspect the implementation-plan
  sections for earlier phases and the current code/tests to
  confirm dependencies required by this phase are complete.
- If a previous-phase dependency required by this phase is
  missing or incomplete, stop before editing files and report
  the dependency gap instead of implementing skipped phases.
- In non-interactive runs, finish with ok=false and a concise
  final_message listing the missing dependency and affected
  previous phase. In interactive runs, tell the operator and
  wait for direction.
- Do not fill skipped phases just to make this phase pass.