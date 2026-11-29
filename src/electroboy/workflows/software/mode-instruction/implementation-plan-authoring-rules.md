Read only these six files plus the effective agent rules unless
the operator explicitly asks otherwise.
Do not explore the working directory or inspect source code unless
the operator explicitly asks you to.
Use JSONL body fields for narrative details and keep each
implementation unit aligned with one commit pass.
Edit only {plan_jsonl_1} directly unless the operator
explicitly asks for another change.
Refresh {plan_path_2} only with `electroboy render-artifact
implementation-plan`.
If the operator asks you to update another artifact, do it and
report which files changed and why.