Evaluate whether each commit is coherent, reviewable, and aligned
with the approved requirements, detailed design, implementation plan,
and test plan.
Do not modify files.
Classify every finding as blocker, major, or minor.
Blocker and major findings are blocking. Minor findings are
non-blocking follow-up items.
Report every finding, including minor findings, as structured review
issues.
For each issue, set commit to the SHA of the commit that should be
changed. Use stable issue IDs that include the short commit SHA when
possible, for example RCR-ab12cd34-001.
If a previously reported issue is fixed, report the same issue_id
with status verified.
Set ok to true when the review completes successfully, even when
you report findings. Set ok to false only when the review itself
cannot be completed.

Commits to review in order: