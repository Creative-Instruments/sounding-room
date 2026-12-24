#!/usr/bin/env python3
"""Install the plugin through real client marketplaces and verify the package."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


MARKETPLACE = "creative-instruments-sounding-room"
PLUGIN = "sounding-room"
PLUGIN_ID = f"{PLUGIN}@{MARKETPLACE}"
AGENT = "soundingroom-agent"
VERSION = "2.3.1"
EXPECTED_SKILLS = (
    "ask-the-panel",
    "audience-ad-testing-lab",
    "audience-data-lab",
    "audience-panel-builder",
    "content-simulator",
    "crisis-simulator",
    "focus-group-moderator",
    "real-world-outcome-data-prep",
    "soundingroom-help",
    "soundingroom-mode",
)


class SmokeFailure(RuntimeError):
    pass


def run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=cwd,
        timeout=90,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if check and result.returncode != 0:
        raise SmokeFailure(
            f"command failed with {result.returncode}: {' '.join(command)}"
        )
    return result


def json_output(command: list[str], *, env: dict[str, str] | None = None) -> object:
    result = run(command, env=env)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SmokeFailure(f"command did not return JSON: {' '.join(command)}") from exc


def require_client(name: str) -> None:
    if shutil.which(name) is None:
        raise SmokeFailure(f"required client is unavailable: {name}")


def assert_skill_tree(plugin_root: Path) -> None:
    observed = sorted(
        path.parent.name for path in (plugin_root / "skills").glob("*/SKILL.md")
        if path.is_file()
    )
    if observed != list(EXPECTED_SKILLS):
        raise SmokeFailure(f"Unexpected skill inventory in {plugin_root}: {observed}")


def verify_installed_runtime(plugin_root: Path) -> None:
    scripts = plugin_root / "skills" / "real-world-outcome-data-prep" / "scripts"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(scripts)
    code = (
        "from outcome_data_prep.runtime_guard import require_approved_runtime; "
        "identity = require_approved_runtime('validate_study'); "
        f"assert identity.release_version == {VERSION!r}; "
        "assert identity.repository == 'Creative-Instruments/sounding-room'; "
        "print(identity.release_tree_sha256)"
    )
    run([sys.executable, "-c", code], env=env)


def smoke_claude(plugin_root: Path) -> None:
    require_client("claude")
    with tempfile.TemporaryDirectory(prefix="sounding-room-claude-") as config:
        env = os.environ.copy()
        env["CLAUDE_CONFIG_DIR"] = config
        run(
            [
                "claude",
                "plugin",
                "marketplace",
                "add",
                str(plugin_root),
                "--scope",
                "user",
            ],
            env=env,
        )
        run(
            ["claude", "plugin", "install", PLUGIN_ID, "--scope", "user"],
            env=env,
        )
        installed = json_output(["claude", "plugin", "list", "--json"], env=env)
        if not isinstance(installed, list):
            raise SmokeFailure("Claude plugin list must be an array")
        match = next(
            (
                item
                for item in installed
                if isinstance(item, dict) and item.get("id") == PLUGIN_ID
            ),
            None,
        )
        if match is None or match.get("enabled") is not True:
            raise SmokeFailure("Claude marketplace installation is not enabled")
        if match.get("version") != VERSION:
            raise SmokeFailure("Claude installed the wrong plugin version")
        install_path = match.get("installPath")
        if not isinstance(install_path, str):
            raise SmokeFailure("Claude did not report an installation path")
        installed_root = Path(install_path).resolve(strict=True)
        assert_skill_tree(installed_root)

        details = run(["claude", "plugin", "details", PLUGIN_ID], env=env).stdout
        if f"Skills ({len(EXPECTED_SKILLS)})" not in details:
            raise SmokeFailure(f"Claude did not discover exactly {len(EXPECTED_SKILLS)} skills")
        for skill in EXPECTED_SKILLS:
            if skill not in details:
                raise SmokeFailure(f"Claude inventory omitted {skill}")
        plain_details = re.sub(r"\x1b\[[0-9;]*m", "", details)
        agent = re.search(
            rf"(?m)^[ \t]*Agents \(1\):?(?:[ \t]+|[ \t]*\n[ \t]*[•*–-]?[ \t]*){AGENT}[ \t]*$",
            plain_details,
        )
        if not agent:
            raise SmokeFailure(f"Claude did not discover {AGENT} as its only plugin agent")
        verify_installed_runtime(installed_root)


def _codex_marketplaces(env: dict[str, str]) -> list[dict[str, object]]:
    payload = json_output(["codex", "plugin", "marketplace", "list", "--json"], env=env)
    if not isinstance(payload, dict) or not isinstance(payload.get("marketplaces"), list):
        raise SmokeFailure("Codex marketplace list has an unexpected shape")
    return [item for item in payload["marketplaces"] if isinstance(item, dict)]


def _portable_package_copy(plugin_root: Path, destination: Path) -> Path:
    packaged = destination / PLUGIN
    shutil.copytree(
        plugin_root,
        packaged,
        ignore=shutil.ignore_patterns(
            ".git",
            ".DS_Store",
            "__pycache__",
            "*.pyc",
            "*.pyo",
            ".cache",
            ".mypy_cache",
            ".nox",
            ".pytest_cache",
            ".ruff_cache",
            ".tox",
            ".venv",
            "env",
            "venv",
            "tmp",
            "dist",
        ),
    )
    return packaged


def _smoke_codex_from_package(packaged_root: Path, env: dict[str, str]) -> None:
    require_client("codex")
    if any(item.get("name") == MARKETPLACE for item in _codex_marketplaces(env)):
        raise SmokeFailure(
            f"Codex marketplace {MARKETPLACE} already exists; use a clean test environment"
        )

    marketplace_added = False
    plugin_added = False
    try:
        run(
            [
                "codex",
                "plugin",
                "marketplace",
                "add",
                str(packaged_root),
                "--json",
            ],
            env=env,
        )
        marketplace_added = True
        installation = json_output(["codex", "plugin", "add", PLUGIN_ID, "--json"], env=env)
        plugin_added = True

        payload = json_output(["codex", "plugin", "list", "--json"], env=env)
        if not isinstance(payload, dict) or not isinstance(payload.get("installed"), list):
            raise SmokeFailure("Codex plugin list has an unexpected shape")
        match = next(
            (
                item
                for item in payload["installed"]
                if isinstance(item, dict) and item.get("pluginId") == PLUGIN_ID
            ),
            None,
        )
        if (
            match is None
            or match.get("installed") is not True
            or match.get("enabled") is not True
        ):
            raise SmokeFailure("Codex marketplace installation is not enabled")
        if match.get("version") != VERSION:
            raise SmokeFailure("Codex installed the wrong plugin version")
        install_path = installation.get("installedPath") if isinstance(installation, dict) else None
        if not isinstance(install_path, str):
            raise SmokeFailure("Codex did not report an installed plugin path")
        installed_root = Path(install_path).resolve(strict=True)
        assert_skill_tree(installed_root)
        verify_installed_runtime(installed_root)
    finally:
        if plugin_added:
            run(["codex", "plugin", "remove", PLUGIN_ID, "--json"], env=env, check=False)
        if marketplace_added:
            run(
                [
                    "codex",
                    "plugin",
                    "marketplace",
                    "remove",
                    MARKETPLACE,
                    "--json",
                ],
                env=env,
                check=False,
            )


def smoke_codex(plugin_root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="sounding-room-codex-") as staging:
        packaged_root = _portable_package_copy(plugin_root, Path(staging))
        config = Path(staging) / "codex-config"
        config.mkdir()
        _smoke_codex_from_package(packaged_root, {**os.environ, "CODEX_HOME": str(config)})


def smoke_gemini(plugin_root: Path) -> None:
    require_client("gemini")
    with tempfile.TemporaryDirectory(prefix="sounding-room-gemini-") as staging:
        workspace = Path(staging).resolve()
        packaged_root = _portable_package_copy(plugin_root, workspace)
        config = workspace / "gemini-config"
        config.mkdir()
        env = {
            **os.environ,
            "GEMINI_CLI_HOME": str(config),
            "GEMINI_FORCE_FILE_STORAGE": "true",
            "GEMINI_CLI_TRUST_WORKSPACE": "true",
            "NO_COLOR": "1",
        }
        run(
            ["gemini", "extensions", "install", str(packaged_root), "--consent", "--skip-settings"],
            env=env,
            cwd=workspace,
        )
        listing = run(["gemini", "extensions", "list"], env=env, cwd=workspace)
        extensions = listing.stdout + listing.stderr
        if f"{PLUGIN} ({VERSION})" not in extensions or "Enabled (User): true" not in extensions:
            raise SmokeFailure("Gemini extension installation is not enabled at the expected version")
        installed_root = config / ".gemini" / "extensions" / PLUGIN
        assert_skill_tree(installed_root)
        listing = run(["gemini", "skills", "list"], env=env, cwd=workspace)
        details = listing.stdout + listing.stderr
        discovered = set(re.findall(r"^([\w-]+) \[Enabled\]$", details, re.MULTILINE))
        if missing := sorted(set(EXPECTED_SKILLS) - discovered):
            raise SmokeFailure(f"Gemini did not discover these enabled skills: {missing}")
        verify_installed_runtime(installed_root)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--plugin-root", type=Path, default=Path.cwd())
    result.add_argument(
        "--clients",
        nargs="+",
        choices=("claude", "codex", "gemini"),
        default=("claude", "codex"),
    )
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    plugin_root = args.plugin_root.expanduser().resolve(strict=True)
    assert_skill_tree(plugin_root)
    for client in args.clients:
        if client == "claude":
            smoke_claude(plugin_root)
        elif client == "codex":
            smoke_codex(plugin_root)
        elif client == "gemini":
            smoke_gemini(plugin_root)
    clients = ", ".join(args.clients)
    print(f"Plugin installation smoke test passed for all {len(EXPECTED_SKILLS)} skills: {clients}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
