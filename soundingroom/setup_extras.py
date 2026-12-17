"""Plan and install explicitly selected power modules in a separate environment."""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

from soundingroom.doctor import API_KEYS, DEFAULT_SUM_DIR, SUM_CHECKPOINT, diagnose, format_report, venv_python
from soundingroom.registry import plugin_root

DEFAULT_VENV = Path("~/.soundingroom/venv")
SUM_REPOSITORY = "https://github.com/Arhosseini77/SUM"
SUM_COMMIT = "03b6eb88f35a71e9106e895014bdd8ff526d947e"
REQUIREMENTS = {
    "sum": ("torch", "torchvision", "Pillow"),
    "ssr": ("numpy>=1.26", "sentence-transformers>=3.0"),
    "duckdb": ("duckdb>=1.1",),
    "concordia": ("gdm-concordia>=2.4,<3.0",),
    "excel": ("openpyxl>=3.1",),
}
DOWNLOAD_NOTES = {
    "sum": "PyTorch can require several GB. SUM inference also needs upstream dependencies and model weights.",
    "ssr": "The embedding stack can require several GB. Model weights may download on first use.",
    "duckdb": "Installs the query engine. Download any persona Parquet data separately.",
    "concordia": "Installs the simulation framework and its dependencies.",
    "excel": "Installs the Excel workbook reader and its dependencies.",
}
_PREFIX_PROBE = "import sys; print(sys.prefix) if sys.prefix != sys.base_prefix else sys.exit(1)"


def select_modules(values: list[str]) -> list[str]:
    requested = {name.strip() for value in values for name in value.split(",")}
    if not requested or requested - (REQUIREMENTS.keys() | {"all"}):
        raise ValueError("Choose optional modules from sum, ssr, duckdb, concordia, excel, and all.")
    return [name for name in REQUIREMENTS if "all" in requested or name in requested]


def _venv_check(venv: Path, *, concordia: bool) -> list[str]:
    probe = _PREFIX_PROBE
    if concordia:
        probe += "; sys.exit(3) if sys.version_info < (3, 12) else None"
    return [str(venv_python(venv)), "-I", "-c", probe]


def _verify_venv(venv: Path, command: list[str], env: dict[str, str]) -> None:
    if not (venv / "pyvenv.cfg").is_file() or not venv_python(venv).is_file():
        raise ValueError("The target must contain a working Python virtual environment.")
    result = subprocess.run(command, capture_output=True, text=True, shell=False, env=env, timeout=30)
    if result.returncode == 3:
        raise ValueError("Concordia requires Python 3.12 or newer in the selected virtual environment.")
    if result.returncode or Path(result.stdout.strip()).resolve() != venv:
        raise ValueError("The target interpreter does not run inside the selected virtual environment.")


def _paths(venv: Path, sum_dir: Path, use_sum: bool) -> tuple[Path, Path]:
    venv = venv.expanduser().resolve()
    sum_dir = sum_dir.expanduser().resolve()
    try:
        root = plugin_root()
    except ValueError:
        root = None
    if root and (root.is_relative_to(venv) or venv.is_relative_to(root)):
        raise ValueError("Choose --venv outside the SoundingRoom plugin tree.")
    if use_sum:
        if root and (root.is_relative_to(sum_dir) or sum_dir.is_relative_to(root)):
            raise ValueError("Choose --sum-dir outside the SoundingRoom plugin tree.")
        if venv.is_relative_to(sum_dir) or sum_dir.is_relative_to(venv):
            raise ValueError("The virtual environment and SUM checkout must be separate directories.")
    return venv, sum_dir


def plan_setup(values: list[str], *, venv: Path, sum_dir: Path) -> dict[str, object]:
    modules = select_modules(values)
    use_sum = "sum" in modules
    use_concordia = "concordia" in modules
    venv, sum_dir = _paths(venv, sum_dir, use_sum)
    commands = []
    if venv.exists():
        if not venv.is_dir() or not (venv / "pyvenv.cfg").is_file() or not venv_python(venv).is_file():
            raise ValueError("The selected --venv already exists and is not a Python virtual environment.")
    else:
        if use_concordia and sys.version_info < (3, 12):
            raise ValueError("Use Python 3.12 or newer to create a Concordia virtual environment.")
        commands.append([sys.executable, "-I", "-m", "venv", str(venv)])
    commands.append(_venv_check(venv, concordia=use_concordia))
    if use_sum:
        if sum_dir.exists():
            if not (sum_dir / "inference.py").is_file():
                raise ValueError("The selected --sum-dir exists but has no SUM inference.py.")
        else:
            commands.append(["git", "clone", "--", SUM_REPOSITORY, str(sum_dir)])
            commands.append(["git", "-C", str(sum_dir), "checkout", "--detach", SUM_COMMIT])
    packages = [requirement for name in modules for requirement in REQUIREMENTS[name]]
    python = str(venv_python(venv))
    commands.append([python, "-I", "-m", "pip", "--isolated", "install", *packages])
    doctor_args = [sys.executable, "-m", "soundingroom", "doctor", "--json", "--venv", str(venv)]
    if use_sum:
        doctor_args.extend(["--sum-repo", str(sum_dir)])
    plan = {
        "modules": modules,
        "venv": str(venv),
        "sum_dir": str(sum_dir) if use_sum else None,
        "commands": commands,
        "verification_command": doctor_args,
        "notes": [DOWNLOAD_NOTES[name] for name in modules],
        "invocation": [python, "-m", "soundingroom"],
    }
    if use_sum:
        plan["sum_inference_args"] = ["--sum-repo", str(sum_dir)]
        plan["notes"].append(
            f"Follow the platform-specific inference dependency instructions at {SUM_REPOSITORY}. "
            f"Download the checkpoint to {sum_dir / SUM_CHECKPOINT}, "
            "or use --from-pretrained safe-models/SUM when running saliency. Setup does not download weights."
        )
    return plan


def setup(
    values: list[str], *, venv: Path = DEFAULT_VENV, sum_dir: Path = DEFAULT_SUM_DIR, dry_run: bool = False,
) -> dict[str, object]:
    plan = plan_setup(values, venv=venv, sum_dir=sum_dir)
    if dry_run:
        return {**plan, "dry_run": True}

    target = Path(plan["venv"])
    checkout = Path(plan["sum_dir"]) if plan["sum_dir"] is not None else None
    venv_check = _venv_check(target, concordia="concordia" in plan["modules"])
    env = {key: value for key, value in os.environ.items()
           if key not in API_KEYS and not key.startswith("PIP_")}
    env["PIP_CONFIG_FILE"] = os.devnull
    for command in plan["commands"]:
        if command == venv_check:
            _verify_venv(target, command, env)
            continue
        if command[:3] == ["git", "clone", "--"]:
            checkout.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=checkout.parent, prefix=f".{checkout.name}-") as staging:
                staged = Path(staging) / "checkout"
                result = subprocess.run([*command[:-1], str(staged)], shell=False, env=env,
                                        capture_output=True, check=False)
                if result.returncode:
                    raise ValueError(f"Git clone failed with exit code {result.returncode}.")
                pin = subprocess.run(
                    ["git", "-C", str(staged), "checkout", "--detach", SUM_COMMIT],
                    shell=False, env=env, capture_output=True, check=False,
                )
                if pin.returncode:
                    raise ValueError(f"Git checkout failed with exit code {pin.returncode}.")
                if not (staged / "inference.py").is_file():
                    raise ValueError("The cloned SUM checkout has no inference.py.")
                if checkout.exists() or checkout.is_symlink():
                    raise ValueError("The SUM checkout destination appeared during setup. Retry with an existing checkout.")
                staged.rename(checkout)
            continue
        if command[:2] == ["git", "-C"]:
            continue
        result = subprocess.run(command, shell=False, env=env, capture_output=True, check=False)
        if result.returncode:
            raise ValueError(f"Virtual environment setup or pip install failed with exit code {result.returncode}.")

    health = diagnose(venv=target, sum_repo=checkout)
    ready = health["ready"] and all(health["optional"][name]["installed"] for name in plan["modules"])
    return {**plan, "dry_run": False, "ready": ready, "doctor": health}


def format_setup(report: dict[str, object]) -> str:
    lines = [f"{'Setup plan' if report['dry_run'] else 'Setup'} for {', '.join(report['modules'])}"]
    lines.extend(shlex.join(command) for command in report["commands"])
    lines.append(shlex.join(report["verification_command"]))
    lines.extend(report["notes"])
    lines.append(f"From a SoundingRoom checkout, run {shlex.join(report['invocation'])} <command>.")
    if args := report.get("sum_inference_args"):
        lines.append(f"For saliency, pass {shlex.join(args)}.")
    if not report["dry_run"]:
        lines.append("Selected modules verified." if report["ready"] else "One or more verification checks failed.")
        lines.append(format_report(report["doctor"]))
    return "\n".join(lines)
