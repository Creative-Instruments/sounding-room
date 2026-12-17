"""Regression checks for current-main review fixes."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "skills" / "content-simulator" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "ask-the-panel" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "focus-group-moderator" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "crisis-simulator" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "audience-data-lab" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "real-world-outcome-data-prep" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "soundingroom-mode" / "scripts"))

from aggregate_simulation import aggregate_simulation  # noqa: E402
from audience_data_lab.authorized_source import profile_authorized_bundle  # noqa: E402
from content_simulator_lib import SimulationError  # noqa: E402
from outcome_data_prep.privacy import pre_scan_obvious_privacy  # noqa: E402
from plan_simulation import plan_simulation  # noqa: E402
from render_simulation_html import render_simulation_html  # noqa: E402
from soundingroom.runner import RunnerError, _InputScrubber, _jobs_from  # noqa: E402
from soundingroom_session import OfflineReadout, SessionError  # noqa: E402

from conformance.test_ask_the_panel import inline_request, response  # noqa: E402
from conformance.test_crisis_simulator import BRIEF, ROSTER, complete  # noqa: E402
from conformance.test_focus_group_moderator import fictional_session  # noqa: E402
import conformance.test_real_world_outcome_data_prep_source_safety as outcome_safety  # noqa: E402
from aggregate_roundtable import aggregate as aggregate_roundtable  # noqa: E402
from plan_roundtable import create_plan  # noqa: E402
from render_roundtable_html import render as render_roundtable  # noqa: E402
from render_focus_group_html import render as render_focus_group  # noqa: E402
from aggregate_focus_group import aggregate as aggregate_focus_group  # noqa: E402
import crisis_game_master as crisis_gm  # noqa: E402
import render_crisis_report as crisis_renderer  # noqa: E402


MARKER = "UNTRUSTED-FIELD"


def _content_run(directory: Path) -> Path:
    request = {
        "channel": "landing_page",
        "panel_preset": "custom",
        "panel_size": 4,
        "panel_source": {"type": "inline", "description": "Agency clients"},
        "variants": [
            {"variant_id": "original", "label": "Original", "body": "Start here."},
            {"variant_id": "with-sandbox", "label": "With Sandbox", "body": "Try sample data."},
        ],
    }
    plan, jobs = plan_simulation(request, directory)
    rows = []
    for job in jobs["jobs"]:
        rows.append({
            "job_id": job["job_id"],
            "panelist_id": job["panelist"]["panelist_id"],
            "scenario_id": job["scenario"]["scenario_id"],
            "variant_id": job["exposure"].get("variant_id") or job["exposure"]["items"][0]["variant_id"],
            "action": plan["channel"]["primary_goal_actions"][0],
            "dimensions": {item["id"]: 4 for item in plan["channel"]["dimensions"]},
            "confidence": 4,
            "reaction_summary": "I would read more.",
            "artifact_text": "Can you send the details?",
        })
    (directory / "round1-responses.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    aggregate_simulation(directory)
    return directory


class MainReviewFixTests(unittest.TestCase):
    def test_golden_pairwise_snapshot_keeps_rank_order(self) -> None:
        from conformance.test_population_runtime_golden_paths import (
            PopulationRuntimeGoldenPathTests,
        )

        harness = PopulationRuntimeGoldenPathTests()
        harness.setUp()
        snapshot = harness._protected_snapshots()["pairwise_results"]
        self.assertEqual(["V4", "V5", "V6"], list(snapshot["ranked_ids"]))

    def test_content_renderer_rejects_non_numeric_counts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = _content_run(Path(temporary))
            results_path = run_dir / "simulation-results.json"
            results = json.loads(results_path.read_text(encoding="utf-8"))
            results["cells"][0]["n"] = MARKER
            results_path.write_text(json.dumps(results), encoding="utf-8")
            with self.assertRaises(SimulationError):
                render_simulation_html(run_dir)
            self.assertFalse((run_dir / "simulation-readout.html").exists())

    def test_content_and_crisis_pages_use_hashed_script_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = _content_run(Path(temporary))
            report = render_simulation_html(run_dir)
        self.assertNotIn("script-src 'unsafe-inline'", report)
        self.assertIn("script-src 'sha256-", report)
        crisis_html = crisis_renderer.render(
            complete(crisis_gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        )
        self.assertNotIn("script-src 'unsafe-inline'", crisis_html)
        self.assertIn("script-src 'sha256-", crisis_html)

    def test_other_renderers_reject_non_numeric_counts(self) -> None:
        plan = create_plan(inline_request())
        summary = aggregate_roundtable(
            plan,
            [response(job, index, numeric=False) for index, job in enumerate(plan["jobs"])],
            [],
        )
        summary["stance"]["n"] = MARKER
        with self.assertRaises(ValueError):
            render_roundtable(summary)

        focus = aggregate_focus_group(*fictional_session())
        focus["rounds"][0]["round"] = MARKER
        with self.assertRaises(ValueError):
            render_focus_group(focus)

        report = complete(crisis_gm.initialize(BRIEF, ROSTER["profiles"], "pulse"))
        report["matrix"][0]["respondents"] = MARKER
        with self.assertRaises(ValueError):
            crisis_renderer.render(report)

    def test_content_renderer_embeds_only_run_local_images(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            run_dir.mkdir()
            outside = root / "outside.png"
            from conformance.test_content_simulator import _fixture_png
            outside.write_bytes(_fixture_png())
            _content_run(run_dir)
            plan_path = run_dir / "simulation-plan.json"
            plan = json.loads(plan_path.read_text(encoding="utf-8"))
            plan["variants"][0]["assets"] = [{
                "asset_id": "outside",
                "path": str(outside),
                "caption": "Outside image",
                "content_hash": "sha256:" + "0" * 64,
            }]
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            report = render_simulation_html(run_dir)
            import base64
            self.assertNotIn(base64.b64encode(_fixture_png()).decode("ascii"), report)
            self.assertNotIn("Outside image", report)

    def test_offline_scan_allows_data_images_and_rejects_data_script_sources(self) -> None:
        def scan(html: str) -> None:
            parser = OfflineReadout()
            parser.feed(html)
            parser.close()

        scan('<html><body><img src="data:image/png,AAAA"></body></html>')
        with self.assertRaises(SessionError):
            scan('<html><body><script src="data:text/javascript,void 0"></script></body></html>')
        with self.assertRaises(SessionError):
            scan('<html><body><iframe src="data:text/html,report"></iframe></body></html>')

    def test_runner_requires_blind_content_ids_without_schema(self) -> None:
        job = {"job_id": "job-1", "exposure": {"variant_id": "BrandName", "body": "text"}}
        with self.assertRaises(RunnerError):
            _jobs_from({"jobs": [job]}, _InputScrubber())

    def test_outcome_prescan_checks_formatted_identifiers_in_allowed_fields(self) -> None:
        helper = outcome_safety.SourceSafetyTests()
        phone = helper.csv_inventory(
            headers=["campaign_id", "impressions"],
            rows=[["+1 212 555 0100", "10"]],
        )
        self.assertEqual("blocked_person_level", pre_scan_obvious_privacy(phone).status)
        dashed = helper.csv_inventory(
            headers=["campaign_id", "impressions"],
            rows=[["123-45-6789", "10"]],
        )
        self.assertEqual("blocked_person_level", pre_scan_obvious_privacy(dashed).status)
        plain = helper.csv_inventory(
            headers=["customer_id", "ad_id", "impressions"],
            rows=[["1234567890123456", "9876543210987654", "500"]],
        )
        self.assertEqual("pre_scan_clear", pre_scan_obvious_privacy(plain).status)

    def test_source_profile_routes_contact_ids_and_free_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            contact = Path(temporary) / "contacts.csv"
            contact.write_text(
                "contact_id,segment,sample_size\nc-1,operations_leaders,10\n",
                encoding="utf-8",
            )
            contact_profile = profile_authorized_bundle(
                [contact],
                profile_id="contact-route",
                profile_version="1.0.0",
                profiled_at="2026-07-23T12:00:00Z",
            )
            self.assertEqual(
                "requires_private_aggregation",
                contact_profile["decision"]["status"],
            )
            notes = Path(temporary) / "notes.csv"
            notes.write_text(
                "segment,comment,sample_size\noperations_leaders,please call the buyer tomorrow,10\n",
                encoding="utf-8",
            )
            notes_profile = profile_authorized_bundle(
                [notes],
                profile_id="notes-route",
                profile_version="1.0.0",
                profiled_at="2026-07-23T12:00:00Z",
            )
            self.assertEqual(
                "requires_private_aggregation",
                notes_profile["decision"]["status"],
            )

    def test_invalid_claim_rating_rejects_the_response(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            request = {
                "channel": "landing_page",
                "panel_preset": "custom",
                "panel_size": 2,
                "panel_source": {"type": "inline", "description": "Agency clients"},
                "variants": [{
                    "variant_id": "original",
                    "label": "Original",
                    "body": "Start here.",
                    "claims": [{"claim_id": "proof", "text": "Agencies finished sooner."}],
                }],
            }
            plan, jobs = plan_simulation(request, run_dir)
            rows = []
            for index, job in enumerate(jobs["jobs"]):
                rows.append({
                    "job_id": job["job_id"],
                    "panelist_id": job["panelist"]["panelist_id"],
                    "scenario_id": job["scenario"]["scenario_id"],
                    "variant_id": job["exposure"]["variant_id"],
                    "action": plan["channel"]["primary_goal_actions"][0],
                    "dimensions": {item["id"]: 4 for item in plan["channel"]["dimensions"]},
                    "confidence": 4,
                    "claim_ratings": {"claim-1": 9 if index == 0 else 5},
                    "reaction_summary": "I would read more.",
                    "artifact_text": "Can you send the details?",
                })
            (run_dir / "round1-responses.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows),
                encoding="utf-8",
            )
            result = aggregate_simulation(run_dir)
            self.assertEqual(1, result["counts"]["accepted_round1_records"])
            self.assertEqual(1, result["counts"]["rejected_round1_records"])
            claim = next(iter(result["cells"][0]["claim_means"].values()))
            self.assertEqual(5, claim["mean"])
            self.assertEqual(1, claim["count"])

    def test_workbook_inspection_rejects_extreme_expansion(self) -> None:
        from audience_data_lab.authorized_source import _xlsx_container_issues

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bomb.xlsx"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("[Content_Types].xml", "<Types></Types>")
                archive.writestr("xl/workbook.xml", "<workbook/>")
                archive.writestr("xl/sharedStrings.xml", "A" * 2_000_000)
            issues = _xlsx_container_issues(path.read_bytes())
            self.assertTrue(issues)

    def test_release_workflow_publishes_the_tagged_commit(self) -> None:
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertNotIn("ref: main", release)
        self.assertNotIn("git push origin HEAD:main", release)
        self.assertNotIn("git tag -f", release)
        self.assertNotIn("git push origin -f", release)
        self.assertIn("github.sha", release)

    def test_pull_request_ci_covers_documentation_and_golden_modules(self) -> None:
        from conformance.ci_fast_validation import PARTITIONS, _owner_module

        workflow = (ROOT / ".github" / "workflows" / "validate-package.yml").read_text(
            encoding="utf-8"
        )
        covered: set[str] = set()
        for name, entries in PARTITIONS.items():
            if f"ci_fast_validation.py run {name}" not in workflow:
                continue
            covered.update(_owner_module(entry) for entry in entries)
        self.assertIn("conformance.test_public_documentation", covered)
        self.assertIn("conformance.test_population_runtime_golden_paths", covered)
        self.assertIn("conformance.test_pairwise", covered)
        self.assertIn("ci_fast_validation.py run documentation-and-methods", workflow)

    def test_public_docs_describe_the_current_ten_skill_plugin(self) -> None:
        contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        docs_home = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("seven-skill", contributing)
        self.assertIn("Focus Group Moderator", docs_home)
        privacy = (ROOT / "docs" / "guides" / "use-private-audience-data.md").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("Small cells are suppressed and omitted", privacy)
        self.assertNotIn("duplicate contribution", privacy)


if __name__ == "__main__":
    unittest.main()
