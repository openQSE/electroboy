
This fix pass is resuming while an in-place rewrite/rebase
is already in progress. Do not start a new rebase from
scratch. Inspect the current repository state, resolve the
current conflicts, stage resolved paths, and continue the
existing rebase until it completes. If later rebase conflicts
occur, resolve them and continue again.

Current rebase state: