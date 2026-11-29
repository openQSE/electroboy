Review the current codebase.
This is full codebase review attempt {attempt_1}.
Fix mode: {range_fix_mode_label_fix_mode_2}.

Use {requirements_path_3}, {design_path_4}, {plan_path_5}, and
{test_plan_path_6} when present as the approved context.
Current HEAD commit: {head_sha_7}.
Inspect the full current tree, including tracked working tree edits
if any are present.
Evaluate whether the implementation is coherent and aligned with the
approved requirements, detailed design, implementation plan, and test
plan.
Do not modify files.
Classify every finding as blocker, major, or minor.
Blocker and major findings are blocking. Minor findings are
non-blocking follow-up items.
Report every finding, including minor findings, as structured review
issues.
If a finding is tied to a specific commit, set commit to that SHA.
If it is not tied to a specific commit, omit commit or set it to HEAD.
Use stable issue IDs prefixed with CODEBASE-, for example
CODEBASE-001.
If a previously reported issue is fixed, report the same issue_id
with status verified.
Set ok to true when the review completes successfully, even when
you report findings. Set ok to false only when the review itself
cannot be completed.