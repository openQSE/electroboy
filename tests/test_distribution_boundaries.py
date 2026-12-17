from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIRS = (
    "electroboy-core",
    "electroboy-modules",
    "electroboy-workflow-software",
    "electroboy-workflow-creative-writing",
    "electroboy-workflow-code-learner",
)
CHROME = shutil.which("google-chrome") or shutil.which("chromium")


def install_packages(
    destination: Path,
    wheels: dict[str, Path],
    packages: tuple[str, ...],
) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--target",
            str(destination),
            *(str(wheels[package]) for package in packages),
        ],
        cwd=destination.parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=90,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout


@pytest.fixture(scope="module")
def production_wheels(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    wheel_dir = tmp_path_factory.mktemp("production-wheels")
    command = [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        "--no-deps",
        "--wheel-dir",
        str(wheel_dir),
        *(str(ROOT / "packages" / package) for package in PACKAGE_DIRS),
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    wheels: dict[str, Path] = {}
    for package in PACKAGE_DIRS:
        normalized = package.replace("-", "_")
        matches = tuple(wheel_dir.glob(f"{normalized}-*.whl"))
        assert len(matches) == 1, (package, matches)
        wheels[package] = matches[0]
    return wheels


def test_latex_command_in_core_and_modules_installation(production_wheels, tmp_path):
    site = tmp_path / "site"
    install_packages(site, production_wheels, ("electroboy-core", "electroboy-modules"))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(site)
    env["PYTHONNOUSERSITE"] = "1"
    result = subprocess.run([sys.executable, "-S", "-m", "electroboy", "latex", "--help"],
                            cwd=tmp_path, env=env, capture_output=True, text=True,
                            timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    assert "inverse-search" in result.stdout


@pytest.mark.parametrize(
    ("packages", "expected_workflows"),
    [
        (("electroboy-core",), []),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-software",
            ),
            ["software"],
        ),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-creative-writing",
            ),
            ["creative-writing"],
        ),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-code-learner",
            ),
            ["code-learner"],
        ),
    ],
)
def test_selected_wheel_combinations_start_service(
    production_wheels: dict[str, Path],
    tmp_path: Path,
    packages: tuple[str, ...],
    expected_workflows: list[str],
) -> None:
    site_dir = tmp_path / "site"
    install_packages(site_dir, production_wheels, packages)

    service_root = tmp_path / "service-root"
    script = """
import json
import sys
from pathlib import Path
from electroboy.service.app import create_server, health_payload

root = Path(sys.argv[1])
server = create_server(root, port=0)
try:
    registry = server.service_state.workflow_registry
    print(json.dumps(health_payload(root, registry.modules, registry)))
finally:
    server.server_close()
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-S", "-c", script, str(service_root)],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["workflows"] == expected_workflows
    expected_modules = (
        {"core"}
        if len(packages) == 1
                else {
                    "agenda",
                    "agent_sessions",
                    "assignments",
                    "binder",
                    "calendar",
                    "corkboard",
                    "core",
                    "file_browser",
                    "ide",
                    "latex",
                    "markdown_documents",
                    "mind_map",
                    "progress",
                    "project_shell",
                    "recent_projects",
                    "review_reports",
                    "structured_documents",
                }
        )
    assert set(payload["modules"]) == expected_modules
    assert all(entry["provider"] for entry in payload["plugins"]["modules"])
    assert all(
        entry["entry_point"] for entry in payload["plugins"]["modules"]
    )


@pytest.mark.parametrize(
    ("packages", "expected_commands", "software_cli_installed"),
    [
        (("electroboy-core",), ["serve", "service"], False),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-software",
            ),
            None,
            True,
        ),
    ],
)
def test_selected_wheels_expose_only_installed_cli_commands(
    production_wheels: dict[str, Path],
    tmp_path: Path,
    packages: tuple[str, ...],
    expected_commands: list[str] | None,
    software_cli_installed: bool,
) -> None:
    site_dir = tmp_path / "cli-site"
    install_packages(site_dir, production_wheels, packages)
    script = r"""
import importlib.util
import json
from electroboy.cli import build_parser

parser = build_parser()
commands = sorted(parser._subparsers._group_actions[0].choices)
print(json.dumps({
    "commands": commands,
    "software_cli": (
        importlib.util.find_spec("electroboy.workflows.software") is not None
    ),
}))
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["software_cli"] is software_cli_installed
    if expected_commands is None:
        assert "code" in payload["commands"]
        assert "requirements" in payload["commands"]
        assert "serve" in payload["commands"]
    else:
        assert payload["commands"] == expected_commands


def test_creative_only_wheels_create_a_creative_project(
    production_wheels: dict[str, Path],
    tmp_path: Path,
) -> None:
    site_dir = tmp_path / "creative-site"
    install_packages(
        site_dir,
        production_wheels,
        (
            "electroboy-core",
            "electroboy-modules",
            "electroboy-workflow-creative-writing",
        ),
    )
    script = r"""
import json
import sys
import threading
import urllib.request
from pathlib import Path
from electroboy.service.app import create_server

root = Path(sys.argv[1])
project = Path(sys.argv[2])
server = create_server(root, port=0)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
base = f"http://127.0.0.1:{server.server_address[1]}"

def post(path, payload=None):
    request = urllib.request.Request(
        base + path,
        data=json.dumps(payload or {}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())

try:
    context = post("/api/contexts")
    created = post(
        f"/api/creative/project/new?context_id={context['context_id']}",
        {"path": str(project)},
    )
    print(json.dumps({"context": context, "created": created}))
finally:
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            script,
            str(tmp_path / "creative-service-root"),
            str(tmp_path / "creative-project"),
        ],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["context"]["workflow_id"] == "creative-writing"
    assert payload["created"]["status"] == "created"
    assert payload["created"]["project_mode"] == "creative"


def test_code_learner_only_wheels_open_a_source_repository(
    production_wheels: dict[str, Path],
    tmp_path: Path,
) -> None:
    site_dir = tmp_path / "code-learner-site"
    install_packages(
        site_dir,
        production_wheels,
        (
            "electroboy-core",
            "electroboy-modules",
            "electroboy-workflow-code-learner",
        ),
    )
    script = r"""
import json
import sys
import threading
import urllib.request
from pathlib import Path
from electroboy.service.app import create_server

root = Path(sys.argv[1])
project = Path(sys.argv[2])
package = project / "src" / "sample"
package.mkdir(parents=True)
(project / "README.md").write_text("# Sample\n", encoding="utf-8")
(package / "main.py").write_text(
    "def helper(value):\n    return str(value)\n\n"
    "def orchestrate(value):\n    return helper(value).upper()\n",
    encoding="utf-8",
)
course_root = (
    project / ".electroboy" / "code-learner" / "courses" / project.name
)
architecture = course_root / "architecture"
lesson_dir = architecture / "01.System-Context"
lesson_dir.mkdir(parents=True)
(course_root / "raw-ai-knowledge").mkdir()
(course_root / "components.json").write_text(
    json.dumps([
        {
            "eb_comp_id": "comp-001",
            "ai_component_name": "Sample flow",
            "ai_file_list": ["src/sample/main.py"],
        }
    ]),
    encoding="utf-8",
)
(course_root / "modules.json").write_text("[]", encoding="utf-8")
(architecture / "course.json").write_text(
    json.dumps({
        "course_type": "architecture",
        "course_title": "Sample Architecture",
        "concepts": [
            {
                "directory_name": "01.System-Context",
                "concept_title": "System Context",
                "lessons": [
                    {
                        "file_name": "01.Overview.jsonl",
                        "lesson_title": "Overview",
                    }
                ],
            }
        ],
    }),
    encoding="utf-8",
)
(lesson_dir / "01.Overview.jsonl").write_text(
    "\n".join(
        json.dumps(record)
        for record in [
            {
                "record_type": "document",
                "id": "architecture-overview",
                "title": "Overview",
            },
            {
                "record_type": "section",
                "id": "architecture-purpose",
                "parent_id": "architecture-overview",
                "order": 10,
                "title": "Project Purpose",
                "body": "The repository exposes helper-backed orchestration.",
                "source_refs": [
                    {"path": "README.md", "start_line": 1, "end_line": 1}
                ],
            },
        ]
    ) + "\n",
    encoding="utf-8",
)
server = create_server(root, port=0)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
base = f"http://127.0.0.1:{server.server_address[1]}"

def post(path, payload=None):
    request = urllib.request.Request(
        base + path,
        data=json.dumps(payload or {}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())

try:
    context = post("/api/contexts")
    opened = post(
        f"/api/code-learner/project/open?context_id={context['context_id']}",
        {"path": str(project)},
    )
    course = post(
        f"/api/code-learner/walkthrough?context_id={opened['context_id']}",
        {"learning_mode": "Architecture"},
    )
    print(json.dumps({"context": context, "opened": opened, "course": course}))
finally:
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            script,
            str(tmp_path / "code-learner-service-root"),
            str(tmp_path / "source-repo"),
        ],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["context"]["workflow_id"] == "code-learner"
    assert payload["opened"]["status"] == "opened"
    assert payload["opened"]["project_mode"] == "code-learner"
    assert payload["course"]["walkthrough"]["learning_mode"] == "architecture"


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize(
    ("packages", "present", "absent", "workflow_asset"),
    [
        (
            ("electroboy-core",),
            "No workflows are installed or enabled.",
            'data-stage="requirements"',
            "",
        ),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-software",
            ),
            'data-stage="requirements"',
            'class="creative-binder"',
            "js/workflows/software.js",
        ),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-creative-writing",
            ),
            'class="creative-binder"',
            'data-stage="requirements"',
            "js/workflows/creative-writing.js",
        ),
        (
            (
                "electroboy-core",
                "electroboy-modules",
                "electroboy-workflow-code-learner",
            ),
            'class="code-learner-nav"',
            'data-stage="requirements"',
            "js/workflows/code-learner.js",
        ),
    ],
)
def test_selected_wheels_compose_browser_frontend(
    production_wheels: dict[str, Path],
    tmp_path: Path,
    packages: tuple[str, ...],
    present: str,
    absent: str,
    workflow_asset: str,
) -> None:
    site_dir = tmp_path / "browser-site"
    install_packages(site_dir, production_wheels, packages)
    script = r"""
import json
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path
from electroboy.service.app import create_server

root = Path(sys.argv[1])
chrome = sys.argv[2]
profile = Path(sys.argv[3])
server = create_server(root, port=0)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    with urllib.request.urlopen(url, timeout=10) as response:
        index = response.read().decode("utf-8")
    browser = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--user-data-dir={profile}",
            "--virtual-time-budget=4000",
            "--dump-dom",
            url,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    print(json.dumps({
        "returncode": browser.returncode,
        "dom": browser.stdout,
        "index": index,
    }))
finally:
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    completed = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            script,
            str(tmp_path / "browser-service-root"),
            str(CHROME),
            str(tmp_path / "chrome-profile"),
        ],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=45,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["returncode"] == 0, payload["dom"]
    assert present in payload["dom"]
    assert absent not in payload["dom"]
    if workflow_asset:
        assert workflow_asset in payload["index"]
    else:
        assert "js/workflows/" not in payload["index"]


@pytest.mark.parametrize(
    ("package", "resource_dirs"),
    [
        (
            "electroboy-core",
            (
                "electroboy/service/mode-instruction",
                "electroboy/adapters/mode-instruction",
            ),
        ),
        ("electroboy-modules", ("electroboy/modules/mode-instruction",)),
        (
            "electroboy-workflow-software",
            ("electroboy/workflows/software/mode-instruction",),
        ),
        (
            "electroboy-workflow-code-learner",
            ("electroboy/workflows/code_learner/mode-instruction",),
        ),
    ],
)
def test_instruction_resources_are_in_owning_wheel(
    production_wheels, package, resource_dirs
):
    from zipfile import ZipFile

    with ZipFile(production_wheels[package]) as wheel:
        for directory in resource_dirs:
            sources = sorted((ROOT / "src" / directory).glob("*.md"))
            assert sources, directory
            for source in sources:
                resource = f"{directory}/{source.name}"
                assert wheel.read(resource) == source.read_bytes()


def test_instruction_loader_works_in_split_installation(production_wheels, tmp_path):
    site_dir = tmp_path / "site"
    install_packages(
        site_dir,
        production_wheels,
        (
            "electroboy-core",
            "electroboy-modules",
            "electroboy-workflow-software",
            "electroboy-workflow-code-learner",
        ),
    )
    script = """
from electroboy.instructions import load_instruction
assert 'Return only' in load_instruction('electroboy.adapters', 'json-schema.md')
assert 'creative writing collaborator' in load_instruction('electroboy.modules', 'creative-writing.md')
assert 'ElectroBoy document rules' in load_instruction('electroboy.workflows.software', 'document-rule-reminder.md')
assert 'Code Learner' in load_instruction('electroboy.workflows.code_learner', 'shared-instructions.md')
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(site_dir)
    environment["PYTHONNOUSERSITE"] = "1"
    result = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=tmp_path,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout
