# Managed LaTeX packages

## Requirements

- Fresh GUI-managed LaTeX installations include `ieeetran`; existing managed runtimes can add it through the package manager without replacing their runtime or losing installed packages.
- The LaTeX editor tools offer an Install packages action. A user can enter a TeX Live package name and install it on demand, rather than installing all packages by default.
- Report whether a package is installed, unavailable, or could not be checked or installed. Distinguish an unknown name from a network or repository failure.
- Package operations use the service's managed runtime, work independently of the currently open LaTeX project, and cannot alter a system TeX installation.

## Design

Add a Packages section to the editor tools with a package-name field, an Install button, and an inline status message. `ieeetran` is the example package name. The user enters one TeX Live package name at a time; clarify that a `.sty` or `.cls` filename may differ from the TeX Live package name. Disable the button while an operation is in progress and report success, already installed, unknown package, or an actionable failure. Do not suggest that the package is missing merely because the repository cannot be reached.

The service validates the package name as a single safe TeX Live identifier and invokes the managed runtime's `tlmgr` without a shell. Look up the exact package using `tlmgr` and its local installation state, install it only on explicit user action, and report the result. Bound command execution and output, reuse the existing installation lock to prevent concurrent mutations, and surface lock, network, repository, and other failures. If the managed runtime is absent, explain that the user must install the managed LaTeX tools first. Package installation affects the shared service runtime across projects; say so in the UI. Avoid claiming live download progress if only completion status is available.

Add `ieeetran` to the package list for fresh managed installations. Existing managed installations do not need a forced migration: the user can enter `ieeetran` in the new control. Keep the system TeX installation and separate CLI installer unchanged.

## Implementation and validation

1. Add `ieeetran` to fresh installs and implement managed package lookup and installation, including safe names, locking, idempotence, unknown packages, and errors.
2. Add the editor tools control and service action, with user-visible pending and result states.
3. Cover fresh and existing runtimes, input validation, subprocess arguments, missing packages, repository failures, concurrent operations, and frontend behavior. Run the relevant runtime and service tests in the project environment and update documentation.

Requirements, design, and implementation plan approved by the user.
