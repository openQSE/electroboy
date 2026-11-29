Fix code-review findings in place for the current HEAD commit range.
Address blocker and major findings by modifying the specific commit
identified on each issue. Use an in-place history rewrite such as
interactive rebase, fixup, or amend so the fixes land in the
offending commits.
Do not create follow-up fix commits at the end of the range.