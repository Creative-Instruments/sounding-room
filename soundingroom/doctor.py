"""Check core assets and optional local capabilities without contacting services."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from soundingroom.registry import SKILLS, plugin_root, registered_scripts

API_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "APIFY_TOKEN")
MODULES = {
    "sum": ("torch",),
    "duckdb": ("duckdb",),
    "ssr": ("sentence_transformers", "numpy"),
    "concordia": ("concordia",),
    "excel": ("openpyxl",),
}
DEFAULT_SUM_DIR = Path("~/.soundingroom/SUM")
SUM_CHECKPOINT = Path("net/pre_trained_weights/sum_model.pth")

# Use a subprocess so imports can't print to the CLI, intercept its exit, or
# change its environment. Each probe reports whether the import actually works.
_PROBE = """
import contextlib
import importlib
import json
import os
import sys

available = {}
with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    for module in sys.argv[1:]:
        try:
            importlib.import_module(module)
        except (Exception, SystemExit):
            available[module] = False
        else:
            available[module] = True
print(json.dumps(available))
"""


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _probe_group(python: Path, modules: tuple[str, ...], *, timeout: int) -> dict[str, bool]:
    try:
        result = subprocess.run(
            [str(python), "-I", "-c", _PROBE, *modules],
            env={key: value for key, value in os.environ.items() if key not in API_KEYS},
            capture_output=True, text=True, shell=False, check=True, timeout=timeout,
        )
        available = json.loads(result.stdout.splitlines()[-1])
        return available if isinstance(available, dict) else {}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {}


def _probe_modules(python: Path) -> dict[str, bool]:
    # sentence_transformers also imports torch, so isolate both from the lighter capabilities.
    lightweight = tuple(module for group in ("duckdb", "concordia", "excel") for module in MODULES[group])
    return (
        _probe_group(python, lightweight, timeout=30)
        | _probe_group(python, MODULES["ssr"], timeout=60)
        | _probe_group(python, MODULES["sum"], timeout=60)
    )


def diagnose(*, venv: Path | None = None, sum_repo: Path | None = None) -> dict[str, object]:
    python_ready = sys.version_info >= (3, 11)
    try:
        root = plugin_root()
    except (OSError, RuntimeError, ValueError):
        root = None
    missing = []
    for skill in SKILLS:
        filename = Path("skills", skill.slug, "SKILL.md")
        if root is None or not (root / filename).is_file():
            missing.append(filename.as_posix())
    missing.extend(script.as_posix() for script in registered_scripts() if root is None or not (root / script).is_file())
    agent = "agents/soundingroom-agent.md"
    if root is None or not (root / agent).is_file():
        missing.append(agent)

    if venv is not None:
        venv = venv.expanduser().resolve()
    python = venv_python(venv) if venv is not None else Path(sys.executable)
    available = _probe_modules(python) if venv is None or (venv / "pyvenv.cfg").is_file() else {}
    if sum_repo is None:
        sum_repo = Path(os.environ.get("SOUNDINGROOM_SUM_REPO") or os.environ.get("SUM_REPO") or DEFAULT_SUM_DIR)
    sum_repo = sum_repo.expanduser().resolve()
    repo_present = sum_repo.is_dir()
    inference_present = (sum_repo / "inference.py").is_file()
    extras = {}
    for name, modules in MODULES.items():
        imports = {module: available.get(module, False) is True for module in modules}
        installed = all(imports.values()) and (name != "sum" or inference_present)
        extras[name] = {
            "installed": installed,
            "status": "available" if installed else "optional / not installed",
            "imports": imports,
            "setup": f"soundingroom setup --with {name}",
        }
    extras["sum"].update({
        "repo_present": repo_present,
        "inference_present": inference_present,
        "checkpoint_present": (sum_repo / SUM_CHECKPOINT).is_file(),
    })
    return {
        "ready": python_ready and not missing,
        "python": {
            "version": ".".join(map(str, sys.version_info[:3])),
            "minimum": "3.11",
            "supported": python_ready,
        },
        "core": {"root": str(root) if root else None, "missing": missing},
        "optional": extras,
        "clis": {command: shutil.which(command) is not None for command in ("claude", "codex", "gemini")},
        "api_keys": {key: {"configured": bool(os.environ.get(key, "").strip())} for key in API_KEYS},
    }


def format_report(report: dict[str, object]) -> str:
    python = report["python"]
    output = [
        f"SoundingRoom core {'ready' if report['ready'] else 'incomplete'}",
        f"Python {python['version']} (requires {python['minimum']} or newer)",
    ]
    output.extend(f"Missing {item}" for item in report["core"]["missing"])
    for name, module in report["optional"].items():
        detail = module["status"] if module["installed"] else f"{module['status']}. Run {module['setup']}"
        output.append(f"{name:<10} {detail}")
    if report["optional"]["sum"]["installed"] and not report["optional"]["sum"]["checkpoint_present"]:
        output.append("SUM local checkpoint missing. See the upstream weights instructions or use --from-pretrained.")
    output.extend(f"{name:<10} {'on PATH' if exists else 'optional / not found'}" for name, exists in report["clis"].items())
    output.extend(f"{key} {'configured' if state['configured'] else 'not configured'}"
                  for key, state in report["api_keys"].items())
    return "\n".join(output)
