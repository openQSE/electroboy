"""Command-line interface for the LaTeX capability."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from typing import Sequence

from .latex_build import check_tools, compile_project, inverse_search
from .latex_runtime import managed_bin


class LatexCommands:
    id = "latex"
    commands = frozenset({"latex"})

    def build_parser(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(prog="electroboy")
        parser.add_argument("--root", help=argparse.SUPPRESS)
        latex = parser.add_subparsers(dest="command", required=True).add_parser("latex")
        latex.add_argument("--state-root", help="service state directory for managed tools")
        actions = latex.add_subparsers(dest="action", required=True)
        actions.add_parser("check", help="Check the service-side LaTeX toolchain")
        actions.add_parser("install", help="Install the service-side TeX packages")
        build = actions.add_parser("compile", help="Compile a project with pdfLaTeX")
        build.add_argument("project")
        build.add_argument("main")
        inverse = actions.add_parser("inverse-search", help="Map a PDF position to source")
        inverse.add_argument("project")
        inverse.add_argument("build_id")
        inverse.add_argument("page", type=int)
        inverse.add_argument("x", type=float)
        inverse.add_argument("y", type=float)
        return parser

    def run(self, argv: Sequence[str] | None = None) -> int:
        args = self.build_parser().parse_args(argv)
        state_root = args.state_root or os.environ.get("ELECTROBOY_SERVICE_STATE_ROOT") or os.environ.get("ELECTROBOY_SERVICE_ROOT") or os.getcwd()
        tool_dir = managed_bin(state_root)
        try:
            if args.action == "install":
                if shutil.which("apt-get"):
                    command = ["apt-get", "install", "-y", "latexmk", "biber", "texlive-latex-recommended", "texlive-latex-extra", "texlive-fonts-recommended", "texlive-bibtex-extra"]
                else:
                    raise RuntimeError("automatic installation requires apt-get; install TeX Live and latexmk using your platform's package manager, then run electroboy latex check")
                if os.geteuid() != 0:
                    if not shutil.which("sudo"):
                        raise RuntimeError("installation needs administrator privileges; run this command as root")
                    command.insert(0, "sudo")
                result = subprocess.run(command, check=False)
                if result.returncode:
                    return result.returncode
                missing = [name for name, path in check_tools().items() if not path]
                if missing:
                    raise RuntimeError("installation did not provide: " + ", ".join(missing))
                print("LaTeX toolchain installed and verified.")
                return 0
            if args.action == "check":
                result = check_tools(tool_dir)
                print(json.dumps(result, indent=2))
                return 0 if all(result.values()) else 1
            if args.action == "compile":
                result = compile_project(args.project, args.main, tool_dir=tool_dir)
                print(json.dumps(result, indent=2))
                return 0 if result["ok"] else 1
            result = inverse_search(args.project, args.build_id, args.page, args.x, args.y,
                                    tool_dir=tool_dir)
            print(json.dumps(result, indent=2))
            return 0
        except (OSError, ValueError, RuntimeError) as error:
            print(str(error), file=sys.stderr)
            return 1


def command_provider() -> LatexCommands:
    return LatexCommands()
