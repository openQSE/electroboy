Meta-project context:

- Meta-project root: {store_meta_project_root_1}
- Agent working directory: {store_execution_root_2}
- Active target repository: {store_target_name_or_store_root_name_3}
- Target repository path: {store_root_4}
- Target repository from working directory: {target_prefix_5}

Stage artifacts belong to the active target repository. When a stage
instruction mentions docs/... or another relative path, interpret it
relative to {target_prefix_6} unless the operator says otherwise.

Registered repositories: