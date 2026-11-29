{title_1}:

- Active {workflow_2} branch: {branch_3}
- Before modifying files in any git repository, verify that
  repository's current branch.
- This applies to the active target repository and to nested
  repositories you edit, such as subdirectories with their own .git
  directory.
- If the repository is already in an in-progress rebase, detached
  HEAD is expected. Do not switch branches; resolve and continue the
  current rebase.
- If the branch exists, switch with: git switch {branch_4}
- If the branch does not exist, create it with: git switch -c {branch_5}
- Do not use force checkout or discard tracked changes. If switching
  would overwrite tracked work, stop and report the repository path and
  branch mismatch.
- Untracked files alone do not block switching.
