"""The public CLI routes and their corresponding plugin scripts."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class Command:
    filename: str
    args: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skill:
    slug: str
    group: str | None
    commands: Mapping[str, Command]

    def script(self, action: str) -> Path:
        return Path("skills", self.slug, "scripts", self.commands[action].filename)


def _skill(slug: str, group: str | None = None, **scripts: str | Command) -> Skill:
    return Skill(slug, group, MappingProxyType({
        action.replace("_", "-"): Command(script) if isinstance(script, str) else script
        for action, script in scripts.items()
    }))


SKILLS = (
    _skill(
        "soundingroom-mode", "mode",
        session="soundingroom_session.py",
        doctor=Command("soundingroom_session.py", ("doctor",)),
        init=Command("soundingroom_session.py", ("init",)),
        gate=Command("soundingroom_session.py", ("gate",)),
        handoff=Command("soundingroom_session.py", ("handoff",)),
        status=Command("soundingroom_session.py", ("status",)),
        verify=Command("soundingroom_session.py", ("verify",)),
    ),
    _skill(
        "audience-panel-builder", "panel",
        voicebank_scrub="prepare_transcript_voicebank.py",
        rake_consumer="rake_consumer_panel.py",
        render="render-panel-review.py",
        render_research="render-research-report.py",
        render_validation="render-panel-validation-report.py",
        render_experimental="render-experimental-persona-behavior-report.py",
        audit="validate-panel-construction-audit.py",
    ),
    _skill(
        "audience-data-lab", "data",
        profile="profile-authorized-audience.py",
        transform="transform-authorized-audience.py",
        prepare="prepare-private-evidence.py",
        validate="validate-private-evidence.py",
        approve="approve-private-evidence.py",
    ),
    _skill(
        "ask-the-panel", "ask",
        plan="plan_roundtable.py",
        aggregate="aggregate_roundtable.py",
        render="render_roundtable_html.py",
    ),
    _skill(
        "focus-group-moderator", "focus-group",
        plan="plan_focus_group.py",
        packet=Command("plan_focus_group.py", ("packet",)),
        aggregate="aggregate_focus_group.py",
        render="render_focus_group_html.py",
    ),
    _skill(
        "content-simulator", "simulate",
        plan="plan_simulation.py",
        saliency="run_content_saliency.py",
        ssr="ssr_scorer.py",
        aggregate="aggregate_simulation.py",
        render="render_simulation_html.py",
    ),
    _skill(
        "crisis-simulator", "crisis",
        plan=Command("crisis_game_master.py", ("init",)),
        packets=Command("crisis_game_master.py", ("stage-packets",)),
        ingest=Command("crisis_game_master.py", ("ingest",)),
        concordia="run_concordia_crisis.py",
        aggregate=Command("crisis_game_master.py", ("aggregate",)),
        render="render_crisis_report.py",
    ),
    _skill(
        "audience-ad-testing-lab", "ads",
        plan="plan-large-library.py",
        jobs="prepare-panel-jobs.py",
        saliency="run-sum-saliency.py",
        aggregate="aggregate-screening.py",
        render="render-dashboard.py",
        validate="validate-panel-run.py",
        validate_dashboard="validate-dashboard.py",
    ),
    _skill(
        "real-world-outcome-data-prep", "outcomes",
        prepare="prepare-outcome-study.py",
        validate="validate-outcome-study.py",
        import_results="import-outcome-results.py",
        recover="recover-outcome-study.py",
    ),
    _skill("soundingroom-help"),
)
GROUPS = MappingProxyType({skill.group: skill for skill in SKILLS if skill.group is not None})


def registered_scripts() -> tuple[Path, ...]:
    return tuple(dict.fromkeys(skill.script(action) for skill in SKILLS for action in skill.commands))


def plugin_root() -> Path:
    """Locate source assets adjacent to the package or at an explicit override."""
    override = os.environ.get("SOUNDINGROOM_ROOT")
    root = Path(override).expanduser().resolve() if override else Path(__file__).resolve().parents[1]
    if not (root / "skills").is_dir():
        raise ValueError("SoundingRoom assets were not found. Set SOUNDINGROOM_ROOT to a directory with skills/.")
    return root


def _frontmatter(path: Path) -> dict[str, str]:
    """Read scalar metadata in the shipped SKILL.md format without a YAML dependency."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"Missing frontmatter in {path.parent.name}/SKILL.md.")
    values = {}
    for line in lines[1:lines.index("---", 1)]:
        key, _, value = line.partition(":")
        if key in {"name", "description"}:
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = json.loads(value)
            elif value.startswith("'") and value.endswith("'"):
                value = value[1:-1].replace("''", "'")
            if value:
                values[key] = value
    if values.keys() != {"name", "description"}:
        raise ValueError(f"Missing name or description in {path.parent.name}/SKILL.md.")
    return values


def list_skills(root: Path) -> list[dict[str, object]]:
    return [
        {
            "slug": skill.slug,
            **_frontmatter(root / "skills" / skill.slug / "SKILL.md"),
            "group": skill.group,
            "subcommands": {action: skill.script(action).as_posix() for action in skill.commands},
        }
        for skill in SKILLS
    ]
