# Repository Guidelines

## Project Structure & Module Organization

ElectroBoy is a Python 3.10+ package using a `src/` layout. Core CLI, state, and
runtime code lives in `src/electroboy/`. Browser-service code is under
`src/electroboy/service/`; reusable capabilities belong in
`src/electroboy/modules/`; workflow-specific controllers, routes, and assets
belong in `src/electroboy/workflows/`. Shared HTML, CSS, JavaScript, and images
are in `src/electroboy/assets/`. Tests live in `tests/test_*.py`. The
`packages/` manifests build the core, modules, and workflow distributions from
the shared source tree, while `packaging/systemd/` contains service templates.

Preserve the plugin boundaries: add reusable UI or service capabilities as
modules and register workflows through the entry points in `pyproject.toml`.

## Build, Test, and Development Commands

- `python -m pip install -e .` installs an editable development checkout.
- `./electroboy --help` performs the CLI smoke check.
- `electroboy serve --port 9001` starts the browser UI for local development.
- `python -m unittest discover -s tests` runs the documented baseline suite.
- `python -m pytest` also runs pytest-style parametrized and browser tests.
- `ruff check .`, `black --check .`, and `isort --check-only .` verify style.
- `python -m pip wheel --no-deps --wheel-dir dist packages/electroboy-core`
  builds a production distribution; repeat for the other `packages/*` paths.

## Coding Style & Naming Conventions

Use four-space Python indentation, type annotations, and focused modules.
Black, isort, and Ruff are configured for Python 3.10 with an 88-character
line limit; Ruff enables `E`, `F`, `I`, and `UP` rules. Name functions and
files with `snake_case`, classes with `PascalCase`, and constants with
`UPPER_SNAKE_CASE`. Keep public plugin contracts in `service/plugin_api.py`
and avoid importing optional workflows from the core directly.

## Testing Guidelines

Add regression tests beside related coverage, using `test_<behavior>` methods
or functions in `test_<area>.py`. Use temporary directories and mocks for
filesystem, process, and service boundaries. Browser tests may skip when Node
or Chrome is unavailable. No numeric coverage threshold is configured, but
changed behavior should exercise success and failure paths.

## Commit & Pull Request Guidelines

Recent commits use short, imperative subjects, often scoped with a subsystem,
for example `documents: render Markdown images`. Keep each commit cohesive.
Pull requests should explain the user-visible effect, identify affected
plugins or workflows, link relevant issues, and list verification commands.
Include screenshots for browser UI changes and note any configuration or
packaging impact.
