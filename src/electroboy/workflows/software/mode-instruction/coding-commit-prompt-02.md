Operator requested this commit before the code-review gate passed.
Do not claim code review passed. Commit the current phase changes
as-is unless committing is impossible without a small metadata-only
update such as a submodule pointer after committing a nested
repository.
