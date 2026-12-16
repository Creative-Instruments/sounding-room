from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "soundingroom-mode"
SCRIPT = SKILL / "scripts" / "soundingroom_session.py"
AGENT = ROOT / "agents" / "soundingroom-agent.md"
PLAYBOOKS = {
    "messaging-sprint", "content-experiment", "crm-to-panel", "crisis-war-room",
    "paid-ad-screening", "rewrite-retest", "moderated-focus-group", "session-pickup",
}
WORKING_SKILLS = {
    "ask-the-panel", "audience-ad-testing-lab", "audience-data-lab",
    "audience-panel-builder", "content-simulator", "crisis-simulator",
    "focus-group-moderator", "real-world-outcome-data-prep",
}
HTML = '<!doctype html><html><body><a href="https://example.test/source">Source</a><p>HarborOps</p></body></html>'
GOAL = "Pressure-test a HarborOps launch message"
PANEL = {
    "schema_version": "saved-audience-panel-v3",
    "governance": {"privacy_confirmation": {"confirmed": True}},
    "panel_id": "harborops-test",
}


def frontmatter(path):
    match = re.match(r"\A---\n(.+?)\n---\n", path.read_text(), re.DOTALL)
    if not match:
        return {}
    return dict((key, value.strip()) for key, value in
                (line.split(":", 1) for line in match[1].splitlines()))


def slug(heading):
    return re.sub(r"\s+", "-", re.sub(r"[^\w\- ]", "", heading.lower().strip()))


class SoundingRoomModeDocsTests(unittest.TestCase):
    def markdown(self):
        return [AGENT, *sorted(SKILL.rglob("*.md"))]

    def test_manifest_discovers_delegate_and_required_docs(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual("sounding-room", manifest["name"])
        self.assertTrue(AGENT.is_file())
        self.assertEqual(PLAYBOOKS, {path.stem for path in (SKILL / "playbooks").glob("*.md")})
        self.assertTrue((SKILL / "references" / "playbooks.md").is_file())
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_frontmatter(self):
        names = {AGENT: "soundingroom-agent", SKILL / "SKILL.md": "soundingroom-mode",
                 SKILL / "worker.md": "soundingroom-worker"}
        names.update({SKILL / "playbooks" / f"{name}.md": name for name in PLAYBOOKS})
        for path, name in names.items():
            with self.subTest(path=path):
                fields = frontmatter(path)
                self.assertEqual(name, fields.get("name"))
                self.assertGreater(len(fields.get("description", "")), 40)
        fields = frontmatter(SKILL / "SKILL.md")
        self.assertEqual("Apache-2.0", fields["license"])
        self.assertRegex(fields["version"], r"^\d+\.\d+\.\d+$")

    def test_all_relative_links_and_sibling_script_references(self):
        for document in self.markdown():
            text = document.read_text()
            for link in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
                if link.startswith(("https://", "http://", "mailto:")):
                    continue
                location, _, anchor = link.partition("#")
                target = document.parent / unquote(location) if location else document
                with self.subTest(document=document.name, link=link):
                    self.assertTrue(target.exists(), target)
                    if anchor and target.suffix == ".md":
                        headings = re.findall(r"^#{1,6}\s+(.+)$", target.read_text(), re.MULTILINE)
                        self.assertIn(unquote(anchor), {slug(heading) for heading in headings})
        playbooks = self.playbook_text()
        for name in WORKING_SKILLS:
            self.assertRegex(playbooks, rf"\.\./\.\./{name}/scripts/[\w-]+\.py")
        for folder, script in re.findall(
            r'\$(ASK|CONTENT|CRISIS|FOCUS|BUILDER|AD|OUTCOME)/scripts/([\w-]+\.py)', playbooks
        ):
            sibling = {
                "ASK": "ask-the-panel", "CONTENT": "content-simulator", "CRISIS": "crisis-simulator",
                "FOCUS": "focus-group-moderator",
                "BUILDER": "audience-panel-builder", "AD": "audience-ad-testing-lab",
                "OUTCOME": "real-world-outcome-data-prep",
            }[folder]
            self.assertTrue((ROOT / "skills" / sibling / "scripts" / script).is_file(), script)

    def playbook_text(self):
        return "\n".join(path.read_text() for path in (SKILL / "playbooks").glob("*.md"))

    def test_playbooks_route_to_session_contract(self):
        skill = (SKILL / "SKILL.md").read_text()
        index = (SKILL / "references" / "playbooks.md").read_text()
        for playbook in PLAYBOOKS:
            with self.subTest(playbook=playbook):
                self.assertIn(f"playbooks/{playbook}.md", skill)
                self.assertIn(f"playbooks/{playbook}.md", index)
                text = (SKILL / "playbooks" / f"{playbook}.md").read_text()
                self.assertIn("../scripts/soundingroom_session.py", text)
                self.assertIn("../../", text)
                for command in ("init", "gate", "handoff", "verify"):
                    self.assertIn(f"sr {command}", text)
                self.assertIn("- [ ]", text)
        pickup = (SKILL / "playbooks" / "session-pickup.md").read_text()
        self.assertIn("sr status", pickup)
        self.assertIn("Skip that command on pickup", pickup)

    def test_read_only_worker_and_privacy_contracts(self):
        skill = (SKILL / "SKILL.md").read_text()
        contract = (SKILL / "worker.md").read_text()
        delegate = AGENT.read_text()
        self.assertIn("[SoundingRoom Help](../soundingroom-help/SKILL.md)", skill)
        self.assertTrue(80 <= len(skill.splitlines()) <= 110)
        self.assertTrue(25 <= len(contract.splitlines()) <= 40)
        for text in (skill, contract, delegate):
            self.assertIn("Read <path>/worker.md before anything else.", text)
            self.assertIn("heatmaps", text)
        for requirement in ("audience-data-lab", "deterministic Python aggregator", "handoff"):
            self.assertIn(requirement, contract)
        for text in (skill, contract):
            self.assertEqual(1, text.count("Reminder: this is a simulated audience panel."))
        for preset in ("pulse", "quick", "standard", "large", "custom"):
            self.assertIn(f"`{preset}`", skill)

    def test_testing_playbooks_resolve_a_saved_panel_first_by_default(self):
        skill = (SKILL / "SKILL.md").read_text()
        self.assertLess(skill.index("## Step 1: Load or build a saved panel"),
                        skill.index("## Pick one playbook"))
        for document in (
            SKILL / "SKILL.md",
            *(SKILL / "playbooks" / f"{name}.md" for name in (
                "messaging-sprint", "content-experiment", "crisis-war-room",
                "paid-ad-screening", "moderated-focus-group",
            )),
        ):
            with self.subTest(document=document.name):
                text = document.read_text()
                if document.parent.name == "playbooks":
                    first_step = text.split("- [ ] ", 1)[1]
                    self.assertTrue(first_step.startswith("**Step 1: Check for an existing saved panel.**"))
                    self.assertLess(text.index("audience-panel-builder"), text.index("sr init"))
                for term in (
                    'sr doctor --search-dir "$WORKSPACE"', "`--panel", "audience-panel-builder",
                    "approval gate", "provisional, ungrounded scratchpad audience",
                ):
                    self.assertIn(term, text)
                self.assertRegex(text, r"explicitly asks to skip\s+research")

    def test_no_placeholders_in_orchestrator_docs(self):
        for path in self.markdown():
            with self.subTest(path=path):
                self.assertNotRegex(path.read_text(), r"(?i)\b(?:TODO|TBD|FIXME|XXX|PLACEHOLDER)\b|lorem ipsum")


class SoundingRoomSessionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name).resolve()
        self.run_dir = self.workspace / "HarborOps run"
        self.state_path = self.run_dir / "session-state.json"

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, SCRIPT, *map(str, args)], capture_output=True, text=True,
            cwd=self.workspace, timeout=15, check=False,
        )

    def command(self, verb, *args, error=None):
        result = self.cli(verb, "--json", "--run-dir", self.run_dir, *args)
        self.assertEqual("", result.stderr)
        self.assertTrue(result.stdout, result.stderr)
        data = json.loads(result.stdout)
        if error is None:
            self.assertEqual(0, result.returncode, data)
        else:
            self.assertNotEqual(0, result.returncode)
            self.assertIn(error, data["error"])
        return data

    def init(self, playbook="content-experiment", *args, error=None):
        return self.command("init", "--playbook", playbook, "--goal", GOAL, *args, error=error)

    def write(self, filename, text):
        path = self.run_dir / filename
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
        return path

    def handoff(self, stage, *items, validator=None, error=None):
        args = [arg for item in items for arg in ("--artifact", item)]
        if validator is not None:
            args += ["--validator-cmd", validator]
        return self.command("handoff", "--stage", stage, *args, error=error)

    def gate(self, gate_id, approve=True, error=None):
        return self.command("gate", "--gate-id", gate_id, "--approve" if approve else "--reject",
                            "--note", "Decision on the exact HarborOps plan", error=error)

    def content_ready(self):
        self.init()
        self.write("plan.json", '{"call_count": 2}')
        self.handoff("simulation-plan", "plan=plan.json")
        self.write("results.json", '{"simulated": true}')
        self.write("synthesis.json", '{"observations": []}')
        self.write("readout.html", HTML)

    def finish_content(self, **kwargs):
        return self.handoff("simulation", "results=results.json", "synthesis=synthesis.json",
                            "readout=readout.html", **kwargs)

    def test_doctor_discovers_run_panel_tools_and_sum(self):
        self.init("messaging-sprint")
        panel = self.write("nested/saved-audience-panel.json", json.dumps(PANEL))
        archive = panel.with_name("audience-panel-package-harborops.zip")
        archive.touch()
        sum_root = self.workspace / "sum"
        sum_root.mkdir()
        (sum_root / "inference.py").touch()
        with patch.dict("os.environ", {"SOUNDINGROOM_SUM_REPO": str(sum_root), "SUM_REPO": str(sum_root / "missing")}):
            result = self.cli("--json", "doctor", "--repo", ROOT, "--search-dir", self.workspace)
        self.assertEqual(0, result.returncode, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(str(ROOT), data["plugin_root"])
        self.assertEqual(WORKING_SKILLS | {"soundingroom-help", "soundingroom-mode"}, set(data["skills"]))
        self.assertTrue(all(data["skills"].values()))
        self.assertEqual({str(panel), str(archive)}, set(data["saved_panels"]))
        self.assertEqual([str(self.state_path)], data["run_states"])
        self.assertEqual({"claude", "codex", "gemini", "chrome"}, set(data["clis"]))
        self.assertTrue(data["sum_ready"])
        self.assertIn("gdm-concordia", data)
        self.assertRegex(data["python"], r"^3\.\d+")

    def test_doctor_fails_when_plugin_skills_are_missing(self):
        result = self.cli("doctor", "--repo", self.workspace, "--json")
        self.assertNotEqual(0, result.returncode)
        data = json.loads(result.stdout)
        self.assertFalse(data["ready"])
        self.assertIn("missing skills", data["errors"][0])

    def test_doctor_reports_unsupported_suite_python(self):
        spec = importlib.util.spec_from_file_location("soundingroom_session", SCRIPT)
        session = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(session)
        args = session.parser().parse_args(["doctor", "--search-dir", str(self.workspace)])
        with patch.object(session.sys, "version_info", (3, 9, 6)):
            result = session.doctor(args)
        self.assertFalse(result["ready"])
        self.assertTrue(all(result["skills"].values()))
        self.assertIn("Python 3.11 or later", result["errors"][0])

    def test_init_fresh_run_preserves_completed_workspace_files_and_rejects_overwrite(self):
        existing = self.write("simulation-request.json", "{}")
        data = self.init()
        self.assertEqual(GOAL, data["goal"])
        self.assertEqual("simulation-plan", data["next_stage"])
        self.assertEqual({}, data["verified_artifacts"])
        self.assertTrue(existing.is_file())
        original = self.state_path.read_bytes()
        self.init("messaging-sprint", error="run already exists")
        self.assertEqual(original, self.state_path.read_bytes())
        self.init("messaging-sprint", "--force", error="unrecognized arguments")

    def test_concurrent_init_has_only_one_winner(self):
        def attempt():
            return self.cli("init", "--run-dir", self.run_dir, "--playbook", "messaging-sprint",
                            "--goal", GOAL, "--json").returncode
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual([0, 1], sorted(pool.map(lambda _: attempt(), range(2))))
        self.assertEqual("plan", self.command("status")["next_stage"])

    def test_doctor_reports_unreadable_directories_and_continues(self):
        spec = importlib.util.spec_from_file_location("soundingroom_session", SCRIPT)
        session = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(session)
        args = session.parser().parse_args(["doctor", "--search-dir", str(self.run_dir)])
        self.run_dir.mkdir(exist_ok=True, parents=True)

        def walk(directory, *, onerror):
            onerror(PermissionError(13, "Permission denied", directory / "unreadable"))
            yield directory / "readable", [], [session.STATE_NAME]

        with patch.object(session.os, "walk", side_effect=walk):
            result = session.doctor(args)
        self.assertTrue(result["ready"])
        self.assertIn("unreadable", result["warnings"][0])
        self.assertEqual([str(self.run_dir.resolve() / "readable" / session.STATE_NAME)], result["run_states"])

    def test_panel_rejects_raw_tabular_and_renamed_person_level_json(self):
        for name in ("sample.csv", "sample.xlsx", "customers.json"):
            with self.subTest(name=name):
                raw = self.write(name, '[{"synthetic_example": "a person-level row"}]')
                self.init("content-experiment", "--panel", str(raw), error="audience-data-lab")
                self.assertFalse(self.state_path.exists())

    def test_panel_zip_checks_saved_schema_privacy_and_package_members(self):
        bad_panel = self.write("no-permission.json", '{"schema_version":"saved-audience-panel-v3"}')
        self.init("content-experiment", "--panel", str(bad_panel), error="privacy confirmation")
        archive = self.run_dir / "audience-panel-package-harborops.zip"
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("saved-audience-panel.json", json.dumps(PANEL))
            zipped.writestr("unexpected.xlsx", "fictional raw input")
        self.init("content-experiment", "--panel", str(archive), error="unsupported payload")
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("saved-audience-panel.json", json.dumps(PANEL))
        data = self.init("content-experiment", "--panel", str(archive))
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), data["panel"]["sha256"])
        archive.unlink()
        self.command("status", error="missing or empty artifact")

    def test_routes_include_required_gates_and_handoffs(self):
        cases = [
            ("messaging-sprint", (), ["plan", "roundtable", "follow-up"]),
            ("content-experiment", ("--build-panel",), ["research-plan", "package-proposal", "panel", "simulation"]),
            ("crm-to-panel", (), ["data-review", "aggregate-handoff", "panel", "simulation"]),
            ("crm-to-panel", ("--test", "ads"), ["data-review", "panel", "ad-plan", "finalists"]),
            ("crisis-war-room", (), ["crisis-plan", "crisis"]),
            ("moderated-focus-group", ("--build-panel",),
             ["research-plan", "panel", "focus-group-plan", "blind-baselines", "focus-group"]),
            ("paid-ad-screening", (), ["research-plan", "panel", "ad-plan", "finalists", "study-draft", "study-seal"]),
            ("rewrite-retest", (), ["baseline-plan", "baseline", "rewrite", "retest-plan", "retest"]),
        ]
        for index, (slug, args, expected) in enumerate(cases):
            with self.subTest(playbook=slug, args=args):
                self.run_dir = self.workspace / str(index)
                data = self.init(slug, *args)
                actual = [stage["id"] for stage in data["stages"]]
                self.assertEqual(expected, [name for name in actual if name in expected])
                self.assertTrue(data["pending_gates"])
                self.assertTrue(all(stage["expected_artifacts"] for stage in data["stages"]))

    def test_moderated_focus_group_gates_baselines_and_verifies_readout(self):
        from conformance.test_focus_group_moderator import aggregate, fictional_session, render

        plan, baselines, discussion, debrief = fictional_session()
        self.init("moderated-focus-group", "--preset", "custom")
        self.write("focus-group-plan.json", json.dumps(plan))
        self.write("round-0.json", json.dumps(baselines))
        self.handoff("focus-group-plan", "plan=focus-group-plan.json")
        self.handoff("blind-baselines", "baselines=round-0.json",
                     error="requires approved gate focus-group-plan")
        self.gate("focus-group-plan")
        self.handoff("blind-baselines", "baselines=round-0.json")
        summary = aggregate(plan, baselines, discussion, debrief=debrief)
        self.write("discussion.json", json.dumps(discussion))
        self.write("summary.json", json.dumps(summary))
        self.write("focus-group.html", render(summary))
        self.handoff("focus-group", "discussion=discussion.json", "summary=summary.json",
                     "readout=focus-group.html")
        verified = self.command("verify")
        self.assertTrue(verified["verified"])
        self.assertEqual(
            ["focus-group-plan", "blind-baselines", "focus-group"],
            verified["completed_stages"],
        )

    def test_gate_order_rejection_and_explicit_reapproval(self):
        self.init()
        self.gate("simulation-plan", error="ahead")
        self.handoff("simulation", "results=missing.json", error="expected next stage simulation-plan")
        self.write("plan.json", "{}")
        self.handoff("simulation-plan", "plan=plan.json")
        self.assertEqual("simulation-plan", self.command("status")["next_gate"])
        self.gate("simulation-plan", approve=False)
        self.finish_content(error="requires approved gate simulation-plan")
        data = self.gate("simulation-plan")
        history = data["gates"]["simulation-plan"]
        self.assertEqual([False, True], [item["approved"] for item in history])
        self.assertTrue(all(item["at"].endswith("+00:00") for item in history))
        self.assertIsNone(data["next_gate"])
        self.command("verify", error="run is incomplete")

    def test_handoff_rejects_missing_empty_invalid_json_and_wrong_type(self):
        self.init()
        original = self.state_path.read_bytes()
        self.handoff("simulation-plan", "spare=plan.json", error="missing artifact keys: plan")
        self.handoff("simulation-plan", "plan=missing.json", error="missing or empty artifact")
        for document in ("", "{broken", '{"count": NaN}', '{"count": 1, "count": 2}'):
            with self.subTest(document=document):
                self.write("plan.json", document)
                self.handoff("simulation-plan", "plan=plan.json", error="artifact")
        self.handoff("simulation-plan", "plan=raw.csv", error="wrong file type")
        self.handoff("simulation-plan", "plan=plan.json", "plan=copy.json", error="unique artifact")
        self.assertEqual(original, self.state_path.read_bytes())

    def test_handoff_rejects_external_html_resources_before_recording(self):
        self.content_ready()
        self.gate("simulation-plan")
        for resource in (
            '<script src="https://cdn.example.test/js"></script>',
            "<LINK rel='stylesheet' href='http://cdn.example.test/theme.css'>",
            '<img src="//cdn.example.test/icon.png">',
            '<img src="https://cdn.example.test/image.png" src="data:image/png,">',
            '<img src="data:image/png," src="https://cdn.example.test/image.png">',
            '<img srcset="data:image/png;base64,AAAA 1x, https://cdn.example.test/hi.png 2x">',
            '<link rel="modulepreload" href="//cdn.example.test/dependency.js">',
            '<style>@import "//cdn.example.test/theme.css";</style>',
            '<style>p { background: url("https://cdn.example.test/a.png"); }</style>',
            '<div style="background: url(//cdn.example.test/a.png)">Inline CSS</div>',
            '<meta http-equiv="refresh" content="1; url=https://cdn.example.test/">',
            '<iframe srcdoc="&lt;img src=&quot;//cdn.example.test/a.png&quot;&gt;"></iframe>',
            r'<img src="https:\\cdn.example.test/a.png">',
            '<svg><filter><feImage href="//cdn.example.test/a.png"></feImage></filter></svg>',
            '<script>fetch("https://cdn.example.test/api");</script>',
            '<script>new XMLHttpRequest();</script>',
            '<script>new WebSocket("wss://cdn.example.test/");</script>',
        ):
            with self.subTest(resource=resource):
                self.write("readout.html", f"<html><body>{resource}</body></html>")
                self.finish_content(error="offline HTML contains an external")
        self.write("readout.html", "a report with no HTML elements")
        self.finish_content(error="expected an HTML document")
        self.assertEqual(["simulation-plan"], self.command("status")["completed_stages"])

    def test_handoff_rejects_unrecognized_rosters_and_zip_members(self):
        self.init("rewrite-retest")
        self.write("plan.json", json.dumps({
            "schema_version": "crisis-world-v1", "preset": "pulse", "members": ["fictional"],
        }))
        self.write("roster.json", '{"customers":[{"example":"private"}]}')
        self.handoff("baseline-plan", "plan=plan.json", "roster=roster.json", error="synthetic profile roster")
        archive = self.write("packet.zip", "not a zip")
        self.handoff("baseline-plan", "plan=plan.json", "roster=packet.zip", error="File is not a zip file")
        for filename in ("crm_export.csv", "arbitrary.csv", "extra.xlsx", "raw.txt", "../README.txt"):
            with self.subTest(filename=filename), ZipFile(archive, "w") as zipped:
                zipped.writestr("saved-audience-panel.json", json.dumps(PANEL))
                zipped.writestr(filename, "fictional raw rows")
            self.handoff("baseline-plan", "plan=plan.json", "roster=packet.zip", error="unsupported payload")
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("saved-audience-panel.json", json.dumps(PANEL))
        data = self.handoff("baseline-plan", "plan=plan.json", "roster=packet.zip")
        self.assertIn("roster", data["verified_artifacts"]["baseline-plan"])

    def test_accepts_documented_inline_audiences_and_rejects_extra_fields(self):
        rosters = (
            {"type": "inline", "panel_name": "Warehouse buyers", "description": "Shift handoffs",
             "segments": [{"segment_id": "warehouse", "name": "Warehouse leads", "weight": 1,
                           "profiles": [{"profile_id": "lead", "role_context": "Owns shift handoffs"}]}]},
            {"description": "Warehouse buyers", "profiles": [
                {"name": "Shift lead", "segment": "Operations", "role": "Owns shift handoffs"},
                {"name": "Safety manager", "traits": {"proof_needs": ["See a complete export"]}},
            ]},
        )
        for index, roster in enumerate(rosters):
            with self.subTest(roster=roster):
                self.run_dir = self.workspace / f"inline-{index}"
                self.init("rewrite-retest")
                self.write("plan.json", json.dumps({
                    "schema_version": "crisis-world-v1", "preset": "pulse", "members": ["fictional"],
                }))
                profile = roster.get("profiles") or roster["segments"][0]["profiles"]
                profile[0]["customers"] = ["private"]
                self.write("roster.json", json.dumps(roster))
                self.handoff("baseline-plan", "plan=plan.json", "roster=roster.json", error="invalid synthetic profile")
                profile[0].pop("customers")
                self.write("roster.json", json.dumps(roster))
                data = self.handoff("baseline-plan", "plan=plan.json", "roster=roster.json")
                self.assertIn("roster", data["verified_artifacts"]["baseline-plan"])

    def test_rejects_unrecognized_panel_keys_and_extra_raw_artifacts(self):
        panel = self.write("panel.json", json.dumps({**PANEL, "customers": [{"example": "private"}]}))
        self.init("content-experiment", "--panel", str(panel), error="unknown top-level keys")
        self.init("content-experiment")
        self.write("plan.json", "{}")
        for ext in ("txt", "jsonl", "zip"):
            filename = f"private.{ext}"
            self.write(filename, '{"example":"private row"}')
            self.handoff("simulation-plan", "plan=plan.json", f"export={filename}",
                         error="unsupported extra artifact")
            self.handoff("simulation-plan", "plan=plan.json", f"saliency_index={filename}",
                         error="wrong file type")

    def test_offline_scan_allows_data_urls_and_canonical_links_and_reports_scope(self):
        self.content_ready()
        self.gate("simulation-plan")
        self.write("readout.html", """<html><head>
<link rel="canonical" href="https://example.test/">
<link rel="icon" href="data:image/svg+xml,http://example.test/">
<style>@font-face{src:url(data:font/woff2;base64,ABCD)}</style>
</head><body><audio src="data:audio/ogg;base64,ABCD"></audio>
<img srcset="data:image/png;base64,AAAA 1x, data:image/png;base64,BBBB 2x">
<script type="application/json">{"quote":"fetch() is a word here"}</script></body></html>""")
        self.finish_content()
        self.assertEqual("static offline resource scan", self.command("verify")["html_check"])

    def test_verifies_saved_playbook_stages_when_playbook_version_differs(self):
        self.content_ready()
        self.gate("simulation-plan")
        self.finish_content()
        state = json.loads(self.state_path.read_text())
        self.assertEqual(1, state["playbook_version"])
        state["playbook_version"] = 0
        state["stages"][-1]["expected_artifacts"].pop("synthesis")
        self.state_path.write_text(json.dumps(state))
        self.assertIn("saved stages", self.command("status")["warnings"][0])
        self.assertTrue(self.command("verify")["verified"])

    def test_handoff_runs_validator_without_shell_and_rejects_changed_bytes(self):
        self.content_ready()
        self.gate("simulation-plan")
        for source, expected in (
            ("raise SystemExit(5)", "validator exited 5"),
            ("from pathlib import Path; Path('results.json').write_text('{}')", "SHA-256 changed"),
        ):
            with self.subTest(expected=expected):
                validator = shlex.join([sys.executable, "-c", source])
                self.finish_content(validator=validator, error=expected)
                self.assertEqual("simulation", self.command("status")["next_stage"])
        validator = shlex.join([sys.executable, "-c", "import pathlib; assert pathlib.Path('readout.html').is_file()"])
        self.finish_content(validator=validator)
        self.assertTrue(json.loads(self.state_path.read_text())["completed"]["simulation"]["validator_passed"])

    def test_status_resumes_and_verify_proves_exact_outputs(self):
        self.content_ready()
        before = self.command("status")
        self.assertEqual("simulation", before["next_stage"])
        self.assertEqual("simulation-plan", before["next_gate"])
        plan = before["verified_artifacts"]["simulation-plan"]["plan"]
        self.assertEqual(hashlib.sha256(Path(plan["path"]).read_bytes()).hexdigest(), plan["sha256"])
        self.gate("simulation-plan")
        self.finish_content()
        data = self.command("verify")
        self.assertTrue(data["verified"])
        self.assertIsNone(data["next_stage"])
        self.assertEqual([], data["pending_gates"])
        self.assertEqual(["simulation-plan", "simulation"], data["completed_stages"])
        self.gate("simulation-plan", approve=False, error="already used")
        self.finish_content(error="run already complete")
        human = self.cli("status", "--run-dir", self.run_dir)
        self.assertEqual(0, human.returncode)
        self.assertIn(plan["sha256"], human.stdout)

    def test_verify_fails_after_tamper_and_deletion(self):
        self.content_ready()
        self.gate("simulation-plan")
        self.finish_content()
        self.write("results.json", '{"simulated": false}')
        self.command("verify", error="SHA-256 changed")
        self.write("results.json", '{"simulated": true}')
        (self.run_dir / "readout.html").unlink()
        self.command("verify", error="missing or empty artifact")

    def test_retest_blocks_roster_drift_even_with_unchanged_input_file(self):
        self.init("rewrite-retest")
        roster = self.write("roster.json", '{"profiles":[{"id":"original","group":"affected_customers","profile":"Owns shift handoff"}]}')
        plan = {"schema_version": "crisis-world-v1", "preset": "quick", "members": ["original"]}
        self.write("baseline-plan.json", json.dumps(plan))
        self.handoff("baseline-plan", "plan=baseline-plan.json", f"roster={roster}")
        self.gate("baseline-plan")
        self.write("baseline.json", "{}")
        self.write("baseline.html", HTML)
        self.handoff("baseline", "results=baseline.json", "readout=baseline.html")
        self.write("revision.md", "Revised statement promises a status update.")
        self.handoff("rewrite", "revision=revision.md")
        alternate = self.write("alternate-roster.json", '{"profiles":[{"id":"other","group":"affected_customers","profile":"Audits shift handoff"}]}')
        retest = self.write("retest-plan.json", json.dumps(plan))
        self.handoff("retest-plan", f"plan={retest}", f"roster={alternate}", error="roster SHA-256")
        retest.write_text(json.dumps({**plan, "members": ["other"]}))
        self.handoff("retest-plan", f"plan={retest}", f"roster={roster}", error="changed the expanded roster")
        retest.write_text(json.dumps({**plan, "brief": {"revision": "Status update at noon."}}))
        self.handoff("retest-plan", f"plan={retest}", f"roster={roster}")
        self.assertEqual("retest-plan", self.command("status")["next_gate"])

    def test_crisis_fixture_runs_real_planner_and_renderer_through_verification(self):
        self.init("crisis-war-room", "--preset", "pulse")
        brief = self.write("brief.json", json.dumps({
            "title": "HarborOps booking outage",
            "organization": "HarborOps",
            "public_incident": "Customers reported that new bookings failed this morning.",
            "observations": [{"text": "A booking update will follow at noon."}],
            "statements": [{"id": "A", "label": "Status update", "text": "Bookings are paused. We will update at noon."}],
        }))
        roster = self.write("roster.json", json.dumps({"profiles": [
            {"id": "customer", "group": "affected_customers", "profile": "Needs a booking update."},
        ]}))
        scripts = ROOT / "skills" / "crisis-simulator" / "scripts"
        results = self.run_dir / "crisis-run.json"
        report = self.run_dir / "crisis-report.html"
        args = ["--brief", brief, "--roster", roster, "--preset", "pulse", "--output", results]

        def sibling(script, *arguments):
            process = subprocess.run([sys.executable, scripts / script, *arguments],
                                     capture_output=True, text=True, timeout=20, check=False)
            self.assertEqual(0, process.returncode, process.stderr)
            return process

        plan = sibling("run_concordia_crisis.py", *args, "--plan-only")
        self.write("crisis-plan.json", plan.stderr)
        self.handoff("crisis-plan", "plan=crisis-plan.json")
        self.gate("crisis-plan")
        sibling("run_concordia_crisis.py", *args, "--dry-run")
        sibling("render_crisis_report.py", "--input", results, "--output", report)
        self.handoff("crisis", "results=crisis-run.json", "readout=crisis-report.html")
        self.assertTrue(json.loads(results.read_text())["dry_run"])
        self.assertTrue(self.command("verify")["verified"])


if __name__ == "__main__":
    unittest.main()
