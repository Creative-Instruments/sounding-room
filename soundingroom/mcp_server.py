"""Serve SoundingRoom's local scripts and documentation over MCP stdio."""

from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
from threading import Thread
from time import monotonic
from typing import BinaryIO


SERVER_NAME = "soundingroom-mcp"
VERSION = "2.2.1"
PROTOCOLS = ("2025-03-26", "2024-11-05")
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(PACKAGE_ROOT))

from soundingroom.registry import registered_scripts

MAX_FRAME = 8 * 1024 * 1024
MAX_HEADER_LINE = 8192
MAX_CAPTURE = 64 * 1024
DEFAULT_TIMEOUT = 120
MAX_TIMEOUT = 600
KEY_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "APIFY_TOKEN")
AGENT = "soundingroom-agent"
RUNNER_NAME = "soundingroom_run_isolated_workers"
RUNNER_DISABLED = (
    "SoundingRoom keeps MCP deterministic and offline by default. Enable isolated "
    "LLM workers with both --allow-network-llm and SOUNDINGROOM_ALLOW_API_RUNNER=1."
)
SKILLS = {
    "ad": "audience-ad-testing-lab",
    "data": "audience-data-lab",
    "panel": "audience-panel-builder",
    "outcomes": "real-world-outcome-data-prep",
    "ask": "ask-the-panel",
    "content": "content-simulator",
    "crisis": "crisis-simulator",
    "focus": "focus-group-moderator",
    "help": "soundingroom-help",
    "mode": "soundingroom-mode",
}
DEPLOYMENT_URI = "soundingroom://docs/agency-platform-deployment"
PLAYBOOK_INDEX = Path("skills/soundingroom-mode/references/playbooks.md")
DEPLOYMENT_FALLBACK = """# Deploy SoundingRoom over MCP

Launch the stdio server with Python 3.11 or later and pass
`--workspace-root /absolute/path/to/your/workspace` for each approved workspace.
Relative paths use the launch directory if it is approved, or the first workspace
root otherwise. Run with `--list-tools` to inspect inputs and use
`soundingroom_doctor` to check local dependencies.

Local tools run without LLM API access. To use the separate isolated worker
runner, enable both `--allow-network-llm` and `SOUNDINGROOM_ALLOW_API_RUNNER=1`
and configure the provider key in the server environment.
"""


class InvalidParams(ValueError):
    """A request or tool argument failed validation."""


@dataclass(frozen=True)
class Argument:
    schema: dict
    flag: str | None
    required: bool = False
    path: str | None = None


def argument(flag=None, *, kind="string", required=False, path=None, description=None,
             choices=(), repeated=False, minimum=None, maximum=None):
    schema = {"type": kind}
    if kind == "string":
        schema["minLength"] = 1
    if choices:
        schema["enum"] = list(choices)
    if minimum is not None:
        schema["minimum"] = minimum
    if maximum is not None:
        schema["maximum"] = maximum
    if repeated:
        schema = {"type": "array", "items": schema, "minItems": 1}
    if description:
        schema["description"] = description
    return Argument(schema, flag, required, path)


def read_path(flag=None, *, required=False, repeated=False, description="Input file or directory path."):
    return argument(flag, required=required, path="read", repeated=repeated, description=description)


def write_path(flag=None, *, required=False, description="Output file or directory path."):
    return argument(flag, required=required, path="write", description=description)


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: dict[str, Argument] = field(default_factory=dict)
    script: Path | None = None
    prefix: tuple[str, ...] = ()
    exclusive: tuple[str, ...] = ()

    def schema(self, name):
        properties = {key: arg.schema for key, arg in self.arguments.items()}
        if self.script is not None:
            properties["timeout_seconds"] = {
                "type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT, "default": DEFAULT_TIMEOUT,
                "description": "Maximum wall-clock seconds for the script.",
            }
        schema = {
            "type": "object", "properties": properties, "additionalProperties": False,
            "required": [key for key, arg in self.arguments.items() if arg.required],
        }
        if self.exclusive:
            schema["oneOf"] = [{"required": [key]} for key in self.exclusive]
        return {"name": name, "description": self.description, "inputSchema": schema}


def script_tool(skill, script, description, arguments, *, prefix=(), exclusive=()):
    script_path = Path("skills") / SKILLS[skill] / "scripts" / script
    return Tool(description, arguments, script_path, prefix, exclusive)


SAMPLING_MODE = argument("--sampling-mode", choices=("standard", "verbalized", "verbalized_tail"))
PANEL = read_path("--panel", description="Saved SoundingRoom panel file.")
CONTENT_RUN = read_path("--run-dir", required=True, description="Content Simulator run directory.")
TOOLS = {
    "soundingroom_doctor": Tool("Check Python, SoundingRoom skills and agent, optional modules, CLIs, and key presence."),
    "soundingroom_list_skills": Tool("List the ten SoundingRoom skills and the SoundingRoom Mode playbooks."),
    "soundingroom_mode_doctor": script_tool(
        "mode", "soundingroom_session.py", "Check SoundingRoom Mode and find saved panels and runs.",
        {"search_dir": read_path("--search-dir"), "sum_repo": read_path("--sum-repo")},
        prefix=("doctor", "--json"),
    ),
    "soundingroom_scrub_transcript": script_tool(
        "panel", "prepare_transcript_voicebank.py", "Scrub PII from authorized transcripts and export voicebank candidates.",
        {
            "input": read_path("--input", required=True),
            "output": write_path("--output", description="New JSON file. Defaults to voicebank-bundle.json in the workspace."),
            "permissioned": argument("--permissioned", kind="boolean", description="Confirm reuse is authorized."),
            "already_anonymized": argument("--already-anonymized", kind="boolean",
                                          description="Confirm reusable public or prescrubbed text. The scrub stays on."),
        },
    ),
    "soundingroom_rake_consumer_panel": script_tool(
        "panel", "rake_consumer_panel.py", "Rake a local candidate pool to Census or ACS marginals.",
        {
            "pool": read_path("--pool"), "nemotron_parquet": read_path("--nemotron-parquet"),
            "targets": read_path("--targets", required=True), "output": write_path("--output"),
            "tolerance": argument("--tolerance", kind="number", minimum=0),
            "max_iterations": argument("--max-iterations", kind="integer", minimum=1),
            "min_cell_count": argument("--min-cell-count", kind="integer", minimum=1),
            "states": argument("--state", repeated=True), "min_age": argument("--min-age", kind="integer"),
            "max_age": argument("--max-age", kind="integer"), "occupation": argument("--occupation"),
            "sample_size": argument("--sample-size", kind="integer", minimum=1),
            "seed": argument("--seed", kind="integer"),
        },
        exclusive=("pool", "nemotron_parquet"),
    ),
    "soundingroom_plan_content_sim": script_tool(
        "content", "plan_simulation.py", "Plan a content study or the second round of an existing study.",
        {
            "request": read_path("--request"), "ripple_from": read_path("--ripple-from"),
            "output_dir": write_path("--output-dir", required=True), "sampling_mode": SAMPLING_MODE,
        },
        exclusive=("request", "ripple_from"),
    ),
    "soundingroom_run_content_saliency": script_tool(
        "content", "run_content_saliency.py", "Attach post-reaction SUM or imported attention overlays.",
        {
            "plan": read_path("--plan", required=True),
            "provider": argument("--provider", choices=("sum", "imported_heatmap"), required=True),
            "output_dir": write_path("--output-dir", description="Defaults to the plan's directory."),
            "responses": read_path("--responses", required=True, repeated=True),
            "overlays": argument("--overlay", repeated=True, path="overlay",
                                 description="Imported PNGs as VARIANT_ID[:POSITION]=PATH."),
            "sum_repo": read_path("--sum-repo", description="Must match the operator's configured SOUNDINGROOM_SUM_REPO."),
            "from_pretrained": read_path("--from-pretrained", description="Local model configured as SOUNDINGROOM_SUM_MODEL_PATH."),
            "image_timeout_seconds": argument("--timeout", kind="number", minimum=1, maximum=MAX_TIMEOUT),
        },
    ),
    "soundingroom_aggregate_content_sim": script_tool(
        "content", "aggregate_simulation.py", "Aggregate completed Content Simulator reactions.",
        {
            "run_dir": CONTENT_RUN, "output": write_path("--output"),
            "saliency_index": read_path("--saliency-index"),
            "ssr_mode": argument("--ssr-mode", choices=("off", "lexical", "local-dense")),
            "ssr_model_path": read_path("--ssr-model-path", description="Local model configured as SOUNDINGROOM_SSR_MODEL_PATH."),
        },
    ),
    "soundingroom_render_content_html": script_tool(
        "content", "render_simulation_html.py", "Render the offline Content Simulator report.",
        {"run_dir": CONTENT_RUN, "output": write_path("--output")},
    ),
    "soundingroom_plan_ask_panel": script_tool(
        "ask", "plan_roundtable.py", "Plan an Ask the Panel roundtable.",
        {
            "request": read_path(required=True), "panel": PANEL,
            "output": write_path("--out", required=True), "sampling_mode": SAMPLING_MODE,
        },
    ),
    "soundingroom_aggregate_ask_panel": script_tool(
        "ask", "aggregate_roundtable.py", "Aggregate Ask the Panel responses and optional interviews.",
        {
            "plan": read_path(required=True), "responses": read_path("--responses"),
            "follow_ups": read_path("--follow-ups"), "output": write_path("--out", required=True),
        },
    ),
    "soundingroom_render_ask_html": script_tool(
        "ask", "render_roundtable_html.py", "Render the offline Ask the Panel report.",
        {"summary": read_path(required=True), "output": write_path("--out", required=True)},
    ),
    "soundingroom_plan_focus_group": script_tool(
        "focus", "plan_focus_group.py", "Prepare a moderated focus group or solo interview.",
        {"request": read_path(required=True), "panel": PANEL, "output": write_path("--out", required=True)},
        prefix=("plan",),
    ),
    "soundingroom_focus_group_packet": script_tool(
        "focus", "plan_focus_group.py", "Build the isolated packet for one focus group participant turn.",
        {
            "plan": read_path("--plan", required=True), "round0": read_path("--round0", required=True),
            "discussion": read_path("--discussion", required=True),
            "participant_id": argument("--participant-id", required=True), "topic_id": argument("--topic-id", required=True),
            "round": argument("--round", kind="integer", required=True, minimum=1),
            "moderator_prompt": argument("--moderator-prompt", required=True),
            "output": write_path("--output"),
        },
        prefix=("packet",),
    ),
    "soundingroom_aggregate_focus_group": script_tool(
        "focus", "aggregate_focus_group.py", "Aggregate a moderated discussion and its private debrief.",
        {
            "plan": read_path(required=True), "round0": read_path(required=True),
            "discussion": read_path(required=True), "debrief": read_path("--debrief"),
            "output": write_path("--out", required=True),
        },
    ),
    "soundingroom_render_focus_group_html": script_tool(
        "focus", "render_focus_group_html.py", "Render the offline focus group debrief.",
        {"summary": read_path(required=True), "output": write_path("--out", required=True)},
    ),
    "soundingroom_plan_crisis": script_tool(
        "crisis", "crisis_game_master.py", "Initialize a native Crisis Simulator state file.",
        {
            "brief": read_path("--brief", required=True), "roster": read_path("--roster"), "panel": PANEL,
            "panel_group_map": read_path("--panel-group-map"),
            "preset": argument("--preset", choices=("pulse", "quick", "standard", "large", "custom")),
            "size": argument("--size", kind="integer", minimum=1),
            "state": write_path("--state", required=True),
        },
        prefix=("init",),
    ),
    "soundingroom_aggregate_crisis": script_tool(
        "crisis", "crisis_game_master.py", "Aggregate the native Crisis Simulator state.",
        {"state": read_path("--state", required=True), "output": write_path("--output", required=True)},
        prefix=("aggregate",),
    ),
    "soundingroom_render_crisis_html": script_tool(
        "crisis", "render_crisis_report.py", "Render the offline Crisis Simulator report.",
        {"input": read_path("--input", required=True), "output": write_path("--output", required=True)},
    ),
    RUNNER_NAME: Tool(
        "Run isolated text workers with the server operator's configured LLM API key.",
        {
            "jobs_path": read_path(required=True), "prompt_path": read_path(required=True),
            "output_path": write_path(required=True),
            "provider": argument(required=True, choices=("anthropic", "openai", "gemini")),
            "model": argument(required=True),
            "max_workers": argument(kind="integer", minimum=1),
            "timeout": argument(kind="integer", minimum=1, maximum=MAX_TIMEOUT),
            "dry_run": argument(kind="boolean"),
        },
    ),
}

RESOURCES = {
    DEPLOYMENT_URI: ("Agency platform deployment", Path("docs/guides/agency-platform-deployment.md")),
    "soundingroom://docs/how-it-works": ("How SoundingRoom works", Path("docs/how-it-works.md")),
    **{
        f"soundingroom://skills/{slug}/SKILL.md": (slug, Path("skills") / slug / "SKILL.md")
        for slug in SKILLS.values()
    },
}


def validate(value, schema, label):
    kind = schema["type"]
    if kind == "array":
        if not isinstance(value, list) or len(value) < schema["minItems"]:
            raise InvalidParams(f"{label} must be a nonempty array.")
        for item in value:
            validate(item, schema["items"], label)
        return
    right_type = {
        "string": type(value) is str,
        "boolean": type(value) is bool,
        "integer": type(value) is int,
        "number": type(value) is int or (type(value) is float and math.isfinite(value)),
    }
    if not right_type[kind]:
        raise InvalidParams(f"{label} must be of type {kind}.")
    if kind == "string" and (not value.strip() or "\0" in value):
        raise InvalidParams(f"{label} must be nonempty and contain no NUL bytes.")
    if "enum" in schema and value not in schema["enum"]:
        raise InvalidParams(f"{label} is outside the supported choices.")
    if ("minimum" in schema and value < schema["minimum"]
            or "maximum" in schema and value > schema["maximum"]):
        raise InvalidParams(f"{label} is outside the supported range.")


def parse_json(raw):
    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    return json.loads(raw.decode("utf-8"), parse_constant=reject_constant)


def dump_json(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def inside_directory(path, root):
    if path.is_relative_to(root):
        return True
    # Filesystems can accept alternate case or Unicode spellings for the same directory.
    for ancestor in (path, *path.parents):
        try:
            if ancestor.samefile(root):
                return True
        except (FileNotFoundError, NotADirectoryError):
            continue
    return False


def capture_script(command, *, cwd, env, timeout, redactor):
    """Drain both streams while retaining only a bounded prefix from each."""
    buffers = [bytearray(), bytearray()]
    limit = MAX_CAPTURE + max((len(key.encode("utf-8")) for key in redactor.secrets), default=0) + 4

    def drain(stream, saved):
        try:
            with stream:
                while chunk := stream.read(8192):
                    remaining = limit - len(saved)
                    if remaining > 0:
                        saved.extend(chunk[:remaining])
        except (OSError, ValueError):
            # A timed-out child or descendant can lose its pipe during cleanup.
            return

    with subprocess.Popen(
        command, cwd=cwd, env=env, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, start_new_session=(os.name == "posix"),
    ) as process:
        threads = [Thread(target=drain, args=(stream, saved), daemon=True)
                   for stream, saved in zip((process.stdout, process.stderr), buffers)]
        stop_at = monotonic() + timeout
        for thread in threads:
            thread.start()
        expired = False
        try:
            process.wait(timeout=timeout)
            for thread in threads:
                thread.join(max(0, stop_at - monotonic()))
            expired = any(thread.is_alive() for thread in threads)
        except subprocess.TimeoutExpired:
            expired = True
        if expired:
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            elif process.poll() is None:
                process.kill()
            process.wait()
            return {"error": f"Script exceeded the {timeout}-second timeout."}, True

    result = {"exit_code": process.returncode}
    for label, saved in zip(("stdout", "stderr"), buffers):
        clean = redactor.text(bytes(saved).decode("utf-8", errors="replace"))
        if len(saved) > MAX_CAPTURE or len(clean) > MAX_CAPTURE:
            result[f"{label}_truncated"] = True
        if clean.strip():
            result[label] = clean[:MAX_CAPTURE].strip()
        if label == "stdout" and len(saved) <= MAX_CAPTURE:
            try:
                parsed = parse_json(bytes(saved))
                dump_json(parsed)
            except (ValueError, RecursionError):
                continue
            result.pop("stdout", None)
            result["result"] = parsed
    return result, bool(process.returncode)


class Redactor:
    def __init__(self):
        self.secrets = sorted({os.environ[name] for name in KEY_NAMES if os.environ.get(name)},
                              key=len, reverse=True)
        self.pattern = re.compile("|".join(map(re.escape, self.secrets))) if self.secrets else None

    def text(self, text):
        return self.pattern.sub("[redacted]", text) if self.pattern else text

    def value(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, dict):
            return {self.text(key): self.value(item) for key, item in value.items()}
        return value

    def offline_environment(self):
        env = {name: value for name, value in os.environ.items()
               if name not in KEY_NAMES and not (self.pattern and self.pattern.search(value))}
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1",
                   TORCH_FORCE_WEIGHTS_ONLY_LOAD="1")
        return env


class Server:
    def __init__(self, repo_root, workspace_roots, allow_network_llm):
        self.repo = repo_root
        self.roots = workspace_roots
        self.cwd = Path.cwd().resolve()
        if self.roots and not self.in_workspace(self.cwd):
            self.cwd = self.roots[0]
        self.allow_network_llm = allow_network_llm
        self.redactor = Redactor()
        self.model_paths = {
            name: Path(value).expanduser().resolve()
            for name, value in {
                "SOUNDINGROOM_SUM_REPO": os.environ.get("SOUNDINGROOM_SUM_REPO") or os.environ.get("SUM_REPO"),
                "SOUNDINGROOM_SUM_MODEL_PATH": os.environ.get("SOUNDINGROOM_SUM_MODEL_PATH"),
                "SOUNDINGROOM_SSR_MODEL_PATH": os.environ.get("SOUNDINGROOM_SSR_MODEL_PATH"),
            }.items()
            if value
        }

    @property
    def runner_enabled(self):
        return self.allow_network_llm and os.environ.get("SOUNDINGROOM_ALLOW_API_RUNNER") == "1"

    def catalog(self):
        return [tool.schema(name) for name, tool in TOOLS.items()
                if name != RUNNER_NAME or self.runner_enabled]

    def in_workspace(self, path):
        return not self.roots or any(path.is_relative_to(root) for root in self.roots)

    def path(self, raw, *, base=None, write=False, expand_user=True):
        validate(raw, {"type": "string"}, "Path")
        path = Path(raw)
        if expand_user:
            path = path.expanduser()
        if ".." in path.parts:
            raise InvalidParams("Path traversal with '..' is prohibited.")
        path = ((base or self.cwd) / path).resolve()
        if not self.in_workspace(path):
            raise InvalidParams("Path resolves outside the allowed workspace roots.")
        if write and any(inside_directory(path, root) for root in (self.repo, PACKAGE_ROOT)):
            raise InvalidParams("Output cannot target the SoundingRoom plugin root.")
        if write and any(inside_directory(path, root) for root in self.model_paths.values()):
            raise InvalidParams("Output cannot target a server-configured model or SUM checkout.")
        try:
            info = path.stat()
        except FileNotFoundError:
            return path
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise InvalidParams("Paths must refer to regular files or directories.")
        if write and stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
            raise InvalidParams("Output cannot target a multiply linked file.")
        return path

    def repo_file(self, relative):
        path = (self.repo / relative).resolve()
        if not path.is_relative_to(self.repo) or not path.is_file():
            raise InvalidParams("The SoundingRoom installation is missing a required file.")
        return path

    def doctor(self):
        modules = {name: importlib.util.find_spec(name) is not None
                   for name in ("torch", "duckdb", "sentence_transformers", "concordia", "openpyxl")}
        sum_repo = self.model_paths.get("SOUNDINGROOM_SUM_REPO")
        modules["sum"] = modules["torch"] and sum_repo is not None and (sum_repo / "inference.py").is_file()
        skills = {slug: (self.repo / "skills" / slug / "SKILL.md").is_file()
                  for slug in SKILLS.values()}
        agents = {AGENT: (self.repo / "agents" / f"{AGENT}.md").is_file()}
        scripts = set(registered_scripts()) | {tool.script for tool in TOOLS.values() if tool.script is not None}
        missing_scripts = []
        for script in sorted(scripts):
            try:
                self.repo_file(script)
            except InvalidParams:
                missing_scripts.append(script.as_posix())
        return {
            "ready": sys.version_info >= (3, 11) and all(skills.values()) and all(agents.values()) and not missing_scripts,
            "python": sys.version.split()[0], "skills": skills, "agents": agents, "optional_modules": modules,
            "missing_scripts": missing_scripts,
            "clis": {name: shutil.which(name) is not None for name in ("claude", "codex", "gemini")},
            "api_keys": {name: bool(os.environ.get(name)) for name in KEY_NAMES},
        }

    def list_skills(self):
        skills = []
        for slug in SKILLS.values():
            spec = self.repo_file(Path("skills") / slug / "SKILL.md").read_text(encoding="utf-8")
            _, _, spec = spec.partition("---\n")
            frontmatter, _, body = spec.partition("\n---\n")
            fields = dict(re.findall(r"^(name|description|display_name):\s*(.+)$", frontmatter, re.MULTILINE))
            heading = re.search(r"^# (.+)$", body, re.MULTILINE)
            description = fields.get("description", "")
            if description.startswith('"') and description.endswith('"'):
                description = json.loads(description)
            skills.append({
                "slug": slug, "display_name": fields.get("display_name") or (heading.group(1) if heading else slug),
                "description": description,
            })
        index = self.repo_file(PLAYBOOK_INDEX).read_text(encoding="utf-8")
        playbooks = [{"slug": slug, "display_name": re.sub(r"^[A-Z]\. ", "", title)}
                     for title, slug in re.findall(r"\[([^\]]+)\]\(\.\./playbooks/([\w-]+)\.md\)", index)]
        return {"skills": skills, "playbooks": playbooks}

    def arguments(self, tool, supplied):
        if not isinstance(supplied, dict):
            raise InvalidParams("Tool arguments must be an object.")
        schema = tool.schema("")["inputSchema"]
        properties = schema["properties"]
        if supplied.keys() - properties.keys():
            raise InvalidParams("Tool arguments include unsupported fields.")
        if missing := [key for key in schema["required"] if key not in supplied]:
            raise InvalidParams(f"Missing required arguments: {', '.join(missing)}.")
        if tool.exclusive and sum(key in supplied for key in tool.exclusive) != 1:
            raise InvalidParams(f"Provide exactly one of: {', '.join(tool.exclusive)}.")
        for key, value in supplied.items():
            validate(value, properties[key], key)
        return {key: self.path_argument(value, tool.arguments[key])
                for key, value in supplied.items() if key != "timeout_seconds"}

    def path_argument(self, value, arg):
        if arg.path == "overlay":
            overlays = []
            for overlay in value:
                selector, equals, raw_path = overlay.partition("=")
                if not selector or not equals:
                    raise InvalidParams("Each overlay must be VARIANT_ID[:POSITION]=PATH.")
                overlays.append(f"{selector}={self.path(raw_path)}")
            return overlays
        if arg.path and isinstance(value, list):
            return [self.path(item, write=arg.path == "write") for item in value]
        if arg.path:
            return self.path(value, write=arg.path == "write")
        return value

    def document(self, path):
        """Inspect paths referenced inside confined JSON inputs before delegation."""
        if not path.is_file():
            return {}
        with path.open("rb") as stream:
            payload = stream.read(MAX_FRAME + 1)
        if len(payload) > MAX_FRAME:
            raise InvalidParams("JSON input exceeds the path inspection limit.")
        value = parse_json(payload)
        if not isinstance(value, dict):
            raise InvalidParams("Expected an object in the JSON input.")
        return value

    def check_content_paths(self, name, args):
        """Validate derived filenames and JSON references used by the content scripts."""
        if name == "soundingroom_plan_content_sim":
            outputs = ("simulation-plan.json", "round1-jobs.json") if "request" in args else ("round2-ripple-jobs.json",)
            for filename in outputs:
                self.path(filename, base=args["output_dir"], write=True)
            if "request" in args and self.roots:
                request = args["request"]
                document = self.document(request)
                panel = document.get("panel_source") or {}
                if panel.get("type", "").strip() in {"saved_panel_json", "saved_panel_zip"}:
                    self.check_request_path(panel.get("path", ""), request.parent)
                for variant in document.get("variants") or []:
                    for asset in variant.get("assets") or []:
                        self.check_request_path(asset.get("path", ""), request.parent)
        if name == "soundingroom_run_content_saliency":
            plan = args["plan"]
            if "output_dir" not in args:
                args["output_dir"] = self.path(str(plan.parent), write=True)
            self.path("saliency-index.json", base=args["output_dir"], write=True)
            if self.roots:
                for filename in ("round1-jobs.json", "round2-responses.jsonl"):
                    self.path(filename, base=plan.parent)
                self.check_plan_assets(plan)

        run_dir = args.get("run_dir", args.get("ripple_from"))
        if run_dir is None:
            return
        if self.roots:
            for filename in (
                "simulation-plan.json", "round1-jobs.json", "round1-responses.jsonl",
                "round2-ripple-jobs.json", "round2-responses.jsonl",
            ):
                self.path(filename, base=run_dir)
        if name == "soundingroom_aggregate_content_sim":
            if "output" not in args:
                args["output"] = self.path("simulation-results.json", base=run_dir, write=True)
            if index := args.get("saliency_index"):
                self.path("saliency-assets", base=run_dir, write=True)
                if self.roots:
                    self.check_plan_assets(self.path("simulation-plan.json", base=run_dir))
                    self.check_image_references(self.document(index).get("entries") or [], index.parent)
        if name == "soundingroom_render_content_html":
            if "output" not in args:
                args["output"] = self.path("simulation-readout.html", base=run_dir, write=True)
            if self.roots:
                self.path("synthesis.json", base=run_dir)
                results = self.document(self.path("simulation-results.json", base=run_dir))
                self.check_image_references((results.get("saliency") or {}).get("entries") or [], run_dir)

    def check_request_path(self, raw, base):
        raw = str(raw).strip()
        path = self.path(raw, base=base, expand_user=False)
        # The planner falls back to the subprocess cwd when the request-relative file is absent.
        if not path.exists():
            self.path(raw, base=self.cwd, expand_user=False)

    def check_plan_assets(self, plan):
        for variant in self.document(plan).get("variants") or []:
            for asset in variant.get("assets") or []:
                self.path(asset["path"], base=plan.parent, expand_user=False)

    def check_image_references(self, entries, base):
        for entry in entries:
            for field_name in ("original_path", "overlay_path"):
                self.path(entry[field_name], base=base, expand_user=False)

    def configured_model(self, args, field_name, setting):
        if field_name not in args and setting not in self.model_paths:
            return
        configured = self.model_paths.get(setting)
        if configured is None or args.get(field_name, configured) != configured or not configured.is_dir():
            raise InvalidParams(f"{field_name} must match the server operator's local {setting} directory.")
        args[field_name] = self.path(str(configured))

    def configure_script(self, name, args):
        if name == "soundingroom_mode_doctor":
            if "search_dir" not in args:
                args["search_dir"] = self.cwd
        if name == "soundingroom_scrub_transcript" and "output" not in args:
            args["output"] = self.path("voicebank-bundle.json", write=True)
        if name == "soundingroom_plan_crisis":
            self.path(f"{args['state']}.lock", write=True)
        if name == "soundingroom_run_content_saliency" and args["provider"] == "sum":
            # SUM executes inference.py, so a client may only select the operator's checkout.
            trusted = self.model_paths.get("SOUNDINGROOM_SUM_REPO")
            if trusted is None:
                raise InvalidParams("The server operator must configure SOUNDINGROOM_SUM_REPO before using SUM.")
            if args.get("sum_repo", trusted) != trusted:
                raise InvalidParams("The SUM checkout must match the server operator's SOUNDINGROOM_SUM_REPO.")
            args["sum_repo"] = self.path(str(trusted))
            inference = self.path(str(trusted / "inference.py"))
            if not inference.is_relative_to(trusted):
                raise InvalidParams("SUM inference.py must resolve inside the configured checkout.")
            self.configured_model(args, "from_pretrained", "SOUNDINGROOM_SUM_MODEL_PATH")
        if name == "soundingroom_aggregate_content_sim" and args.get("ssr_mode") == "local-dense":
            self.configured_model(args, "ssr_model_path", "SOUNDINGROOM_SSR_MODEL_PATH")
        self.check_content_paths(name, args)

    def script_result(self, name, tool, args, timeout):
        self.configure_script(name, args)
        command = [sys.executable, str(self.repo_file(tool.script)), *tool.prefix]
        if name == "soundingroom_mode_doctor":
            command.extend(("--repo", str(self.repo)))
        for key, spec in tool.arguments.items():
            if key not in args:
                continue
            value = args[key]
            if spec.flag is None:
                command.append(str(value))
            elif spec.schema["type"] == "boolean":
                if value:
                    command.append(spec.flag)
            else:
                # Bind values with '=' so strings starting with '-' cannot inject CLI options.
                command.extend(f"{spec.flag}={item}" for item in (value if isinstance(value, list) else [value]))
        result, failed = capture_script(
            command, cwd=self.cwd, env=self.redactor.offline_environment(), timeout=timeout, redactor=self.redactor,
        )
        if not failed:
            outputs = {key: str(args[key]) for key, spec in tool.arguments.items()
                       if spec.path == "write" and key in args}
            if outputs:
                result["outputs"] = outputs
        return result, failed

    def run_workers(self, args):
        if not Path(__file__).with_name("runner.py").is_file():
            return {"error": "The SoundingRoom isolated runner is unavailable in this installation."}, True
        with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink), redirect_stderr(sink):
            try:
                from soundingroom.runner import run_workers

                result = run_workers(**args, allow_network_llm=True)
            except Exception as exc:
                return {"error": f"Isolated runner failed: {exc}"}, True
        return result, False

    def tool_result(self, name, supplied):
        if name == RUNNER_NAME and not self.runner_enabled:
            return {"error": RUNNER_DISABLED}, True
        tool = TOOLS.get(name)
        if tool is None:
            raise InvalidParams("Unknown SoundingRoom tool.")
        try:
            args = self.arguments(tool, supplied)
            if name == "soundingroom_doctor":
                return self.doctor(), False
            if name == "soundingroom_list_skills":
                return self.list_skills(), False
            if name == RUNNER_NAME:
                return self.run_workers(args)
            return self.script_result(name, tool, args, supplied.get("timeout_seconds", DEFAULT_TIMEOUT))
        except (ValueError, OSError, RuntimeError, TypeError, KeyError, AttributeError) as exc:
            return {"error": str(exc)}, True

    def dispatch(self, method, params):
        if method == "initialize":
            requested = params.get("protocolVersion")
            if requested is not None and not isinstance(requested, str):
                raise InvalidParams("protocolVersion must be a string.")
            return {
                "protocolVersion": requested if requested in PROTOCOLS else PROTOCOLS[0],
                "serverInfo": {"name": SERVER_NAME, "version": VERSION},
                "capabilities": {"tools": {}, "resources": {}},
            }
        if method == "ping" or method == "notifications/initialized":
            return {}
        if method == "tools/list":
            return {"tools": self.catalog()}
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str):
                raise InvalidParams("A tool name is required.")
            result, failed = self.tool_result(name, params.get("arguments", {}))
            result = self.redactor.value(result)
            text = dump_json(result)
            if len(text) > MAX_FRAME // 4:
                result, failed = {"error": "Tool result exceeded the response size limit."}, True
                text = dump_json(result)
            return {
                "content": [{"type": "text", "text": text}],
                "structuredContent": result,
                "isError": failed,
            }
        if method == "resources/list":
            return {"resources": [
                {"uri": uri, "name": title, "mimeType": "text/markdown"}
                for uri, (title, _) in RESOURCES.items()
            ]}
        if method == "resources/read":
            uri = params.get("uri")
            if not isinstance(uri, str) or uri not in RESOURCES:
                raise InvalidParams("Unknown SoundingRoom resource URI.")
            relative = RESOURCES[uri][1]
            candidate = self.repo / relative
            if uri == DEPLOYMENT_URI and not candidate.exists() and not candidate.is_symlink():
                content = DEPLOYMENT_FALLBACK
            else:
                with self.repo_file(relative).open("rb") as stream:
                    content = stream.read(MAX_FRAME + 1)
                if len(content) > MAX_FRAME:
                    raise InvalidParams("The resource exceeds the response size limit.")
                content = content.decode("utf-8")
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": self.redactor.text(content)}]}
        raise NotImplementedError

    def handle(self, request):
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return rpc_error(None, -32600, "Invalid Request")
        method = request.get("method")
        request_id = request.get("id")
        if not isinstance(method, str) or type(request_id) not in (type(None), str, int):
            return rpc_error(None, -32600, "Invalid Request")
        if "id" not in request or method.startswith("notifications/"):
            return None
        if isinstance(request_id, str):
            request_id = self.redactor.text(request_id)
        params = request.get("params", {})
        if not isinstance(params, dict):
            return rpc_error(request_id, -32602, "Parameters must be an object.")
        try:
            result = self.dispatch(method, params)
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except InvalidParams as exc:
            return rpc_error(request_id, -32602, self.redactor.text(str(exc)))
        except NotImplementedError:
            return rpc_error(request_id, -32601, "Method not found")
        except Exception:
            return rpc_error(request_id, -32603, "Internal server error")


def rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def read_line(stream: BinaryIO, limit: int) -> bytes:
    line = stream.readline(limit + 1)
    if len(line) > limit:
        chunk = line
        while chunk and not chunk.endswith(b"\n"):
            chunk = stream.readline(limit + 1)
    return line


def read_frame(stream):
    """Return (framed, payload); None payload denotes an invalid frame."""
    while line := stream.readline(MAX_HEADER_LINE + 1):
        if not line.lower().startswith((b"content-length:", b"content-type:")):
            if len(line) > MAX_HEADER_LINE and not line.endswith(b"\n"):
                line += read_line(stream, MAX_FRAME - len(line))
            if not line.strip():
                continue
            return False, line if len(line) <= MAX_FRAME else None

        length = None
        while line and line not in (b"\r\n", b"\n"):
            if len(line) > MAX_HEADER_LINE:
                return True, None
            name, separator, value = line.partition(b":")
            if name.lower() == b"content-length":
                size = value.strip()
                if length is not None or not size.isdigit() or len(size) > 10:
                    return True, None
                length = int(size)
                if length > MAX_FRAME:
                    return True, None
            elif not separator or name.lower() != b"content-type":
                return True, None
            line = stream.readline(MAX_HEADER_LINE + 1)
        if length is None or not line:
            return True, None
        payload = stream.read(length)
        return True, payload if len(payload) == length else None
    return None


def serve(server, source, output):
    while (frame := read_frame(source)) is not None:
        framed, payload = frame
        try:
            if payload is None:
                raise ValueError
            request = parse_json(payload)
        except (ValueError, RecursionError):
            response = rpc_error(None, -32700, "Parse error")
        else:
            if isinstance(request, list) and request:
                response = [reply for item in request if (reply := server.handle(item)) is not None]
                if not response:
                    continue
            else:
                response = server.handle(request)
                if response is None:
                    continue
        try:
            serialized = dump_json(response).encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            serialized = dump_json(rpc_error(None, -32603, "Could not encode response")).encode("utf-8")
        if framed:
            output.write(f"Content-Length: {len(serialized)}\r\n\r\n".encode("ascii") + serialized)
        else:
            output.write(serialized + b"\n")
        output.flush()
        if framed and payload is None:
            # The next message boundary is unknown after a failed frame.
            return


def main(argv=None) -> int:
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            super().error(Redactor().text(message))

    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--workspace-root", type=Path, action="append", default=[],
                        help="Allowed workspace directory. Repeat to allow additional roots.")
    parser.add_argument("--repo-root", type=Path, default=os.environ.get("SOUNDINGROOM_ROOT") or PACKAGE_ROOT,
                        help="SoundingRoom plugin directory. Defaults to SOUNDINGROOM_ROOT or the checkout.")
    parser.add_argument("--allow-network-llm", action="store_true", help="Opt in to the isolated API worker tool.")
    parser.add_argument("--list-tools", action="store_true", help="Print the available tools and exit.")
    parser.add_argument("--version", action="store_true", help="Print the server version and exit.")
    args = parser.parse_args(argv)
    if args.version:
        print(f"{SERVER_NAME} {VERSION}")
        return 0
    try:
        repo, *roots = [directory.expanduser().resolve() for directory in [args.repo_root, *args.workspace_root]]
        if not (repo / "skills").is_dir():
            raise InvalidParams("--repo-root must contain a skills/ directory.")
        if not all(root.is_dir() for root in roots):
            raise InvalidParams("Each --workspace-root must be an existing directory.")
        server = Server(repo, roots, args.allow_network_llm)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    if args.list_tools:
        print(dump_json(server.catalog()))
        return 0
    if not roots:
        print("Warning: MCP has no workspace root. Pass --workspace-root to confine tool file access.",
              file=sys.stderr)
    try:
        serve(server, sys.stdin.buffer, sys.stdout.buffer)
    except BrokenPipeError:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
