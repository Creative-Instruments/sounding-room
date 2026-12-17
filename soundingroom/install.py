"""Install SoundingRoom skills and offline MCP configuration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
from tempfile import NamedTemporaryFile

from soundingroom.registry import (
    BUNDLE_ROOT, SKILLS, SOURCE_ROOT, inside_directory, resolve_repo_root, skill_frontmatter,
)


SKILL_DESTINATIONS = {
    "claude": ".claude/skills",
    "codex": ".agents/skills",
    "gemini": ".gemini/skills",
    "cursor": ".cursor/skills",
}
TARGETS = (*SKILL_DESTINATIONS, "claude-desktop", "all")
AGENT = Path("agents/soundingroom-agent.md")
SHARED_SKILL_FILES = ("soundingroom_chrome.py", "studio.css")
IGNORED_DIRECTORIES = {"__pycache__", "env", "venv"}


def _directory(path: Path, option: str) -> Path:
    if "\0" in os.fspath(path) or ".." in path.parts:
        raise ValueError(f"{option} must be a directory path without '..' or NUL bytes.")
    try:
        return path.expanduser().resolve()
    except RuntimeError as exc:
        raise ValueError(f"Could not resolve {option}.") from exc


def _check_path(path: Path, *, directory: bool = False) -> None:
    for parent in reversed(path.parents):
        if parent.is_symlink():
            raise ValueError(f"Symlinked directory is not supported for safety ({parent}). "
                             "Use --scope project --project-dir with a real project directory, or use a real destination.")
        if parent.exists() and not parent.is_dir():
            raise ValueError(f"Expected a regular directory at {parent}.")
    if path.is_symlink() and (directory or path.is_dir()):
        raise ValueError(f"Symlinked directory is not supported for safety ({path}). "
                         "Use --scope project --project-dir with a real project directory, or use a real destination.")
    if path.is_symlink() or (path.exists() and not (path.is_dir() if directory else path.is_file())):
        raise ValueError(f"Refusing to write through a link or incompatible path at {path}.")


def _protect_runtime(path: Path, runtime: Path) -> None:
    if any(inside_directory(path, root) for root in (runtime, BUNDLE_ROOT, Path(__file__).resolve().parent)):
        raise ValueError("Install destinations must be outside the SoundingRoom plugin root.")
    if (SOURCE_ROOT / "skills").is_dir() and inside_directory(path, SOURCE_ROOT):
        raise ValueError("Install destinations must be outside the SoundingRoom plugin root.")
    # An installed wheel can also be launched from a separate copy of the checkout.
    if any((parent / ".claude-plugin/plugin.json").is_file()
           and (parent / "skills/soundingroom-mode/SKILL.md").is_file()
           for parent in (path, *path.parents)):
        raise ValueError("Install destinations must be outside the SoundingRoom plugin root.")


def _check_skill(destination: Path, slug: str, *, force: bool) -> None:
    _check_path(destination, directory=True)
    if not destination.exists() or force:
        return
    metadata = destination / "SKILL.md"
    if metadata.is_file() and not metadata.is_symlink():
        try:
            if skill_frontmatter(metadata, ("name",))["name"] == slug:
                return
        except ValueError:
            pass
    raise ValueError(f"Existing skill at {destination} has no matching SoundingRoom name. Use --force to update it.")


def _skill_files(directory: Path):
    _check_path(directory, directory=True)
    _check_path(directory / "SKILL.md")
    if not (directory / "SKILL.md").is_file():
        raise ValueError(f"Missing SoundingRoom skill at {directory}.")
    yield from _walk_skill_files(directory)


def _walk_skill_files(directory: Path):
    for path in sorted(directory.iterdir()):
        if path.name.startswith(".") or path.name in IGNORED_DIRECTORIES or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.is_symlink():
            raise ValueError(f"SoundingRoom skill contains a link at {path}.")
        if path.is_dir():
            yield from _walk_skill_files(path)
        elif path.is_file():
            yield path


def _desktop_config(home: Path) -> Path:
    if sys.platform == "darwin":
        base = home / "Library/Application Support/Claude"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home / "AppData/Roaming") / "Claude"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude"
    return base / "claude_desktop_config.json"


def _configuration(path: Path, entry: dict, *, force: bool) -> tuple[bytes | None, bytes]:
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON keys.")
        return result

    def invalid_constant(_):
        raise ValueError("Invalid JSON constant.")

    _check_path(path)
    original = path.read_bytes() if path.exists() else None
    try:
        updated = json.loads(original, object_pairs_hook=unique_keys,
                             parse_constant=invalid_constant) if original is not None else {}
        if not isinstance(updated, dict) or not isinstance(updated.setdefault("mcpServers", {}), dict):
            raise ValueError("Expected an object with an mcpServers object.")
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Malformed MCP configuration at {path}. Repair it before installing.") from exc
    servers = updated["mcpServers"]
    if "soundingroom" in servers and servers["soundingroom"] != entry and not force:
        raise ValueError(f"Existing SoundingRoom MCP entry at {path} differs. Use --force to replace it.")
    servers["soundingroom"] = entry
    try:
        rendered = json.dumps(updated, ensure_ascii=True, allow_nan=False, indent=2) + "\n"
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Malformed MCP configuration at {path}. Repair it before installing.") from exc
    return original, rendered.encode("utf-8")


def _atomic_write(path: Path, data: bytes, mode: int, *, config: bool = False,
                  original: bytes | None = None) -> None:
    _check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, prefix=".soundingroom-", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temporary.chmod(mode)
        _check_path(path)
        if config and (path.read_bytes() if path.exists() else None) != original:
            raise ValueError(f"MCP configuration at {path} changed during installation. Retry to merge it.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def install(*, target: str, scope: str, project_dir: Path | None, workspace_root: Path | None,
            force: bool, dry_run: bool) -> dict:
    runtime = resolve_repo_root()
    targets = tuple(SKILL_DESTINATIONS) if target == "all" else (target,)
    if project_dir is not None and scope == "user":
        raise ValueError("--project-dir applies to project scope. Use --workspace-root to configure MCP.")
    if workspace_root is None and ("claude-desktop" in targets or (scope == "user" and "cursor" in targets)):
        raise ValueError("Claude Desktop and user-scope Cursor MCP installations require --workspace-root.")
    project = _directory(project_dir or Path.cwd(), "--project-dir")
    home = Path.home().resolve()
    base = home if scope == "user" else project
    workspace = _directory(workspace_root, "--workspace-root") if workspace_root is not None else project
    if workspace_root is not None and not workspace.is_dir():
        raise ValueError("--workspace-root must be an existing directory.")

    copies = {}
    for client in targets:
        if client not in SKILL_DESTINATIONS:
            continue
        _protect_runtime(base, runtime)
        skill_root = base / SKILL_DESTINATIONS[client]
        for filename in SHARED_SKILL_FILES:
            source = runtime / "skills" / filename
            destination = skill_root / filename
            _check_path(source)
            _check_path(destination)
            if not source.is_file():
                raise ValueError(f"SoundingRoom is missing its shared skill asset {filename}.")
            if destination.exists() and not force and destination.read_bytes() != source.read_bytes():
                raise ValueError(f"Existing asset at {destination} differs from SoundingRoom. Use --force to update it.")
            copies[destination] = source
        for skill in SKILLS:
            source = runtime / "skills" / skill.slug
            destination = skill_root / skill.slug
            _check_skill(destination, skill.slug, force=force)
            for source_file in _skill_files(source):
                path = destination / source_file.relative_to(source)
                _check_path(path)
                copies[path] = source_file
        if client == "claude":
            source_agent = runtime / AGENT
            _check_path(source_agent)
            if not source_agent.is_file():
                raise ValueError("SoundingRoom is missing its Claude agent.")
            agent = base / ".claude" / AGENT
            _check_path(agent)
            if agent.exists() and not force and agent.read_bytes() != source_agent.read_bytes():
                raise ValueError(f"Existing agent at {agent} differs from SoundingRoom. Use --force to update it.")
            copies[agent] = source_agent

    configs = {}
    mcp = {}
    for client in targets:
        if client == "cursor":
            path = base / ".cursor/mcp.json"
        elif client == "claude-desktop":
            path = _desktop_config(home)
        else:
            continue
        _protect_runtime(path, runtime)
        entry = {
            "command": sys.executable,
            "args": ["-I", str(Path(__file__).resolve().with_name("mcp_server.py")),
                     "--repo-root", str(runtime), "--workspace-root", str(workspace)],
        }
        configs[path] = _configuration(path, entry, force=force)
        mcp[str(path)] = {"mcpServers": {"soundingroom": entry}}

    warnings = []
    if mcp:
        executable = Path(sys.executable)
        for candidate in (executable, executable.resolve()):
            parts = tuple(part.casefold() for part in candidate.parts)
            if "archive-v0" in parts or ("uv", "cache") in zip(parts, parts[1:]):
                warnings.append("This Python executable is in a transient uv cache. Install SoundingRoom into "
                                "a persistent Python environment before writing MCP configuration.")
                break

    if not dry_run:
        for path, source in copies.items():
            _atomic_write(path, source.read_bytes(), stat.S_IMODE(source.stat().st_mode))
        for path, (original, updated) in configs.items():
            mode = stat.S_IMODE(path.stat().st_mode) if original is not None else 0o600
            _atomic_write(path, updated, mode, config=True, original=original)

    return {
        "dry_run": dry_run, "targets": list(targets), "scope": scope,
        "files": [str(path) for path in (*copies, *configs)], "mcp": mcp, "warnings": warnings,
    }


def format_install(report: dict) -> str:
    action = "Would write" if report["dry_run"] else "Installed"
    lines = [f"{action} {len(report['files'])} file(s) for {', '.join(report['targets'])}."]
    lines.extend(report["files"])
    for path, config in report["mcp"].items():
        lines.append(f"\nMCP entry for {path}\n{json.dumps(config, indent=2)}")
    if report["mcp"]:
        lines.append("\nGenerated MCP entries use local absolute paths. Keep them local and use a persistent Python environment.")
    lines.extend(f"Warning: {warning}" for warning in report["warnings"])
    return "\n".join(lines)
