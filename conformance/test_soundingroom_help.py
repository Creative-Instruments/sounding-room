from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "soundingroom-help"
SKILL_MD = SKILL_DIR / "SKILL.md"
README_MD = SKILL_DIR / "README.md"
RECIPES_MD = SKILL_DIR / "references" / "recipes.md"
TROUBLESHOOTING_MD = SKILL_DIR / "references" / "troubleshooting.md"

PLUGIN_SKILLS = (
    "audience-data-lab",
    "audience-panel-builder",
    "ask-the-panel",
    "content-simulator",
    "crisis-simulator",
    "focus-group-moderator",
    "soundingroom-mode",
    "soundingroom-help",
    "audience-ad-testing-lab",
    "real-world-outcome-data-prep",
)

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
H2_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


def parse_frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip().strip('"').strip("'")
    return fields


def github_slug(value: str) -> str:
    value = re.sub(r"[`*_~]", "", value.strip().lower())
    value = re.sub(r"[^\w\- ]", "", value)
    return re.sub(r"\s+", "-", value)


def skill_markdown_files() -> list[Path]:
    return sorted(SKILL_DIR.rglob("*.md"))


class SoundingRoomHelpSkillTests(unittest.TestCase):
    def test_required_files_exist(self) -> None:
        for path in (SKILL_MD, README_MD, RECIPES_MD, TROUBLESHOOTING_MD):
            self.assertTrue(
                path.is_file(),
                f"Missing required file: {path.relative_to(ROOT)}",
            )

    def test_skill_frontmatter_and_conciseness(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(
            len(lines),
            120,
            f"SKILL.md should stay concise (<= 120 lines), got {len(lines)}",
        )

        fm = parse_frontmatter(text)
        self.assertEqual(fm.get("name"), "soundingroom-help")
        self.assertEqual(fm.get("version"), "1.0.0")
        self.assertEqual(fm.get("license"), "Apache-2.0")

        description = fm.get("description", "").lower()
        self.assertTrue(description, "SKILL.md frontmatter description must be non-empty")
        for trigger in (
            "how do i use soundingroom",
            "/soundingroom-help",
            "which soundingroom skill",
            "apify",
            "last30days",
            "concordia",
            "html",
        ):
            self.assertIn(trigger, description)

    def test_all_relative_markdown_links_resolve(self) -> None:
        failures: list[str] = []
        for md_file in skill_markdown_files():
            text = md_file.read_text(encoding="utf-8")
            for raw_target in LINK_RE.findall(text):
                target = raw_target.strip().split(maxsplit=1)[0]
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                if target.startswith("#"):
                    destination = md_file
                    anchor = target[1:]
                else:
                    path_part, _, anchor = target.partition("#")
                    destination = (md_file.parent / unquote(path_part)).resolve()

                if not destination.exists():
                    failures.append(
                        f"{md_file.relative_to(ROOT)} -> {target} (missing target)"
                    )
                    continue
                if anchor and destination.is_file() and destination.suffix == ".md":
                    headings = {
                        github_slug(h)
                        for h in HEADING_RE.findall(
                            destination.read_text(encoding="utf-8")
                        )
                    }
                    if unquote(anchor).lower() not in headings:
                        failures.append(
                            f"{md_file.relative_to(ROOT)} -> {target} (missing anchor)"
                        )
        self.assertEqual([], failures)

    def test_all_ten_skills_are_routed_and_exist(self) -> None:
        skill_text = SKILL_MD.read_text(encoding="utf-8")
        readme_text = README_MD.read_text(encoding="utf-8")

        for sibling in PLUGIN_SKILLS:
            sibling_dir = ROOT / "skills" / sibling
            self.assertTrue(
                sibling_dir.is_dir() and (sibling_dir / "SKILL.md").is_file(),
                f"Expected sibling skill directory and SKILL.md for {sibling}",
            )
            self.assertIn(
                f"`{sibling}`",
                skill_text,
                f"SKILL.md must route to sibling skill {sibling}",
            )
            self.assertIn(
                f"`{sibling}`",
                readme_text,
                f"README.md must list sibling skill {sibling}",
            )

    def test_skill_md_response_contract_and_progressive_disclosure(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        lower = text.lower()
        for required in (
            "references/recipes.md",
            "references/troubleshooting.md",
            "pulse",
            "quick",
            "standard",
            "large",
            "custom",
            "offline html",
            "simulated audience panels",
            "copy-pasteable starter prompt",
        ):
            self.assertIn(required, lower)

    def test_recipes_cover_all_eight_end_to_end_workflows(self) -> None:
        text = RECIPES_MD.read_text(encoding="utf-8")
        lower = text.lower()
        h2_headings = H2_RE.findall(text)
        self.assertEqual(
            len(h2_headings),
            8,
            f"Expected 8 recipes in references/recipes.md, found {len(h2_headings)}: {h2_headings}",
        )
        for topic in (
            "content-simulator",
            "pitch_and_pricing",
            "audience-panel-builder",
            "ask-the-panel",
            "1-on-1",
            "crisis-simulator",
            "codex-subscription",
            "claude-subscription",
            "ollama",
            "audience-ad-testing-lab",
            "attention heatmap",
            "audience-data-lab",
            "real-world-outcome-data-prep",
            "what-if",
            "public ripple",
            "focus-group-moderator",
            "blind roundtable",
            "manual 1-on-1",
            "100",
        ):
            self.assertIn(topic, lower, f"references/recipes.md missing topic: {topic}")

    def test_troubleshooting_covers_required_topics(self) -> None:
        text = TROUBLESHOOTING_MD.read_text(encoding="utf-8")
        lower = text.lower()
        for topic in (
            "pulse",
            "quick",
            "standard",
            "large",
            "custom",
            "100",
            "saved-audience-panel.json",
            "audience-panel-package",
            "apify",
            "last30days",
            "--json-profile=raw",
            "concordia",
            "codex-subscription",
            "claude-subscription",
            "gemini",
            "openai",
            "anthropic",
            "ollama",
            "pytorch",
            "--plan-only",
            "--dry-run",
            "offline",
            "pdf",
            "audience-data-lab",
            "small-cell suppression",
            "prepare_transcript_voicebank.py",
            "rake_consumer_panel.py",
            "--ssr-mode",
            "--sampling-mode verbalized",
        ):
            self.assertIn(
                topic,
                lower,
                f"references/troubleshooting.md missing topic: {topic}",
            )

    def test_no_placeholder_or_private_strings(self) -> None:
        forbidden = (
            "todo",
            "tbd",
            "fixme",
            "lorem ipsum",
            "coming soon",
            "super" + "powers",
        )
        for md_file in skill_markdown_files():
            lower = md_file.read_text(encoding="utf-8").lower()
            for token in forbidden:
                self.assertNotIn(
                    token,
                    lower,
                    f"Forbidden placeholder/private string {token!r} in {md_file.relative_to(ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
