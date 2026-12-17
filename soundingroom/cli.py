"""Unified command-line entry point for SoundingRoom."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from soundingroom import __version__
from soundingroom.doctor import diagnose, format_report
from soundingroom.install import TARGETS, format_install, install
from soundingroom.registry import GROUPS, Skill, list_skills, plugin_root
from soundingroom.runner import PROVIDERS, RunnerError, run_workers
from soundingroom.setup_extras import DEFAULT_VENV, DEFAULT_SUM_DIR, format_setup, setup


class _WorkerParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse normally echoes unknown arguments and invalid values.
        self.print_usage(sys.stderr)
        self.exit(2, "soundingroom run-workers: invalid arguments. See --help.\n")


def _worker_parser() -> argparse.ArgumentParser:
    parser = _WorkerParser(
        prog="soundingroom run-workers", allow_abbrev=False,
        description="Run one isolated text request per job using your provider API key.",
    )
    parser.add_argument("--jobs", required=True, type=Path, help="Planned job or packet JSON file.")
    parser.add_argument("--prompt", required=True, type=Path, help="Worker instruction Markdown file.")
    parser.add_argument("--output", required=True, type=Path, help="Responses JSONL file.")
    parser.add_argument("--provider", required=True, choices=PROVIDERS)
    parser.add_argument("--model", required=True)
    parser.add_argument("--allow-network-llm", action="store_true", help="Allow jobs to be sent to the provider.")
    parser.add_argument("--max-workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120, help="Provider request timeout in seconds.")
    parser.add_argument("--dry-run", action="store_true", help="Validate locally without sending or writing data.")
    parser.add_argument("--json", action="store_true")
    return parser


def _run_workers(argv: list[str]) -> int:
    args = _worker_parser().parse_args(argv)
    try:
        result = run_workers(
            jobs_path=args.jobs, prompt_path=args.prompt, output_path=args.output,
            provider=args.provider, model=args.model, allow_network_llm=args.allow_network_llm,
            max_workers=args.max_workers, timeout=args.timeout, dry_run=args.dry_run,
        )
    except RunnerError as exc:
        return _error(str(exc), as_json=args.json)
    text = (f"Dry run ready for {result['job_count']} job(s)."
            if args.dry_run else f"Collected {result['completed']} isolated worker response(s).")
    if result["local_paths_redacted"] or result["metadata_fields_removed"]:
        text += (f"\nInput cleanup redacted {result['local_paths_redacted']} local path(s) "
                 f"and removed {result['metadata_fields_removed']} metadata field(s).")
    _print(result, text, as_json=args.json)
    return 0


def _print(result, text: str, *, as_json: bool) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else text)


def _error(message: str, *, as_json: bool = False) -> int:
    if as_json:
        print(json.dumps({"error": message}))
    else:
        print(f"soundingroom: {message}", file=sys.stderr)
    return 1


def _skill_routes(skill: Skill, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"soundingroom {skill.group}", allow_abbrev=False)
    parser.add_argument("--list", action="store_true", help="List subcommands and their script paths.")
    parser.add_argument("action", nargs="?", choices=skill.commands)
    if argv and argv[0] in skill.commands:
        action, *extra = argv
        command = skill.commands[action]
        script = plugin_root() / skill.script(action)
        if not script.is_file():
            return _error(f"Skill script missing at {skill.script(action).as_posix()}.")
        return subprocess.run([sys.executable, str(script), *command.args, *extra], shell=False).returncode
    args = parser.parse_args(argv)
    if args.list and args.action is None:
        for action, command in skill.commands.items():
            route = " ".join([skill.script(action).as_posix(), *command.args])
            print(f"{action:<20} {route}")
        return 0
    if args.action:
        parser.error("Put the subcommand immediately after the skill group, or use --list.")
    parser.print_help()
    return 0


def _mcp(argv: list[str]) -> int:
    try:
        from soundingroom.mcp_server import main as mcp_main
    except ModuleNotFoundError as exc:
        if exc.name != "soundingroom.mcp_server":
            raise
        return _error("The MCP server is missing. Use a SoundingRoom checkout that includes soundingroom/mcp_server.py.")
    return mcp_main(argv)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="soundingroom", description="SoundingRoom audience simulation tools.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    doctor_parser = commands.add_parser("doctor", help="Check the plugin and local power modules.", allow_abbrev=False)
    doctor_parser.add_argument("--json", action="store_true")
    doctor_parser.add_argument("--venv", type=Path)
    doctor_parser.add_argument("--sum-repo", type=Path)
    setup_parser = commands.add_parser("setup", help="Install optional modules in a dedicated venv.", allow_abbrev=False)
    setup_parser.add_argument("--with", dest="modules", action="append", required=True, metavar="MODULES")
    setup_parser.add_argument("--venv", type=Path, default=DEFAULT_VENV)
    setup_parser.add_argument("--sum-dir", type=Path, default=DEFAULT_SUM_DIR)
    setup_parser.add_argument("--dry-run", action="store_true")
    setup_parser.add_argument("--json", action="store_true")
    install_parser = commands.add_parser("install", help="Install SoundingRoom skills and MCP configuration.",
                                         allow_abbrev=False)
    install_parser.add_argument("--target", choices=TARGETS, default="all",
                                help="AI client to install into (default: all coding clients).")
    install_parser.add_argument("--scope", choices=("project", "user"), default="project",
                                help="Install into the project or your home directory (default: project).")
    install_parser.add_argument("--project-dir", type=Path, help="Project directory (default: current directory).")
    install_parser.add_argument("--workspace-root", type=Path,
                                help="Confine MCP to this existing workspace. Required for Claude Desktop and user-scope Cursor.")
    install_parser.add_argument("--force", action="store_true", help="Replace conflicting SoundingRoom files and MCP entries.")
    install_parser.add_argument("--dry-run", action="store_true", help="Preview every destination without writing.")
    install_parser.add_argument("--json", action="store_true")
    commands.add_parser("skills", help="List SoundingRoom skills.").add_argument("--json", action="store_true")
    commands.add_parser("run-workers", help="Run isolated jobs with your provider API key.")
    commands.add_parser("mcp", help="Start the SoundingRoom MCP server.")
    for group, skill in GROUPS.items():
        commands.add_parser(group, help=f"Run {skill.slug} scripts.")

    first, *remaining = argv or [None]
    if first == "run-workers":
        return _run_workers(remaining)
    if first == "mcp":
        return _mcp(remaining)
    args = None
    try:
        if first in GROUPS:
            return _skill_routes(GROUPS[first], remaining)
        args = parser.parse_args(argv)
        if args.command == "doctor":
            report = diagnose(venv=args.venv, sum_repo=args.sum_repo)
            _print(report, format_report(report), as_json=args.json)
            return 0 if report["ready"] else 1
        if args.command == "setup":
            report = setup(args.modules, venv=args.venv, sum_dir=args.sum_dir, dry_run=args.dry_run)
            _print(report, format_setup(report), as_json=args.json)
            return 0 if report["dry_run"] or report["ready"] else 1
        if args.command == "install":
            report = install(target=args.target, scope=args.scope, project_dir=args.project_dir,
                             workspace_root=args.workspace_root, force=args.force, dry_run=args.dry_run)
            _print(report, format_install(report), as_json=args.json)
            return 0
        skills = list_skills(plugin_root())
        _print(skills, "\n".join(f"{skill['name']}\n  {skill['description']}" for skill in skills), as_json=args.json)
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return _error(str(exc), as_json=getattr(args, "json", False))
