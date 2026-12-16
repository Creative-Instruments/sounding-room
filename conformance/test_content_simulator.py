"""Unit and integration conformance tests for skills/content-simulator/."""

from __future__ import annotations

import base64
from collections import Counter
import csv
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "content-simulator"
SCRIPTS_DIR = SKILL_DIR / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from aggregate_simulation import aggregate_simulation  # noqa: E402
from content_simulator_lib import CHANNEL_CATALOG, SIMULATED_REMINDER, SimulationError, read_jsonl, sha256_bytes  # noqa: E402
from plan_simulation import PRICING_FRAME, SINGLE_PRICING_FRAME, build_ripple_jobs, plan_simulation  # noqa: E402
from render_simulation_html import render_simulation_html  # noqa: E402
from content_simulator_lib import sample_verbalized_candidate  # noqa: E402
from ssr_scorer import score_texts, score_vectors  # noqa: E402


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )


def _fixture_png(rgb=(38, 72, 78), width=12, height=7):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\x00" + bytes(rgb) * width) * height))
        + chunk(b"IEND", b"")
    )


def _sample_saved_panel_v3(profile_count: int = 6) -> dict:
    segments = [
        {
            "segment_id": "agency-founders",
            "name": "Boutique Agency Founders",
            "study_weight": 0.6,
            "description": "Founders of 15–50 person B2B agencies balancing margin and growth.",
            "primary_needs": ["Protect delivery margin", "Close retainers faster"],
            "primary_objections": ["Consultants add overhead without lasting value"],
        },
        {
            "segment_id": "ops-directors",
            "name": "Agency Operations Directors",
            "study_weight": 0.4,
            "description": "Operations leads owning reporting workflows and team capacity.",
            "primary_needs": ["Eliminate manual reporting churn"],
            "primary_objections": ["Junior PMs struggle to maintain complex tools"],
        },
    ]
    archetypes = [
        {
            "persona_archetype_id": "margin-hawk",
            "segment_id": "agency-founders",
            "display_name": "Margin-Focused Founder",
            "role_context": "Founder/CEO of a 30-person B2B services agency",
            "decision_context": "Direct sign-off on $5k–$25k vendor engagements",
            "motivations": ["Faster delivery", "Higher retainer margin"],
            "anxieties": ["Paying for strategy decks that sit unused"],
            "objections": ["Unproven ROI claims"],
            "proof_needs": ["Customer examples with measured time savings"],
        },
        {
            "persona_archetype_id": "pragmatic-ops",
            "segment_id": "ops-directors",
            "display_name": "Pragmatic Ops Director",
            "role_context": "VP Operations managing 8 client account teams",
            "decision_context": "Recommends workflow partners to leadership",
            "motivations": ["Repeatable handoff templates"],
            "anxieties": ["Disrupting live client reporting cycles"],
            "objections": ["Post-handoff maintenance burden"],
            "proof_needs": ["Clear 4-week implementation scope"],
        },
    ]
    profiles = []
    for idx in range(profile_count):
        seg_idx = 0 if idx < (profile_count + 1) // 2 else 1
        seg = segments[seg_idx]
        arch = archetypes[seg_idx]
        profiles.append(
            {
                "grounded_profile_id": f"{seg['segment_id']}-gp-{idx + 1}",
                "segment_id": seg["segment_id"],
                "persona_archetype_id": arch["persona_archetype_id"],
                "context_stratum_id": "active-eval",
                "profile_snapshot": {
                    "role_context": arch["role_context"],
                    "decision_context": arch["decision_context"],
                    "motivations": arch["motivations"],
                    "anxieties": arch["anxieties"],
                    "proof_needs": arch["proof_needs"],
                },
                "context_attribute_provenance": [
                    {
                        "attribute": "team_size",
                        "value": "25-50" if idx % 2 == 0 else "15-24",
                        "status": "estimated",
                        "source_evidence": ["ev-1"],
                        "finding_ids": ["f-1"],
                    }
                ],
            }
        )
    return {
        "schema_version": "saved-audience-panel-v3",
        "panel_id": "agency-buyers-panel",
        "governance": {"privacy_confirmation": {"confirmed": True}},
        "panel_name": "Mid-Market Agency Buyers",
        "version": "1.0.0",
        "segments": segments,
        "persona_archetypes": archetypes,
        "context_strata": [
            {"context_stratum_id": "active-eval", "segment_id": "agency-founders", "planned_weight": 1.0},
            {"context_stratum_id": "active-eval", "segment_id": "ops-directors", "planned_weight": 1.0},
        ],
        "grounded_context_profiles": profiles,
    }


def _make_dims(channel_id: str, score: int) -> dict[str, int]:
    return {d["id"]: score for d in CHANNEL_CATALOG[channel_id]["dimensions"]}


class TestContentSimulator(unittest.TestCase):
    def test_skill_files_and_playbooks_exist(self) -> None:
        expected_paths = [
            SKILL_DIR / "SKILL.md",
            SKILL_DIR / "README.md",
            SKILL_DIR / "references" / "contracts.md",
            SKILL_DIR / "references" / "channels" / "email.md",
            SKILL_DIR / "references" / "channels" / "landing-page.md",
            SKILL_DIR / "references" / "channels" / "pitch-and-pricing.md",
            SKILL_DIR / "references" / "channels" / "social-and-pr.md",
            SKILL_DIR / "references" / "channels" / "decks-and-longform.md",
            SKILL_DIR / "references" / "channels" / "custom.md",
            SKILL_DIR / "agents" / "round1-panelist-prompt.md",
            SKILL_DIR / "agents" / "round2-ripple-prompt.md",
            SKILL_DIR / "agents" / "synthesis-prompt.md",
            SCRIPTS_DIR / "content_simulator_lib.py",
            SCRIPTS_DIR / "plan_simulation.py",
            SCRIPTS_DIR / "ssr_scorer.py",
            SCRIPTS_DIR / "aggregate_simulation.py",
            SCRIPTS_DIR / "render_simulation_html.py",
        ]
        for path in expected_paths:
            self.assertTrue(path.exists(), f"Missing expected skill file: {path}")

        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: content-simulator", skill_md)
        self.assertIn(SIMULATED_REMINDER, skill_md)

    def test_single_asset_diagnostic_n1_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            request = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "n1-email-diag",
                "title": "Cold Outbound Email Diagnostic",
                "decision_question": "Does this cold outreach email earn replies from agency founders?",
                "channel": "email",
                "primary_goal_actions": ["reply_or_book"],
                "panel_preset": "custom",
                "panel_size": 10,
                "panel_source": {
                    "type": "inline",
                    "panel_name": "Agency Founders Inline",
                    "description": "Founders of 20-person B2B marketing agencies.",
                },
                "variants": [
                    {
                        "variant_id": "email-v1",
                        "label": "Cold Outreach Draft 1",
                        "subject_or_headline": "Quick question on Q4 client reporting",
                        "body": "Hi — we help agencies cut monthly reporting prep in half without changing PM tools.",
                        "cta": "Open to a 15-minute look next week?",
                        "claims": [{"claim_id": "c1", "text": "Cut monthly reporting prep in half"}],
                    }
                ],
            }

            plan, jobs_doc = plan_simulation(request, output_dir=run_dir)
            self.assertEqual(plan["mode"], "single_diagnostic")
            self.assertEqual(plan["comparison_design"], "single_exposure")
            self.assertEqual(plan["call_budget"]["round1_jobs"], 10)
            self.assertEqual(jobs_doc["job_count"], 10)

            actions_seq = [
                "reply_or_book",
                "reply_or_book",
                "reply_or_book",
                "click_cta",
                "forward_internally",
                "save_for_later",
                "open_and_delete",
                "open_and_delete",
                "ignore_subject",
                "mark_spam",
            ]
            r1_records = []
            for idx, job in enumerate(jobs_doc["jobs"]):
                act = actions_seq[idx]
                dims = _make_dims("email", 4 if idx < 5 else 2)
                dims["credibility"] = 2  # deliberately weakest dimension
                r1_records.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": job["panelist"]["panelist_id"],
                        "variant_id": job["exposure"]["variant_id"],
                        "scenario_id": "baseline",
                        "action": act,
                        "confidence": 4,
                        "dimensions": dims,
                        "claim_ratings": {"claim-1": 3},
                        "reaction_summary": f"Reacted with {act} based on inbox scan.",
                        "artifact_text": f"Simulated inbox response #{idx + 1} ({act}).",
                        "top_objection": "No proof or client example mentioned.",
                        "top_tip": "Add a concrete 1-line client result.",
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", r1_records)

            results = aggregate_simulation(run_dir)
            self.assertEqual(results["counts"]["accepted_round1_records"], 10)
            self.assertIsNone(results["variant_comparison"])
            self.assertEqual(results["what_if_comparisons"], [])
            self.assertIsNone(results["ripple_analysis"])

            cell = results["cells"][0]
            # 3 reply_or_book out of 10 -> 30.0%
            self.assertAlmostEqual(cell["primary_goal_rate"], 0.3, places=4)
            # positive = reply_or_book(3) + click_cta(1) + forward_internally(1) = 5/10
            self.assertAlmostEqual(cell["positive_rate"], 0.5, places=4)
            # negative = open_and_delete(2) + ignore_subject(1) + mark_spam(1) = 4/10
            self.assertAlmostEqual(cell["negative_rate"], 0.4, places=4)
            self.assertEqual(cell["weakest_dimensions"][0]["id"], "credibility")
            self.assertAlmostEqual(cell["claim_means"]["c1"]["mean"], 3.0, places=2)

            html_doc = render_simulation_html(run_dir)
            self.assertIn("SoundingRoom", html_doc)
            self.assertIn("Content Simulator", html_doc)
            self.assertIn("Creative Instruments", html_doc)
            self.assertIn("Simulated audience readout", html_doc)
            self.assertIn(SIMULATED_REMINDER, html_doc)
            # What-If & Ripple tab should NOT appear for pure N=1 diagnostic
            self.assertNotIn('data-tab="whatif-ripple"', html_doc)

            with self.subTest("SSR adds an independent PMF without changing action outcomes"):
                self.assertNotIn("ssr", cell)
                scored = aggregate_simulation(run_dir, ssr_mode="lexical")
                scored_cell = scored["cells"][0]
                self.assertEqual(scored_cell["ssr"]["status"], "non_diagnostic_smoke")
                self.assertNotIn("expected_rating", scored_cell["ssr"])
                self.assertEqual(cell, {key: value for key, value in scored_cell.items() if key != "ssr"})
                smoke = score_texts(["I am ready to buy now."])[0]
                self.assertEqual(smoke["status"], "non_diagnostic_smoke")
                self.assertNotIn("pmf", smoke)
                vectors = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0]]
                pmf = score_vectors([1, 0], [vectors] * 5)["pmf"]
                self.assertAlmostEqual(sum(pmf), 1)
                self.assertGreater(pmf[0], pmf[1])
                self.assertEqual(pmf[-1], 0)
                self.assertEqual(score_vectors([0, 0], [vectors])["status"], "unscored")
                with patch.dict(sys.modules, {"sentence_transformers": None}):
                    with self.assertRaisesRegex(ValueError, "Install sentence-transformers"):
                        aggregate_simulation(run_dir, ssr_mode="local-dense")
                self.assertRegex(html_doc, r'class="kpi-value kpi-neg">40\.0%')
                self.assertNotRegex(html_doc, r'class="kpi-value [^"]*(?:pill|delta-)')

    def test_verbalized_uses_stated_probability_across_all_candidates(self):
        probabilities = [.5, .25, .10, .08, .07]
        candidates = [{"probability": weight, "index": index} for index, weight in enumerate(probabilities)]
        draws = Counter(sample_verbalized_candidate(candidates, seed)["index"] for seed in range(4000))
        for index, weight in enumerate(probabilities):
            self.assertAlmostEqual(draws[index] / 4000, weight, delta=.025)

    def test_dense_ssr_anchor_monotonicity_and_zero_signal(self):
        anchors = [
            [.54, -.62, .16, .31, .07], [.63, -.37, .22, .23, .19],
            [.72, -.02, .18, .19, .23], [.60, .35, .25, .20, .27],
            [.48, .66, .17, .21, .20],
        ]
        response_vectors = [
            [.55, -.60, .19, .28, .09], [.61, -.35, .19, .22, .21],
            [.71, -.01, .23, .18, .21], [.60, .33, .29, .19, .21],
            [.50, .63, .18, .24, .24],
        ]
        scores = [score_vectors(vector, [anchors])["expected_rating"] for vector in response_vectors]
        rank_order = sorted(range(len(scores)), key=scores.__getitem__)
        coefficient = 1 - 6 * sum((rank - index) ** 2 for rank, index in enumerate(rank_order)) / (5 * (5 ** 2 - 1))
        self.assertGreater(coefficient, .8)
        for backend in ("lexical", "local-dense"):
            self.assertEqual(score_texts(["OK"], backend), [{"status": "unscored", "reason": "no_intent_text"}])
        self.assertEqual(score_vectors([.1] * 5, [[anchors[0]] * 5])["status"], "unscored")
        with self.assertRaisesRegex(ValueError, "same dimensions"):
            score_vectors([.1, .2], [anchors])

    def test_ab_harborops_pricing_and_offer_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)

            request = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "harborops-pricing-offer",
                "title": "HarborOps — Pricing Page & Offer Test",
                "decision_question": "Does transparent pricing with a sandbox improve simulated uptake among operations leads?",
                "channel": "pitch_and_pricing",
                "panel_preset": "custom",
                "panel_size": 25,
                "panel_source": {
                    "type": "inline",
                    "panel_name": "Operations Leads",
                    "description": "Warehouse operations leads who need a complete equipment handoff log.",
                },
                "variants": [
                    {
                        "variant_id": "contact-sales",
                        "label": "Contact-Sales Baseline",
                        "is_baseline": True,
                        "body": "Track equipment handoffs and keep a complete shift log.",
                        "pricing_summary": "Contact Sales for pricing",
                        "cta": "Compare plans",
                    },
                    {
                        "variant_id": "transparent-starter",
                        "label": "Transparent Starter Tier ($49/mo) + 14-Day Sandbox",
                        "body": "Track equipment handoffs and keep a complete shift log. Try it with sample data.",
                        "pricing_summary": "$49/month after a 14-day sandbox",
                        "cta": "Compare plans",
                    },
                ],
            }

            plan, jobs_doc = plan_simulation(request, output_dir=run_dir)
            with self.subTest("Pitch and Pricing uses the same frame on blind exposures"):
                for job in jobs_doc["jobs"]:
                    self.assertEqual(job["pricing_frame"], PRICING_FRAME)
                    self.assertNotIn("Transparent Starter Tier", json.dumps(job["exposure"]))

            self.assertEqual(plan["mode"], "ab_comparison")
            self.assertEqual(plan["comparison_design"], "paired_isolated")
            self.assertEqual(jobs_doc["job_count"], 50)

            # Verify blind labels never leak internal variant labels into Round-1 worker jobs
            jobs_text = json.dumps(jobs_doc)
            self.assertNotIn("Contact-Sales Baseline", jobs_text)
            self.assertNotIn("Transparent Starter Tier", jobs_text)

            # Construct deterministic responses:
            # Baseline: 6/25 (24.0%) book_call_or_buy; Transparent Starter: 14/25 (56.0%) -> exact +32.0 pts lift!
            r1_records = []
            for job in jobs_doc["jobs"]:
                pid = job["panelist"]["panelist_id"]
                p_num = int(pid.split("-")[1])
                vid = job["exposure"]["variant_id"]
                if job["variant_map"][vid] == "contact-sales":
                    if p_num <= 6:
                        act = "book_call_or_buy"
                    elif p_num <= 12:
                        act = "request_lower_tier_or_proof"
                    elif p_num <= 18:
                        act = "stall_revisit_later"
                    else:
                        act = "pass_on_price"
                    dims = _make_dims("pitch_and_pricing", 3)
                    dims["roi_believability"] = 2
                else:
                    if p_num <= 14:
                        act = "book_call_or_buy"
                    elif p_num <= 20:
                        act = "reply_with_question"
                    elif p_num <= 23:
                        act = "stall_revisit_later"
                    else:
                        act = "pass_on_price"
                    dims = _make_dims("pitch_and_pricing", 4)
                    dims["roi_believability"] = 5

                r1_records.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": pid,
                        "variant_id": vid,
                        "scenario_id": "baseline",
                        "action": act,
                        "confidence": 4,
                        "dimensions": dims,
                        "claim_ratings": {},
                        "reaction_summary": f"Panelist {p_num} chose {act}.",
                        "artifact_text": f"HarborOps pricing response ({act}).",
                        "top_objection": "Check whether the sandbox supports multiple shift leads.",
                        "top_tip": "Show whether audit log export is included.",
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", r1_records)

            results = aggregate_simulation(run_dir)
            vc = results["variant_comparison"]
            self.assertIsNotNone(vc)
            self.assertEqual(vc["winner_variant_id"], "transparent-starter")
            self.assertAlmostEqual(vc["winner_primary_goal_pct"], 56.0, places=1)
            self.assertAlmostEqual(vc["winner_delta_pts"], 32.0, places=1)

            winner_row = vc["ranked_variants"][0]
            self.assertEqual(winner_row["paired_shifts"]["paired_n"], 25)
            self.assertEqual(winner_row["paired_shifts"]["upgraded_to_goal"], 8)
            self.assertEqual(winner_row["paired_shifts"]["downgraded_from_goal"], 0)
            roi_delta = next(d for d in winner_row["dimension_deltas"] if d["id"] == "roi_believability")
            self.assertAlmostEqual(roi_delta["delta"], 3.0, places=2)

            html_doc = render_simulation_html(run_dir)
            self.assertIn("+32.0 pts", html_doc)
            self.assertIn("Transparent Starter Tier ($49/mo) + 14-Day Sandbox", html_doc)
            self.assertIn("Paired Panelist Shifts", html_doc)

    def test_what_if_scenario_delta_math(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            request = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "what-if-price-hike",
                "title": "Pricing Announcement What-If Stress Test",
                "channel": "pitch_and_pricing",
                "panel_preset": "custom",
                "panel_size": 10,
                "panel_source": {
                    "type": "inline",
                    "panel_name": "SMB SaaS Buyers",
                    "description": "Operations managers at 40-person SaaS firms.",
                },
                "variants": [
                    {
                        "variant_id": "offer-1",
                        "label": "Annual Retainer Pitch",
                        "body": "Lock in 12 months of advisory at $4k/mo.",
                    }
                ],
                "scenarios": [
                    {
                        "scenario_id": "baseline",
                        "label": "Using Spreadsheets",
                        "is_baseline": True,
                        "description": "Buyer currently handles everything manually.",
                        "context_overrides": {"current_solution": "spreadsheets"},
                    },
                    {
                        "scenario_id": "post-hike",
                        "label": "Right After 20% Price Hike",
                        "description": "Announcing right after raising prices 20%.",
                        "context_overrides": {"recent_event": "just_raised_prices_20_pct"},
                    },
                ],
            }

            plan, jobs_doc = plan_simulation(request, output_dir=run_dir)
            self.assertEqual(plan["mode"], "what_if")
            self.assertEqual(jobs_doc["job_count"], 20)

            r1_records = []
            for job in jobs_doc["jobs"]:
                pid = job["panelist"]["panelist_id"]
                p_num = int(pid.split("-")[1])
                sid = job["scenario"]["scenario_id"]
                if sid == "baseline":
                    act = "book_call_or_buy" if p_num <= 6 else "reply_with_question"
                else:
                    act = "book_call_or_buy" if p_num <= 3 else "pass_on_price"
                r1_records.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": pid,
                        "variant_id": job["exposure"]["variant_id"],
                        "scenario_id": sid,
                        "action": act,
                        "confidence": 4,
                        "dimensions": _make_dims("pitch_and_pricing", 4 if sid == "baseline" else 2),
                        "claim_ratings": {},
                        "reaction_summary": f"Scenario {sid} reaction.",
                        "artifact_text": f"Reply in {sid}: {act}.",
                        "top_objection": "Price jump feels steep right now.",
                        "top_tip": "Grandfather current rate for 6 months.",
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", r1_records)

            results = aggregate_simulation(run_dir)
            self.assertEqual(len(results["what_if_comparisons"]), 1)
            wi = results["what_if_comparisons"][0]
            # 60% -> 30% = -30.0 pts
            self.assertAlmostEqual(wi["delta_primary_goal_pts"], -30.0, places=1)
            self.assertEqual(wi["paired_shifts"]["downgraded_from_goal"], 3)
            self.assertEqual(wi["paired_shifts"]["upgraded_to_goal"], 0)

            html_doc = render_simulation_html(run_dir)
            self.assertIn('data-tab="whatif-ripple"', html_doc)
            self.assertIn("What-If Scenario Re-Runs", html_doc)
            self.assertIn("-30.0 pts", html_doc)

        with self.subTest("Non-pricing channel detects a price What-If without exposing names"):
            request["channel"] = "landing_page"
            request["scenarios"] = [
                {"scenario_id": "baseline", "context_overrides": {"monthly_price": 4000}},
                {"scenario_id": "alternate", "context_overrides": {"monthly_price": 5000}},
            ]
            _, what_if_jobs = plan_simulation(request)
            for job in what_if_jobs["jobs"]:
                self.assertEqual(job["pricing_frame"], SINGLE_PRICING_FRAME)
                worker = {key: value for key, value in job.items() if key not in ("variant_map", "claim_map")}
                self.assertNotIn("offer-1", json.dumps(worker))
                self.assertNotIn("Annual Retainer Pitch", json.dumps(worker))
            request["scenarios"][0]["context_overrides"] = {"month": "May"}
            request["scenarios"][1]["context_overrides"] = {"month": "June"}
            request["scenarios"][1]["description"] = "What would the new schedule offer?"
            self.assertNotIn("pricing_frame", plan_simulation(request)[1]["jobs"][0])

    def test_round2_public_ripple_shift_math(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            request = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "linkedin-ripple-check",
                "title": "CEO AI Automation LinkedIn Post",
                "channel": "social_and_pr",
                "panel_preset": "custom",
                "panel_size": 10,
                "ripple": {"enabled": True, "positive_seeds": 2, "critical_seeds": 2},
                "panel_source": {
                    "type": "inline",
                    "panel_name": "B2B Marketing Leaders",
                    "description": "CMOs and VPs of Marketing following LinkedIn agency debates.",
                },
                "variants": [
                    {
                        "variant_id": "li-post-1",
                        "label": "Bold AI Replacement Post",
                        "body": "We replaced 60% of junior copywriting hours with autonomous agents this quarter.",
                    }
                ],
            }

            plan, jobs_doc = plan_simulation(request, output_dir=run_dir)
            self.assertTrue(plan["ripple"]["enabled"])
            self.assertEqual(plan["call_budget"]["round2_estimated_jobs"], 10)
            self.assertEqual(plan["call_budget"]["total_planned_calls"], 20)

            # Round 1: 4 amplify/comment_positive, 4 save_or_like, 2 skeptical/backlash
            r1_actions = [
                "amplify_or_share",
                "comment_positive",
                "comment_positive",
                "amplify_or_share",
                "save_or_like",
                "save_or_like",
                "save_or_like",
                "scroll_past",
                "skeptical_comment",
                "quote_critique_or_backlash",
            ]
            r1_records = []
            for idx, job in enumerate(jobs_doc["jobs"]):
                act = r1_actions[idx]
                r1_records.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": job["panelist"]["panelist_id"],
                        "variant_id": job["exposure"]["variant_id"],
                        "scenario_id": "baseline",
                        "action": act,
                        "confidence": 4,
                        "dimensions": _make_dims("social_and_pr", 3),
                        "claim_ratings": {},
                        "reaction_summary": f"Initial R1 take ({act}).",
                        "artifact_text": f"Public R1 reply #{idx + 1} ({act}): concrete take on junior talent.",
                        "top_objection": "Risks sounding dismissive of junior writers.",
                        "top_tip": "Clarify how junior staff were upskilled rather than cut.",
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", r1_records)

            # Build Round-2 ripple jobs deterministically
            r2_jobs_doc = build_ripple_jobs(run_dir, output_dir=run_dir)
            self.assertEqual(r2_jobs_doc["job_count"], 10)
            seeds = r2_jobs_doc["seeds_by_cell"]["li-post-1::baseline"]
            self.assertEqual(len(seeds["supportive_replies"]), 3)
            self.assertEqual(len(seeds["critical_replies"]), 2)
            for job in r2_jobs_doc["jobs"]:
                self.assertEqual(len(job["public_thread_context"]["supportive_replies"]), 2)
                self.assertLessEqual(len(job["public_thread_context"]["critical_replies"]), 2)

            # Round 2: 3 panelists tip into skeptical/backlash, 1 shifts positive, 6 hold firm
            r2_actions = [
                "amplify_or_share",          # held firm
                "save_or_like",              # shifted negative (still positive)
                "skeptical_comment",         # tipped into backlash!
                "amplify_or_share",          # held firm
                "skeptical_comment",         # tipped into backlash!
                "quote_critique_or_backlash",  # tipped into backlash!
                "save_or_like",              # held firm
                "comment_positive",          # shifted positive!
                "skeptical_comment",         # held firm
                "quote_critique_or_backlash",  # held firm
            ]
            r2_records = []
            for idx, r2_job in enumerate(r2_jobs_doc["jobs"]):
                r2_records.append(
                    {
                        "schema_version": "content-simulation-round2-response-v1",
                        "job_id": r2_job["job_id"],
                        "round": 2,
                        "panelist_id": r2_job["panelist"]["panelist_id"],
                        "variant_id": r2_job["exposure"]["variant_id"],
                        "scenario_id": "baseline",
                        "round1_action": r2_job["round1_stance"]["action"],
                        "round2_action": r2_actions[idx],
                        "shift_direction": "held_firm",  # aggregator must compute true shift from ladder!
                        "social_influence_note": "The critical comments highlighted team morale concerns.",
                        "round2_artifact_text": f"Updated R2 response #{idx + 1}.",
                    }
                )
            _write_jsonl(run_dir / "round2-responses.jsonl", r2_records)

            results = aggregate_simulation(run_dir)
            ripple = results["ripple_analysis"]
            self.assertIsNotNone(ripple)
            rcell = ripple["cells"][0]
            self.assertEqual(rcell["n_paired"], 10)
            self.assertEqual(rcell["held_firm_count"], 5)
            self.assertEqual(rcell["shifted_positive_count"], 1)
            self.assertEqual(rcell["shifted_negative_count"], 4)
            self.assertEqual(rcell["tipped_into_backlash_count"], 3)
            self.assertAlmostEqual(rcell["tipped_into_backlash_rate"], 0.3, places=4)
            # Negative went from 20% -> 50% (+30.0 pts) => pile_on_risk
            self.assertAlmostEqual(rcell["delta_negative_pts"], 30.0, places=1)
            self.assertEqual(rcell["resilience_status"], "pile_on_risk")

            html_doc = render_simulation_html(run_dir)
            self.assertIn("Round-2 Public Ripple Check", html_doc)
            self.assertIn("Pile-On Risk", html_doc)

    def test_large_100_panelist_preset_and_presets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            panel_path = run_dir / "saved-audience-panel.json"
            panel_path.write_text(json.dumps(_sample_saved_panel_v3(8)), encoding="utf-8")

            base_req = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "large-100-test",
                "title": "Large 100-Panelist Landing Page Test",
                "channel": "landing_page",
                "panel_source": {"type": "saved_panel_json", "path": str(panel_path)},
                "variants": [{"variant_id": "lp-1", "label": "Hero A", "body": "Ship reporting in 10 minutes."}],
            }

            # Large preset = 100
            req_large = dict(base_req, panel_preset="large")
            plan_large, jobs_large = plan_simulation(req_large)
            self.assertEqual(plan_large["panel"]["panel_size"], 100)
            self.assertEqual(len(plan_large["panel"]["panelists"]), 100)
            self.assertEqual(jobs_large["job_count"], 100)
            # Every profile gets at least 1 slot, total sums to 100
            slots = [p["allocated_slots"] for p in plan_large["panel"]["profiles"]]
            self.assertEqual(sum(slots), 100)
            self.assertTrue(all(s >= 1 for s in slots))
            # Check situational modifier variety within a single grounded profile
            first_gp = plan_large["panel"]["profiles"][0]["grounded_profile_id"]
            gp_mods = [
                tuple(sorted(p["situational_modifiers"].items()))
                for p in plan_large["panel"]["panelists"]
                if p["grounded_profile_id"] == first_gp
            ]
            self.assertGreater(len(set(gp_mods)), 2)

            # Pulse = 1 per profile (8), Quick = 18, Standard = 40
            self.assertEqual(plan_simulation(dict(base_req, panel_preset="pulse"))[0]["panel"]["panel_size"], 8)
            self.assertEqual(plan_simulation(dict(base_req, panel_preset="quick"))[0]["panel"]["panel_size"], 18)
            self.assertEqual(plan_simulation(dict(base_req, panel_preset="standard"))[0]["panel"]["panel_size"], 40)

    def test_saved_panel_zip_v2_and_v3_composition_weights(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            panel = _sample_saved_panel_v3(2)
            gp1 = panel["grounded_context_profiles"][0]["grounded_profile_id"]
            gp2 = panel["grounded_context_profiles"][1]["grounded_profile_id"]

            # Build a v3 ZIP with explicit 80/20 composition weights
            comp = {
                "schema_version": "panel-composition-plan-v1",
                "profiles": [
                    {"profile_id": gp1, "effective_profile_allocation": 0.8},
                    {"profile_id": gp2, "effective_profile_allocation": 0.2},
                ],
            }
            zip_v3 = root / "audience-panel-package-v3.zip"
            with zipfile.ZipFile(zip_v3, "w") as zf:
                zf.writestr("saved-audience-panel.json", json.dumps(panel))
                zf.writestr("panel-composition-plan.json", json.dumps(comp))

            req = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "zip-v3-compat",
                "title": "ZIP v3 Weight Respect Test",
                "channel": "decks_and_longform",
                "panel_preset": "custom",
                "panel_size": 20,
                "panel_source": {"type": "saved_panel_zip", "path": str(zip_v3)},
                "variants": [{"variant_id": "deck-1", "label": "Q1 Strategy Deck", "body": "Slide 1: Overview."}],
            }
            plan, _ = plan_simulation(req)
            slots_by_gp = {p["grounded_profile_id"]: p["allocated_slots"] for p in plan["panel"]["profiles"]}
            self.assertEqual(slots_by_gp[gp1], 16)
            self.assertEqual(slots_by_gp[gp2], 4)

    def test_custom_channel_and_html_xss_escaping_and_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            xss_probe = "</script><img src=x onerror=alert(1)>"
            request = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "custom-xss-test",
                "title": f"Webinar Invite Test {xss_probe}",
                "channel": "custom",
                "custom_channel": {
                    "label": "Webinar Invite",
                    "artifact_label": "Simulated Invite Reply",
                    "actions": [
                        {"id": "register_live", "label": "Register Live", "polarity": "primary_goal"},
                        {"id": "watch_replay", "label": "Watch Replay", "polarity": "positive"},
                        {"id": "ignore", "label": "Ignore", "polarity": "negative"},
                    ],
                },
                "panel_preset": "custom",
                "panel_size": 4,
                "panel_source": {
                    "type": "inline",
                    "panel_name": f"Leaders {xss_probe}",
                    "description": "B2B growth leaders.",
                },
                "variants": [
                    {
                        "variant_id": "webinar-1",
                        "label": f"Invite Copy {xss_probe}",
                        "body": f"Join our live teardown {xss_probe}",
                    }
                ],
            }

            plan, jobs_doc = plan_simulation(request, output_dir=run_dir)
            r1 = []
            for job in jobs_doc["jobs"]:
                r1.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": job["panelist"]["panelist_id"],
                        "variant_id": job["exposure"]["variant_id"],
                        "scenario_id": "baseline",
                        "action": "register_live",
                        "confidence": 4,
                        "dimensions": {d["id"]: 4 for d in plan["channel"]["dimensions"]},
                        "claim_ratings": {},
                        "reaction_summary": f"Summary {xss_probe}",
                        "artifact_text": f"Artifact {xss_probe}",
                        "top_objection": f"Objection {xss_probe}",
                        "top_tip": f"Tip {xss_probe}",
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", r1)
            aggregate_simulation(run_dir)
            html_doc = render_simulation_html(run_dir)

            # Raw unescaped XSS payload must never appear anywhere in the HTML
            self.assertNotIn(xss_probe, html_doc)
            # Zero external network fetches (no http:// or https:// in href/src/url)
            self.assertIsNone(re.search(r'(?:href|src)\s*=\s*["\']https?://', html_doc, re.IGNORECASE))
            self.assertNotIn("@import", html_doc)
            # Required SoundingRoom CSS tokens & fonts
            for token in (
                "--ledger-ink: #111111",
                "--paper-blue: #ffffff",
                "--trace-blue: #555568",
                "--valid-teal: #0000ee",
                "--line-strong: #93b4ff",
                "--surface-muted: #f1f4ff",
                "--line: #d8dced",
                "--review-amber: #9b671f",
                "--invalid-red: #b64d57",
                "Public Sans",
                "DM Serif Display",
                "stacked-bar-svg",
            ):
                self.assertIn(token, html_doc)

    def test_between_subject_large_variant_count_and_side_by_side(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            # 10 variants -> auto selects between_subject
            req_10 = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "ten-subjects",
                "title": "10 Subject Line Screen",
                "channel": "email",
                "panel_preset": "custom",
                "panel_size": 20,
                "panel_source": {"type": "inline", "description": "Marketing VPs"},
                "variants": [
                    {"variant_id": f"v-{i}", "label": f"Subject {i}", "body": f"Body copy {i}"}
                    for i in range(1, 11)
                ],
            }
            plan10, jobs10 = plan_simulation(req_10)
            self.assertEqual(plan10["comparison_design"], "between_subject")
            self.assertEqual(jobs10["job_count"], 20)
            covered_variants = {vid for job in jobs10["jobs"] for vid in job["variant_map"].values()}
            self.assertEqual(len(covered_variants), 10)

            # Side-by-side mode with nested evaluations[] record format
            req_sbs = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "sbs-test",
                "title": "Side by Side Test",
                "channel": "landing_page",
                "comparison_design": "side_by_side",
                "panel_preset": "custom",
                "panel_size": 4,
                "panel_source": {"type": "inline", "description": "SaaS Founders"},
                "variants": [
                    {"variant_id": "lp-a", "label": "Hero A", "body": "Cut reporting time."},
                    {"variant_id": "lp-b", "label": "Hero B", "body": "Automate board decks in 5 minutes."},
                ],
            }
            _, jobs_sbs = plan_simulation(req_sbs, output_dir=run_dir)
            self.assertEqual(jobs_sbs["job_count"], 4)
            sbs_responses = []
            for job in jobs_sbs["jobs"]:
                blind = {canonical: option for option, canonical in job["variant_map"].items()}
                sbs_responses.append(
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": job["job_id"],
                        "round": 1,
                        "panelist_id": job["panelist"]["panelist_id"],
                        "scenario_id": "baseline",
                        "preferred_variant_id": blind["lp-b"],
                        "evaluations": [
                            {
                                "variant_id": blind["lp-a"],
                                "action": "bounce_at_hero",
                                "confidence": 4,
                                "dimensions": _make_dims("landing_page", 2),
                                "reaction_summary": "Too vague.",
                                "artifact_text": "Closing tab.",
                                "top_objection": "No specifics.",
                                "top_tip": "Name the deliverable.",
                            },
                            {
                                "variant_id": blind["lp-b"],
                                "action": "convert_now",
                                "confidence": 5,
                                "dimensions": _make_dims("landing_page", 5),
                                "reaction_summary": "Immediate clarity.",
                                "artifact_text": "Signing up now.",
                                "top_objection": "None",
                                "top_tip": "Keep pricing visible.",
                            },
                        ],
                    }
                )
            _write_jsonl(run_dir / "round1-responses.jsonl", sbs_responses)
            res_sbs = aggregate_simulation(run_dir)
            self.assertEqual(res_sbs["variant_comparison"]["winner_variant_id"], "lp-b")
            self.assertAlmostEqual(res_sbs["variant_comparison"]["winner_delta_pts"], 100.0, places=1)

    def test_cli_exit_codes_valid_and_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            req_path = run_dir / "simulation-request.json"
            req_path.write_text(
                json.dumps(
                    {
                        "schema_version": "content-simulation-request-v1",
                        "simulation_id": "cli-smoke",
                        "title": "CLI Smoke Test",
                        "channel": "email",
                        "panel_preset": "pulse",
                        "panel_source": {"type": "inline", "description": "Agency owners"},
                        "variants": [{"variant_id": "v1", "label": "Draft 1", "body": "Hello from SoundingRoom."}],
                    }
                ),
                encoding="utf-8",
            )

            p1 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "plan_simulation.py"), "--request", str(req_path), "--output-dir", str(run_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertIn("Planned model calls:", p1.stdout)

            jobs = json.loads((run_dir / "round1-jobs.json").read_text(encoding="utf-8"))["jobs"]
            _write_jsonl(
                run_dir / "round1-responses.jsonl",
                [
                    {
                        "schema_version": "content-simulation-round1-response-v1",
                        "job_id": jobs[0]["job_id"],
                        "round": 1,
                        "panelist_id": jobs[0]["panelist"]["panelist_id"],
                        "variant_id": jobs[0]["exposure"]["variant_id"],
                        "scenario_id": "baseline",
                        "action": "reply_or_book",
                        "confidence": 4,
                        "dimensions": _make_dims("email", 4),
                        "reaction_summary": "Relevant and crisp.",
                        "artifact_text": "Sure, send me two times Thursday.",
                        "top_objection": "None",
                        "top_tip": "Link to product documentation.",
                    }
                ],
            )

            p2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "aggregate_simulation.py"), "--run-dir", str(run_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)

            out_html = run_dir / "out.html"
            p3 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "render_simulation_html.py"), "--run-dir", str(run_dir), "--output", str(out_html)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr)
            self.assertTrue(out_html.exists())

            # Invalid channel should exit non-zero (2)
            bad_req = run_dir / "bad.json"
            bad_req.write_text(
                json.dumps(
                    {
                        "channel": "telepathy",
                        "panel_source": {"type": "inline", "description": "Anyone"},
                        "variants": [{"variant_id": "v1", "body": "Hi"}],
                    }
                ),
                encoding="utf-8",
            )
            p_bad = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "plan_simulation.py"), "--request", str(bad_req), "--output-dir", str(run_dir / "bad")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_bad.returncode, 2)
            self.assertIn("ERROR:", p_bad.stderr)

            # Invalid missing results file should exit non-zero (2)
            p_bad_render = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "render_simulation_html.py"), "--run-dir", str(run_dir / "missing")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p_bad_render.returncode, 2)
            self.assertIn("ERROR:", p_bad_render.stderr)

    def test_real_v3_fixture_and_synthesis_with_visual_asset(self) -> None:
        fixture_path = REPO_ROOT / "conformance" / "fixtures" / "audience-package-v3" / "approved-package-inputs.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        tier2 = fixture["bundles"]["tier_2"]

        # Valid 1x1 transparent PNG
        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
            b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            zip_path = run_dir / "audience-panel-package-v3.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("saved-audience-panel.json", json.dumps(tier2["panel"]))
                zf.writestr("panel-composition-plan.json", json.dumps(tier2["composition"]))

            img_path = run_dir / "pricing-table.png"
            img_path.write_bytes(tiny_png)

            req = {
                "schema_version": "content-simulation-request-v1",
                "simulation_id": "fixture-v3-visual",
                "title": "Operations Platform Pricing Table Diagnostic",
                "channel": "landing_page",
                "panel_preset": "pulse",
                "panel_source": {"type": "saved_panel_zip", "path": str(zip_path)},
                "variants": [
                    {
                        "variant_id": "pricing-v1",
                        "label": "3-Tier Pricing Table",
                        "body": "Starter $499/mo · Growth $1,299/mo · Enterprise Custom",
                        "assets": [
                            {
                                "asset_id": "pricing-img",
                                "path": str(img_path),
                                "media_type": "image/png",
                                "caption": "Pricing page screenshot",
                            }
                        ],
                    }
                ],
            }

            plan, jobs_doc = plan_simulation(req, output_dir=run_dir)
            self.assertEqual(plan["panel"]["panel_id"], "operations-leaders")
            self.assertEqual(plan["panel"]["grounded_profile_count"], 3)
            self.assertEqual(jobs_doc["job_count"], 3)
            self.assertTrue(plan["variants"][0]["assets"][0]["exists"])
            self.assertTrue(plan["variants"][0]["assets"][0]["content_hash"].startswith("sha256:"))

            r1 = [
                {
                    "schema_version": "content-simulation-round1-response-v1",
                    "job_id": job["job_id"],
                    "round": 1,
                    "panelist_id": job["panelist"]["panelist_id"],
                    "variant_id": job["exposure"]["variant_id"],
                    "scenario_id": "baseline",
                    "action": "convert_now" if idx == 0 else "check_pricing_or_proof",
                    "confidence": 4,
                    "dimensions": _make_dims("landing_page", 4),
                    "claim_ratings": {},
                    "reaction_summary": "Clear tiers; want to verify implementation timeline.",
                    "artifact_text": "Clicking to check customer proof before booking.",
                    "top_objection": "Needs implementation timeline beside Growth tier.",
                    "top_tip": "Add 30-day onboarding badge under Growth.",
                }
                for idx, job in enumerate(jobs_doc["jobs"])
            ]
            _write_jsonl(run_dir / "round1-responses.jsonl", r1)

            (run_dir / "synthesis.json").write_text(
                json.dumps(
                    {
                        "schema_version": "content-simulation-synthesis-v1",
                        "executive_headline": "33.3% converted immediately while 66.7% sought implementation proof.",
                        "executive_takeaway": "Operations leaders understood the pricing tiers but wanted onboarding clarity.",
                        "what_worked": ["Transparent 3-tier structure avoided hero bounce."],
                        "where_it_stalled": ["No implementation timeline next to Growth pricing."],
                        "recommended_edits": [
                            {
                                "priority": "high",
                                "target": "Growth tier card",
                                "change": "Add a 30-day rollout checklist badge.",
                                "expected_impact": "Converts proof-checkers into direct bookings.",
                            }
                        ],
                        "what_if_takeaway": None,
                        "ripple_takeaway": None,
                    }
                ),
                encoding="utf-8",
            )

            aggregate_simulation(run_dir)
            html_doc = render_simulation_html(run_dir)
            self.assertIn("33.3% converted immediately", html_doc)
            self.assertIn("Add a 30-day rollout checklist badge.", html_doc)
            self.assertIn("data:image/png;base64,", html_doc)

    def test_validation_errors(self) -> None:
        with self.assertRaises(SimulationError):
            plan_simulation(
                {
                    "channel": "email",
                    "panel_preset": "custom",
                    "panel_size": 0,
                    "panel_source": {"type": "inline", "description": "Test"},
                    "variants": [{"variant_id": "v1", "body": "Hello"}],
                }
            )
        with self.assertRaises(SimulationError):
            plan_simulation(
                {
                    "channel": "custom",
                    "custom_channel": {"actions": [{"id": "only_one", "label": "Only One", "polarity": "primary_goal"}]},
                    "panel_preset": "pulse",
                    "panel_source": {"type": "inline", "description": "Test"},
                    "variants": [{"variant_id": "v1", "body": "Hello"}],
                }
            )


class TestContentReviewRegressions(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.run_dir = Path(directory.name)
        self.request = {
            "channel": "landing_page", "panel_preset": "custom", "panel_size": 4,
            "panel_source": {"type": "inline", "description": "Agency clients"},
            "variants": [
                {"variant_id": "original", "label": "Original", "body": "Start here."},
                {"variant_id": "with-sandbox", "label": "With Sandbox", "body": "Try with sample data."},
            ],
        }

    def plan(self):
        self.plan_doc, jobs = plan_simulation(self.request, self.run_dir)
        return jobs["jobs"]

    def response(self, job, **changes):
        return {
            "job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"],
            "scenario_id": job["scenario"]["scenario_id"],
            "variant_id": job["exposure"].get("variant_id"),
            "action": self.plan_doc["channel"]["primary_goal_actions"][0],
            "dimensions": {d["id"]: 4 for d in self.plan_doc["channel"]["dimensions"]},
            "confidence": 4, "reaction_summary": "I would read more.",
            "artifact_text": "Can you send the details?",
            "collected_at": "2020-01-01T00:00:00Z",
            **changes,
        }

    def write_round1(self, rows):
        _write_jsonl(self.run_dir / "round1-responses.jsonl", rows)

    def payload(self, report):
        match = re.search(r'<script id="soundingroom-data" type="application/json">(.*?)</script>', report, re.S)
        self.assertIsNotNone(match)
        return match[1]

    def run_cli(self, script, *args):
        return subprocess.run(
            [sys.executable, str(script), *map(str, args)], capture_output=True, text=True, check=False,
        )

    def save_panel(self, panel):
        path = self.run_dir / "saved-audience-panel.json"
        path.write_text(json.dumps(panel), encoding="utf-8")
        self.request["panel_source"] = {"type": "saved_panel_json", "path": str(path)}
        return path

    def assert_panel_refused(self, path, message):
        # Supply the same saved-panel file to both public skill entry points.
        request = self.run_dir / "request.json"
        request.write_text(json.dumps(self.request), encoding="utf-8")
        content = self.run_cli(SCRIPTS_DIR / "plan_simulation.py", "--request", request, "--output-dir", self.run_dir)
        crisis = self.run_cli(
            REPO_ROOT / "skills/crisis-simulator/scripts/crisis_game_master.py",
            "init", "--state", self.run_dir / "crisis.json", "--brief", request, "--panel", path,
        )
        for result in (content, crisis):
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_embedded_json_roundtrips_escaped_html_and_line_separators(self):
        probe = "<!-- email note --></script><script data-example>\u2028\u2029"
        self.request["variants"][0]["body"] = probe + "End."
        jobs = self.plan()
        self.write_round1([self.response(job, artifact_text=probe + "End.") for job in jobs])
        aggregate_simulation(self.run_dir)
        raw = self.payload(render_simulation_html(self.run_dir))
        for unsafe in ("<!--", "</script", "<script", "\u2028", "\u2029"):
            self.assertNotIn(unsafe, raw)
        embedded = json.loads(raw)
        self.assertEqual(embedded["plan"]["variants"][0]["body"], probe + "End.")
        self.assertEqual(embedded["results"]["reactions"][0]["artifact_text"], probe + "End.")

    def test_round1_rejects_reused_jobs_and_wrong_assignment(self):
        for design in ("paired_isolated", "between_subject"):
            with self.subTest(design=design):
                self.request["comparison_design"] = design
                self.request["scenarios"] = [{"scenario_id": "baseline"}, {"scenario_id": "alternative"}]
                jobs = self.plan()
                first = jobs[0]
                row = self.response(first)
                unshown = next(vid for vid in ("original", "with-sandbox") if vid not in first["variant_map"].values())
                wrong_panelist = next(j["panelist"]["panelist_id"] for j in jobs if j["panelist"] != first["panelist"])
                self.write_round1([
                    row, dict(row), dict(row, variant_id=unshown),
                    dict(row, panelist_id=wrong_panelist), dict(row, scenario_id="alternative"),
                ])
                result = aggregate_simulation(self.run_dir)
                self.assertEqual(result["counts"]["accepted_round1_records"], 1)
                self.assertEqual(result["counts"]["rejected_round1_records"], 4)
                self.assertIn("Duplicate", result["rejected_round1_details"][0]["reason"])
                for item in result["rejected_round1_details"][1:]:
                    self.assertIn("assigned to", item["reason"])

    def test_ripple_rejects_duplicate_unknown_and_mismatched_jobs(self):
        self.request["ripple"] = {"enabled": True}
        self.request["scenarios"] = [{"scenario_id": "baseline"}, {"scenario_id": "alternative"}]
        self.write_round1([self.response(job) for job in self.plan()])
        jobs = build_ripple_jobs(self.run_dir)["jobs"]
        rows = [{
            "job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"],
            "variant_id": job["exposure"]["variant_id"], "scenario_id": job["scenario"]["scenario_id"],
            "round2_action": "convert_now",
        } for job in jobs]
        first = rows[0]
        wrong_action = "bounce_at_hero"
        wrong_scenario = "baseline" if first["scenario_id"] == "alternative" else "alternative"
        _write_jsonl(self.run_dir / "round2-responses.jsonl", [
            dict(first, job_id="not-assigned", round2_action=wrong_action),
            dict(first, variant_id="original", round2_action=wrong_action),
            dict(first, panelist_id=rows[1]["panelist_id"], round2_action=wrong_action),
            dict(first, scenario_id=wrong_scenario, round2_action=wrong_action),
            *rows, dict(first, round2_action=wrong_action),
        ])
        result = aggregate_simulation(self.run_dir)
        self.assertEqual(result["counts"]["planned_round2_jobs"], len(jobs))
        self.assertEqual(result["counts"]["accepted_round2_records"], len(jobs))
        self.assertEqual(result["counts"]["rejected_round2_records"], 5)
        self.assertEqual(sum(c["n_paired"] for c in result["ripple_analysis"]["cells"]), len(jobs))
        self.assertTrue(all(row["round2"]["round2_action"] == "convert_now" for row in result["reactions"]))

    def test_ripple_never_shows_panelists_their_own_seed(self):
        self.request["variants"] = self.request["variants"][:1]
        self.request["ripple"] = {"enabled": True, "positive_seeds": 1, "critical_seeds": 1}
        self.write_round1([
            self.response(job, action="convert_now" if index < 2 else "bounce_at_hero", confidence=5)
            for index, job in enumerate(self.plan())
        ])
        ripple = build_ripple_jobs(self.run_dir)
        jobs = ripple["jobs"]
        self.assertEqual(len(jobs), 4)
        for job in jobs:
            thread = job["public_thread_context"]
            self.assertEqual(len(thread["supportive_replies"]), 1)
            self.assertEqual(len(thread["critical_replies"]), 1)
            for seed in thread["supportive_replies"] + thread["critical_replies"]:
                self.assertNotEqual(seed["panelist_id"], job["panelist"]["panelist_id"])

        self.write_round1([self.response(self.plan()[0])])
        ripple = build_ripple_jobs(self.run_dir)
        self.assertEqual(ripple["seeds_by_cell"]["original::baseline"],
                         {"supportive_replies": [], "critical_replies": []})

    def test_exposure_uses_only_blind_ids_and_aggregation_restores_variant_ids(self):
        for design in ("paired_isolated", "between_subject", "side_by_side"):
            self.request["comparison_design"] = design
            rows = []
            for job in self.plan():
                exposure = job["exposure"]
                visible = json.dumps(exposure)
                self.assertNotIn("with-sandbox", visible)
                self.assertNotIn("With Sandbox", visible)
                for item in exposure.get("items", [exposure]):
                    rows.append(self.response(job, variant_id=item["variant_id"]))
            self.write_round1(rows)
            result = aggregate_simulation(self.run_dir)
            self.assertIn("with-sandbox", {r["variant_id"] for r in result["reactions"]})

    def test_shareable_plan_omits_asset_paths_and_private_profiles(self):
        path = self.run_dir / "local-only-image.png"
        path.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jYBcAAAAASUVORK5CYII="
        ))
        self.request["variants"][0]["assets"] = [{"path": str(path), "caption": "Diagram"}]
        self.request["panel_source"]["profiles"] = [
            {"role_context": "Buyer", "decision_context": "Private marker for profile internals"}
        ]
        self.write_round1([self.response(job) for job in self.plan()])
        aggregate_simulation(self.run_dir)
        report = render_simulation_html(self.run_dir)
        self.assertIn("data:image/png;base64,", report)
        self.assertNotIn(str(path), report)
        self.assertNotIn(str(path.resolve()), report)
        self.assertNotIn("Private marker for profile internals", report)
        self.assertNotIn("panel", json.loads(self.payload(report))["plan"])

    def test_text_file_as_image_is_rejected_and_never_embedded(self):
        path = self.run_dir / "not-an-image.png"
        text = b"this is plain text that must not be embedded"
        path.write_bytes(text)
        self.request["variants"][0]["assets"] = [{"path": str(path), "media_type": "image/png"}]
        with self.assertRaisesRegex(SimulationError, "must be a PNG, JPEG, GIF, or WebP"):
            self.plan()
        # Simulate a previously accepted plan or a file replaced after planning.
        self.request["variants"][0].pop("assets")
        self.write_round1([self.response(job) for job in self.plan()])
        self.plan_doc["variants"][0]["assets"] = [{"path": str(path), "media_type": "image/png"}]
        (self.run_dir / "simulation-plan.json").write_text(json.dumps(self.plan_doc), encoding="utf-8")
        aggregate_simulation(self.run_dir)
        report = render_simulation_html(self.run_dir)
        self.assertNotIn(base64.b64encode(text).decode(), report)
        self.assertNotIn("data:image/png;base64,", report)

    def test_reactions_csv_prefixes_formula_like_artifacts(self):
        formulas = ['=HYPERLINK("https://example.invalid","demo")', "+1+1", "-2", "@SUM(A1)"]
        jobs = self.plan()
        self.write_round1([self.response(job, artifact_text=artifact) for job, artifact in zip(jobs, formulas)])
        aggregate_simulation(self.run_dir)
        payload = json.loads(self.payload(render_simulation_html(self.run_dir)))
        cells = list(csv.DictReader(io.StringIO(payload["reactions_csv"])))
        self.assertEqual([cell["artifact_text"] for cell in cells], ["'" + value for value in formulas])

    def test_comparison_does_not_compute_delta_for_unobserved_segment(self):
        self.request["panel_source"]["segments"] = [{"segment_id": "a"}, {"segment_id": "b"}]
        jobs = self.plan()
        self.write_round1([
            self.response(job) for job in jobs
            if job["panelist"]["segment_id"] == "a" or "with-sandbox" in job["variant_map"].values()
        ])
        result = aggregate_simulation(self.run_dir)
        entry = next(row for row in result["variant_comparison"]["ranked_variants"] if not row["is_baseline"])
        segment = next(row for row in entry["segment_deltas"] if row["segment_id"] == "b")
        self.assertIsNone(segment["baseline_primary_goal_pct"])
        self.assertEqual(segment["comparison_primary_goal_pct"], 100)
        self.assertIsNone(segment["delta_primary_goal_pts"])

    def test_between_subject_balances_interleaved_segments_and_profiles(self):
        panel = _sample_saved_panel_v3(4)
        profiles = panel["grounded_context_profiles"]
        panel["grounded_context_profiles"] = [profiles[0], profiles[2], profiles[1], profiles[3]]
        for segment in panel["segments"]:
            segment["study_weight"] = 0.5
        self.save_panel(panel)
        self.request.update(panel_size=12, comparison_design="between_subject")
        jobs = self.plan()
        by_segment, by_profile = {}, {}
        for job in jobs:
            panelist = job["panelist"]
            variant = next(iter(job["variant_map"].values()))
            by_segment.setdefault(panelist["segment_id"], Counter())[variant] += 1
            by_profile.setdefault(panelist["grounded_profile_id"], Counter())[variant] += 1
        self.assertEqual(len(by_segment), 2)
        for counts in by_segment.values():
            self.assertEqual(counts, {"original": 3, "with-sandbox": 3})
        for counts in by_profile.values():
            self.assertEqual(sorted(counts.values()), [1, 2])

    def test_winner_withheld_when_partial_or_empty_baseline(self):
        self.request["panel_size"] = 10
        jobs = self.plan()
        for baseline_n in (1, 0):
            with self.subTest(baseline_n=baseline_n):
                baseline = [self.response(job) for job in jobs if "original" in job["variant_map"].values()]
                comparison = [self.response(job) for job in jobs if "with-sandbox" in job["variant_map"].values()]
                self.write_round1(comparison + baseline[:baseline_n])
                vc = aggregate_simulation(self.run_dir)["variant_comparison"]
                self.assertEqual(vc["winner_status"], "incomplete")
                self.assertIsNone(vc["winner_variant_id"])
                self.assertIn("80%", vc["winner_explanation"])
                self.assertEqual(vc["coverage"][0]["accepted"], baseline_n)
                report = render_simulation_html(self.run_dir)
                self.assertIn("Variant comparison incomplete", report)
                self.assertNotIn(">Top Performer<", report)
                result = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", "--run-dir", self.run_dir)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("Single-asset result", result.stdout)

        with self.subTest("Baseline wins without redundant headline deltas"):
            baseline = [self.response(job) for job in jobs if "original" in job["variant_map"].values()]
            challenger = [
                self.response(job, action="bounce_at_hero")
                for job in jobs if "with-sandbox" in job["variant_map"].values()
            ]
            self.write_round1(baseline + challenger)
            result = aggregate_simulation(self.run_dir)
            self.assertEqual(result["variant_comparison"]["winner_variant_id"], "original")
            report = render_simulation_html(self.run_dir)
            cards = re.search(r'<section class="kpi-grid".*?</section>', report, re.S).group()
            self.assertNotIn("vs. baseline", cards)
            self.assertIn('class="kpi-value kpi-neg"', cards)

    def test_side_by_side_displays_one_preference_and_verbatim_reason_per_job(self):
        self.request["comparison_design"] = "side_by_side"
        nested_rows = []
        for index, job in enumerate(self.plan()):
            inverse = {variant: option for option, variant in job["variant_map"].items()}
            reason = "The side-by-side proof made it easier to decide." if index else "The original was more direct."
            nested_rows.append({
                "job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"], "scenario_id": "baseline",
                "preferred_variant_id": inverse["with-sandbox" if index else "original"],
                "preference_reason": reason,
                "evaluations": [self.response(job, variant_id=opt) for opt in job["exposure"]["shown_order"]],
            })
        self.write_round1(nested_rows)
        aggregate_simulation(self.run_dir)
        stored = json.loads((self.run_dir / "simulation-results.json").read_text(encoding="utf-8"))
        summary = stored["side_by_side_preferences"][0]
        self.assertEqual(summary["n"], 4)
        self.assertEqual([(v["count"], v["share"]) for v in summary["variants"]], [(1, 0.25), (3, 0.75)])
        report = render_simulation_html(self.run_dir)
        self.assertIn("With Sandbox · 3 of 4 (75.0%)", report)
        for quote in summary["quotes"]:
            self.assertIn(f"“{quote['preference_reason']}”", report)
        self.assertEqual([q["preference_reason"] for q in summary["quotes"]],
                         [row["preference_reason"] for row in nested_rows])

        with self.subTest("One deterministic tail candidate is shared across all side-by-side evaluations"):
            request_file = self.run_dir / "request.json"
            request_file.write_text(json.dumps(self.request), encoding="utf-8")
            planned = self.run_cli(
                SCRIPTS_DIR / "plan_simulation.py", "--request", request_file,
                "--output-dir", self.run_dir, "--sampling-mode", "verbalized_tail",
            )
            self.assertEqual(planned.returncode, 0, planned.stderr)
            jobs = json.loads((self.run_dir / "round1-jobs.json").read_text())["jobs"]
            self.assertIn("five distinct", jobs[0]["sampling_instruction"])
            self.assertIn("0.10", jobs[0]["sampling_instruction"])
            alternatives = [
                {"probability": 0.45, "response": {"preference_reason": "Modal"}},
                {"probability": 0.10, "response": {"preference_reason": "One tail"}},
                {"probability": 0.04, "response": {"preference_reason": "Another tail"}},
            ]
            draws = {sample_verbalized_candidate(alternatives, seed, mode="verbalized_tail")["response"]["preference_reason"]
                     for seed in range(20)}
            self.assertEqual(draws, {"One tail", "Another tail"})
            self.assertEqual(sample_verbalized_candidate(alternatives, 7),
                             sample_verbalized_candidate(alternatives, 7))
            self.assertEqual(sample_verbalized_candidate(alternatives[:1], 7), alternatives[0])
            candidate_rows = []
            for row in nested_rows:
                outcome = {
                    key: row[key] for key in ("evaluations", "preferred_variant_id", "preference_reason")
                }
                candidate_rows.append({
                    key: value for key, value in row.items() if key not in outcome
                } | {"candidates": [alternatives[0], {"probability": 0.09, "response": outcome}]})
            self.write_round1(candidate_rows)
            result = aggregate_simulation(self.run_dir)
            self.assertEqual(result["side_by_side_preferences"], stored["side_by_side_preferences"])
            self.assertEqual(result["cells"], stored["cells"])

    def test_all_three_skills_require_explicit_saved_panel_privacy_confirmation(self):
        from conformance.test_ask_the_panel import create_plan

        for governance in (None, {}, *({"privacy_confirmation": {"confirmed": value}}
                                      for value in (None, "false", False))):
            with self.subTest(governance=governance):
                panel = _sample_saved_panel_v3()
                if governance is None:
                    panel.pop("governance")
                else:
                    panel["governance"] = governance
                self.assert_panel_refused(self.save_panel(panel), "lacks privacy confirmation")
                with self.assertRaisesRegex(ValueError, "lacks privacy confirmation"):
                    create_plan({"question": "What is clear?"}, panel)

    def test_jsonl_preserves_unicode_line_separators_inside_strings(self):
        text = "First\u2028Second\u2029Third\x85Fourth"
        self.write_round1([{"artifact_text": text}, {"artifact_text": "Next row"}])
        self.assertEqual(read_jsonl(self.run_dir / "round1-responses.jsonl"),
                         [{"artifact_text": text}, {"artifact_text": "Next row"}])

    def test_objection_filter_preserves_real_sentences_starting_with_none(self):
        objection = "None of the proof is specific to hospitals"
        self.request["variants"] = self.request["variants"][:1]
        values = [objection, "None.", "N/A.", "None — ready to act", "No.", "None, ready", "None: ready",
                  "None. Ready.", "None - ready"]
        self.request["panel_size"] = len(values)
        self.write_round1([
            self.response(job, top_objection=value) for job, value in zip(self.plan(), values)
        ])
        cell = aggregate_simulation(self.run_dir)["cells"][0]
        self.assertEqual([row["text"] for row in cell["top_objections"]], [objection])

    def test_both_skills_reject_unknown_saved_profile_segment(self):
        panel = _sample_saved_panel_v3()
        panel["grounded_context_profiles"][0]["segment_id"] = "unknown-segment"
        self.assert_panel_refused(self.save_panel(panel), "unknown segment_id 'unknown-segment'")

    def test_panel_weights_reject_zero_and_negative_values(self):
        for weight in (0, -0.25):
            with self.subTest(weight=weight):
                self.request["panel_source"]["profiles"] = [{"weight": weight}]
                with self.assertRaisesRegex(ValueError, "weight must be .* greater than zero"):
                    self.plan()
                panel = _sample_saved_panel_v3()
                panel["segments"][0]["study_weight"] = weight
                self.save_panel(panel)
                with self.assertRaisesRegex(ValueError, "weight must be .* greater than zero"):
                    self.plan()
                self.request["panel_source"] = {"type": "inline"}

    def test_cli_reports_bad_seed_weight_and_ripple_confidence(self):
        request = self.run_dir / "request.json"
        script = SCRIPTS_DIR / "plan_simulation.py"
        for changes in ({"seed": "not-a-seed"}, {"panel_source": {"type": "inline", "profiles": [{"weight": "bad"}]}}):
            request.write_text(json.dumps({**self.request, **changes}), encoding="utf-8")
            proc = self.run_cli(script, "--request", request, "--output-dir", self.run_dir)
            self.assertEqual(proc.returncode, 2)
            self.assertTrue(proc.stderr.startswith("ERROR: "))
            self.assertNotIn("Traceback", proc.stderr)
        jobs = self.plan()
        self.write_round1([self.response(jobs[0], confidence="bad"), self.response(jobs[1])])
        proc = self.run_cli(script, "--ripple-from", self.run_dir, "--output-dir", self.run_dir)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ERROR: confidence", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_ripple_shift_uses_overridden_primary_goal(self):
        self.request["variants"] = self.request["variants"][:1]
        self.request["primary_goal_actions"] = ["check_pricing_or_proof"]
        self.write_round1([
            self.response(job, action="check_pricing_or_proof" if index % 2 else "convert_now")
            for index, job in enumerate(self.plan())
        ])
        jobs = build_ripple_jobs(self.run_dir)["jobs"]
        end_actions = ["check_pricing_or_proof", "convert_now", "convert_now", "check_pricing_or_proof"]
        _write_jsonl(self.run_dir / "round2-responses.jsonl", [{
            "job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"],
            "variant_id": job["exposure"]["variant_id"], "scenario_id": "baseline", "round2_action": action,
        } for job, action in zip(jobs, end_actions)])
        result = aggregate_simulation(self.run_dir)
        shifts = [row["round2"]["deterministic_shift"] for row in result["reactions"]]
        self.assertEqual(shifts, ["shifted_positive", "shifted_negative", "held_firm", "held_firm"])

    def test_html_declares_offline_content_security_policy(self):
        self.write_round1([self.response(job) for job in self.plan()])
        aggregate_simulation(self.run_dir)
        report = render_simulation_html(self.run_dir)
        self.assertIn(
            """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'">""",
            report,
        )


        with self.subTest("Quality alert is conditional and omits worker inputs from downloads"):
            self.request["variants"] = self.request["variants"][:1]
            self.request["panel_size"] = 6
            self.request["panel_source"]["profiles"] = [{
                "voice_samples": ["voice marker"],
                "contradictions": ["tension marker"],
                "private_constraints": ["constraint marker"],
            }]
            jobs = self.plan()
            for field, marker in (("voice_samples", "voice marker"), ("contradictions", "tension marker"),
                                  ("private_constraints", "constraint marker")):
                self.assertEqual(jobs[0]["panelist"][field], [marker])
            varied = [
                "I want to see how the pilot handles payroll.",
                "Two approval steps could bog down our night shift.",
                "The screenshot tells me enough to start today.",
                "Our vendor already includes a spare scanner.",
                "The export might save at least an hour on Monday.",
                "Show me whether a guest can leave comments.",
            ]
            self.write_round1([
                self.response(job, reaction_summary=text, artifact_text=text)
                for job, text in zip(jobs, varied)
            ])
            natural = aggregate_simulation(self.run_dir)
            self.assertEqual(natural["response_quality"]["warnings"], [])
            self.assertNotIn('class="quality-alert"', render_simulation_html(self.run_dir))
            repeated = "This compelling value proposition delivers seamless integration."
            self.write_round1([
                self.response(job, reaction_summary=repeated, artifact_text=repeated,
                              dimensions=_make_dims("landing_page", 5), private_constraints=["constraint marker"])
                for job in jobs
            ])
            flagged = aggregate_simulation(self.run_dir)["response_quality"]
            self.assertEqual(set(flagged["warnings"]), {"repeated_reactions", "cliche_concentration", "positive_collapse"})
            self.assertEqual(flagged["max_top_box_share"], 1)
            self.assertLess(flagged["distinct_2"], natural["response_quality"]["distinct_2"])
            readout = render_simulation_html(self.run_dir)
            self.assertIn('class="quality-alert"', readout)
            self.assertNotIn("constraint marker", readout)

    def test_what_if_withholds_deltas_below_eighty_percent_coverage(self):
        self.request.update(panel_size=10, variants=self.request["variants"][:1],
                            scenarios=[{"scenario_id": "baseline"}, {"scenario_id": "alternate"}])
        jobs = self.plan()
        baseline = [self.response(job, action="bounce_at_hero") for job in jobs
                    if job["scenario"]["scenario_id"] == "baseline"]
        alternate = [self.response(job) for job in jobs if job["scenario"]["scenario_id"] == "alternate"]
        for base_n, alternate_n in ((10, 1), (10, 0), (0, 10), (7, 10), (10, 8)):
            with self.subTest(baseline=base_n, alternate=alternate_n):
                self.write_round1(baseline[:base_n] + alternate[:alternate_n])
                result = aggregate_simulation(self.run_dir)["what_if_comparisons"][0]
                self.assertEqual(result["coverage"]["scenario"]["accepted"], alternate_n)
                self.assertEqual(result["coverage"]["scenario"]["planned"], 10)
                if base_n == 10 and alternate_n == 8:
                    self.assertEqual(result["comparison_status"], "complete")
                    self.assertEqual(result["delta_primary_goal_pts"], 100)
                else:
                    self.assertEqual(result["comparison_status"], "incomplete")
                    self.assertIsNone(result["delta_primary_goal_pts"])
                    self.assertIsNone(result["paired_shifts"])
                    report = render_simulation_html(self.run_dir)
                    self.assertIn("Scenario comparison incomplete.", report)
                    self.assertNotIn("+100.0 pts", report)

    def test_segment_profile_table_prefers_baseline_on_incomplete_comparison(self):
        self.request["variants"][1]["is_baseline"] = True
        jobs = self.plan()
        comparison = [self.response(job, action="convert_now") for job in jobs
                      if "original" in job["variant_map"].values()]
        baseline = [self.response(job, action="bounce_at_hero") for job in jobs
                    if "with-sandbox" in job["variant_map"].values()]
        self.write_round1(comparison + baseline[:1])
        result = aggregate_simulation(self.run_dir)
        self.assertEqual(result["cells"][0]["variant_id"], "original")
        self.assertIsNone(result["variant_comparison"]["winner_variant_id"])
        report = render_simulation_html(self.run_dir)
        segments = report.split('id="tab-segments"', 1)[1].split('id="tab-reactions"', 1)[0]
        self.assertIn("Bounce at Hero", segments)
        self.assertNotIn("Convert Now</span></td>", segments)

    def test_paired_round_one_ranks_overridden_goal_first(self):
        self.request["primary_goal_actions"] = ["check_pricing_or_proof"]
        jobs = self.plan()
        self.write_round1([
            self.response(job, action="convert_now" if "original" in job["variant_map"].values()
                          else "check_pricing_or_proof")
            for job in jobs
        ])
        result = aggregate_simulation(self.run_dir)
        comparison = next(row for row in result["variant_comparison"]["ranked_variants"] if not row["is_baseline"])
        paired = comparison["paired_shifts"]
        self.assertEqual(paired["upgraded_to_goal"], 4)
        self.assertEqual(paired["improved_ladder"], 4)
        self.assertEqual(paired["worsened_ladder"], 0)

    def test_malformed_run_files_exit_cleanly(self):
        self.write_round1([self.response(job) for job in self.plan()])
        aggregate_simulation(self.run_dir)
        for filename, damage, scripts in (
            ("round1-responses.jsonl", b"\xff", ("aggregate_simulation.py", "render_simulation_html.py")),
            ("round1-responses.jsonl", b"{bad json", ("aggregate_simulation.py", "render_simulation_html.py")),
            ("round1-responses.jsonl", b'{"confidence":NaN}', ("aggregate_simulation.py", "render_simulation_html.py")),
            ("simulation-plan.json", b"{}", ("aggregate_simulation.py", "render_simulation_html.py")),
            ("round1-jobs.json", b"{}", ("aggregate_simulation.py", "render_simulation_html.py")),
            ("simulation-results.json", b"{}", ("render_simulation_html.py",)),
        ):
            path = self.run_dir / filename
            original = path.read_bytes()
            try:
                path.write_bytes(damage)
                for script in scripts:
                    with self.subTest(filename=filename, script=script, damage=damage):
                        proc = self.run_cli(SCRIPTS_DIR / script, "--run-dir", self.run_dir)
                        self.assertEqual(proc.returncode, 2, proc.stderr)
                        self.assertTrue(proc.stderr.startswith("ERROR: "))
                        self.assertNotIn("Traceback", proc.stderr)
            finally:
                path.write_bytes(original)

    def test_download_resolves_blind_ids_in_both_rounds_without_private_fields(self):
        jobs = self.plan()
        self.write_round1([self.response(job) for job in jobs])
        r2_jobs = build_ripple_jobs(self.run_dir)["jobs"]
        _write_jsonl(self.run_dir / "round2-responses.jsonl", [
            {"job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"],
             "variant_id": job["exposure"]["variant_id"], "scenario_id": "baseline", "round2_action": "convert_now"}
            for job in r2_jobs
        ])
        aggregate_simulation(self.run_dir)
        report = render_simulation_html(self.run_dir)
        self.assertIn('data-dl="lookup"', report)
        payload = json.loads(self.payload(report))
        lookup = payload["response_lookup"]
        for number, jobs in ((1, jobs), (2, r2_jobs)):
            mapping = lookup["rounds"][str(number)]
            raw_rows = [json.loads(line) for line in payload[f"round{number}_jsonl"].split("\n") if line]
            by_job = {job["job_id"]: job["variant_map"] for job in jobs}
            for row in raw_rows:
                source = by_job[row["job_id"]]
                self.assertEqual(mapping[row["job_id"]], {"variant_map": source})
                self.assertEqual(mapping[row["job_id"]]["variant_map"][row["variant_id"]], source[row["variant_id"]])
        self.assertNotIn(str(self.run_dir), json.dumps(lookup))

    def test_dropped_side_by_side_preferences_report_unknown_ids_and_inconsistent_reasons(self):
        self.request["comparison_design"] = "side_by_side"
        records = []
        for index, job in enumerate(self.plan()):
            options = job["exposure"]["shown_order"]
            for option in options:
                records.append(self.response(job, variant_id=option,
                    preferred_variant_id="not-shown" if index == 0 else options[0],
                    preference_reason=option if index == 1 else "Clear proof.",
                ))
        self.write_round1(records)
        result = aggregate_simulation(self.run_dir)
        self.assertEqual(result["side_by_side_preferences"][0]["n"], 2)
        self.assertEqual(result["dropped_side_by_side_preferences"], 2)
        self.assertEqual(result["dropped_side_by_side_preference_reasons"],
                         {"unknown_preferred_variant_id": 1, "inconsistent_preference_or_reason": 1})

    def test_cli_summarizes_ripple_rejections_when_jobs_are_missing(self):
        jobs = self.plan()
        self.write_round1([self.response(job) for job in jobs])
        _write_jsonl(self.run_dir / "round2-responses.jsonl", [{"job_id": "r2-0001"}, {"job_id": "r2-0002"}])
        proc = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", "--run-dir", self.run_dir)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Round-2: 0 accepted / 2 rejected", proc.stdout)
        self.assertIn("Missing round2-ripple-jobs.json (2)", proc.stdout)
        result = json.loads((self.run_dir / "simulation-results.json").read_text())
        self.assertEqual(result["rejected_round2_reasons"], {"Missing round2-ripple-jobs.json": 2})

    def test_claim_aliases_stay_blind_and_scores_use_canonical_claim_keys(self):
        claim = "with-sandbox-proof"
        self.request["variants"][1]["claims"] = [{"claim_id": claim, "text": "Five agencies finished sooner."}]
        jobs = self.plan()
        for job in jobs:
            self.assertNotIn(claim, json.dumps(job["exposure"]))
        self.write_round1([self.response(job, claim_ratings={"claim-1": 4}) for job in jobs])
        result = aggregate_simulation(self.run_dir)
        cell = next(cell for cell in result["cells"] if cell["variant_id"] == "with-sandbox")
        self.assertEqual(list(cell["claim_means"]), [claim])
        self.assertEqual(cell["claim_means"][claim]["mean"], 4)
        for job in build_ripple_jobs(self.run_dir)["jobs"]:
            self.assertNotIn(claim, json.dumps(job["exposure"]))

    def test_ripple_contract_matches_job_id_and_peer_seed_provenance(self):
        self.request["variants"] = self.request["variants"][:1]
        self.write_round1([self.response(job) for job in self.plan()])
        ripple = build_ripple_jobs(self.run_dir)
        contract = (SKILL_DIR / "references/contracts.md").read_text(encoding="utf-8")
        section = contract.split("## 5.", 1)[1].split("## 6.", 1)[0]
        self.assertIn('"job_id": "r2-0001"', section)
        self.assertIn("panelist_id", section)
        for index, job in enumerate(ripple["jobs"], start=1):
            self.assertEqual(job["job_id"], f"r2-{index:04d}")
            for seed in job["public_thread_context"]["supportive_replies"]:
                self.assertEqual(seed["seed_id"], f"r1-seed-{seed['panelist_id']}")

    def test_planning_rejects_a_nonexistent_visual_asset(self):
        self.request["variants"][0]["assets"] = [{"path": str(self.run_dir / "missing.png")}]
        with self.assertRaisesRegex(SimulationError, "Visual asset file not found"):
            self.plan()
        self.assertFalse((self.run_dir / "round1-jobs.json").exists())

    def add_visual(self, variant=0, *, condition=None, target="Starter price and sandbox button"):
        assets = self.request["variants"][variant].setdefault("assets", [])
        original = self.run_dir / f"original-{variant}-{len(assets)}.png"
        original.write_bytes(_fixture_png())
        assets.append({"path": str(original), "caption": "HarborOps pricing page"})
        self.request["variants"][variant]["intended_attention_target"] = target
        if condition is not None:
            self.request["variants"][variant]["saliency_condition"] = condition
        return original

    def run_saliency(self, *args, with_responses=True):
        default = ["--responses", self.run_dir / "round1-responses.jsonl"] if with_responses else []
        return self.run_cli(
            SCRIPTS_DIR / "run_content_saliency.py", "--plan", self.run_dir / "simulation-plan.json", *default, *args
        )

    def import_saliency(self, *selectors):
        overlay = self.run_dir / "heatmap.png"
        overlay.write_bytes(_fixture_png((223, 77, 48)))
        args = [arg for selector in selectors or ("original",) for arg in ("--overlay", f"{selector}={overlay}")]
        proc = self.run_saliency("--provider", "imported_heatmap", *args)
        self.assertEqual(proc.returncode, 0, (proc.stdout, proc.stderr))
        return Path(json.loads(proc.stdout)["index_path"])

    def test_attention_plan_defaults_and_no_worker_leakage(self):
        original = self.add_visual()
        self.add_visual(1, condition=1, target="Offer detail")
        self.request["ripple"] = {"enabled": True}
        for channel in (*CHANNEL_CATALOG, "custom"):
            with self.subTest(channel=channel):
                self.request["channel"] = channel
                self.request["custom_channel"] = {
                    "actions": [
                        {"id": "continue", "label": "Continue", "polarity": "primary_goal"},
                        {"id": "skip", "label": "Skip", "polarity": "negative"},
                    ]
                }
                self.write_round1([self.response(job) for job in self.plan()])
                first, second = self.plan_doc["variants"]
                self.assertEqual(first["assets"][0]["media_sha256"], sha256_bytes(original.read_bytes()))
                self.assertEqual(first["saliency_condition"], 2 if channel == "social_and_pr" else 3)
                self.assertEqual(second["saliency_condition"], 1)
                self.assertEqual(first["intended_attention_target"], "Starter price and sandbox button")
                ripple = build_ripple_jobs(self.run_dir)
                self.assertTrue(ripple["jobs"])
                for filename in ("round1-jobs.json", "round2-ripple-jobs.json"):
                    packets = (self.run_dir / filename).read_text()
                    for private in ("Starter price and sandbox button", "Offer detail", "intended_attention_target",
                                    "saliency_condition", "overlay_sha256", "media_sha256", original.name):
                        self.assertNotIn(private, packets)
        for condition in (True, 1.0, "3", -1, 4):
            with self.subTest(condition=condition):
                self.request["variants"][0]["saliency_condition"] = condition
                with self.assertRaisesRegex(SimulationError, "saliency_condition"):
                    self.plan()

    def test_imported_saliency_matches_multiple_visuals_and_legacy_plan_hash(self):
        originals = [self.add_visual(), self.add_visual(), self.add_visual(1, condition=2)]
        self.write_round1([self.response(job) for job in self.plan()])
        old = self.plan_doc["variants"][0]
        old.pop("saliency_condition")
        old.pop("intended_attention_target")
        for asset in old["assets"]:
            asset.pop("media_sha256")
        (self.run_dir / "simulation-plan.json").write_text(json.dumps(self.plan_doc))
        index = json.loads(self.import_saliency("original", "original:2", "with-sandbox").read_text())
        self.assertEqual(index["provider"], "imported_heatmap")
        self.assertEqual([entry["asset_position"] for entry in index["entries"]], [1, 2, 1])
        self.assertEqual([entry["condition_label"] for entry in index["entries"]],
                         ["user_interface", "user_interface", "e_commercial"])
        self.assertIsNone(index["entries"][0]["intended_attention_target"])
        for original, entry in zip(originals, index["entries"]):
            self.assertEqual(entry["original_sha256"], sha256_bytes(original.read_bytes()))
            self.assertEqual(entry["overlay_sha256"], sha256_bytes(Path(entry["overlay_path"]).read_bytes()))

    def test_saliency_runner_blocks_missing_corrupt_wrong_size_and_early_imports(self):
        self.add_visual()
        rows = [self.response(job) for job in self.plan()]
        self.write_round1(rows)
        overlay = self.run_dir / "heatmap.png"
        for data, expected in ((None, "Missing --overlay"),
                               (_fixture_png()[:24], "Invalid PNG"),
                               (_fixture_png(width=13), "dimensions must match")):
            with self.subTest(expected=expected):
                args = []
                if data is not None:
                    overlay.write_bytes(data)
                    args = ["--overlay", f"original={overlay}"]
                result = self.run_saliency("--provider", "imported_heatmap", *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, json.loads(result.stdout)["reason"])
                self.assertFalse((self.run_dir / "saliency-index.json").exists())
        response_path = self.run_dir / "responses-extra.jsonl"
        _write_jsonl(response_path, [{"collected_at": "2020-01-01T00:00:00Z",
                                     "evaluations": [{"completed_at": "2999-01-01T00:00:00+00:00"}]}])
        result = self.run_saliency("--provider", "imported_heatmap", "--overlay", f"original={overlay}",
                                   "--responses", response_path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("later than every reaction", json.loads(result.stdout)["reason"])

    def test_sum_saliency_runner_uses_sibling_wrapper_and_reports_failures(self):
        self.add_visual(condition=0)
        self.write_round1([self.response(job) for job in self.plan()])
        fake_sum = self.run_dir / "sum-checkout"
        proc = self.run_saliency("--provider", "sum", "--sum-repo", fake_sum)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("SUM inference.py not found", json.loads(proc.stdout)["reason"])
        fake_sum.mkdir()
        inference = fake_sum / "inference.py"
        inference.write_text(
            "import argparse\nfrom pathlib import Path\n"
            "p = argparse.ArgumentParser()\n"
            "for key in ('img_path', 'output_path', 'condition', 'heat_map_type', 'from_pretrained'):\n"
            "    p.add_argument('--' + key, required=True)\n"
            "a = p.parse_args()\n"
            "assert (a.condition, a.heat_map_type, a.from_pretrained) == ('0', 'Overlay', 'test-model')\n"
            f"assert Path(a.img_path).read_bytes() == {_fixture_png()!r}\n"
            "for suffix in ('saliencymap', 'overlay'):\n"
            f"    (Path(a.output_path) / f'original_{{suffix}}.png').write_bytes({_fixture_png((249, 45, 23))!r})\n"
        )
        with patch.dict("os.environ", {"SOUNDINGROOM_SUM_REPO": str(fake_sum), "SUM_REPO": ""}):
            proc = self.run_saliency("--provider", "sum", "--from-pretrained", "test-model")
        self.assertEqual(proc.returncode, 0, (proc.stdout, proc.stderr))
        index = Path(json.loads(proc.stdout)["index_path"])
        generated = index.read_bytes()
        payload = json.loads(generated)
        self.assertEqual(payload["provider"], "SUM")
        self.assertEqual(payload["entries"][0]["condition_label"], "natural_scene_mouse")
        self.assertTrue(Path(payload["entries"][0]["overlay_path"]).exists())
        inference.write_text("raise RuntimeError('Inference failed in test backend')\n")
        proc = self.run_saliency("--provider", "sum", "--sum-repo", fake_sum)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("sum_inference_failed", json.loads(proc.stdout)["reason"])
        self.assertEqual(index.read_bytes(), generated)
        inference.write_text("import time; time.sleep(0.2)\n")
        proc = self.run_saliency("--provider", "sum", "--sum-repo", fake_sum, "--timeout", "0.01")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("timed out", json.loads(proc.stdout)["reason"])
        self.assertEqual(index.read_bytes(), generated)

    def test_saliency_aggregation_leaves_reactions_scores_lifts_and_winner_byte_identical(self):
        self.add_visual()
        self.request["ripple"] = {"enabled": True}
        self.request["scenarios"] = [{"scenario_id": "baseline"}, {"scenario_id": "alternative"}]
        self.write_round1([
            self.response(job, action="bounce_at_hero"
                          if "original" in job["variant_map"].values() else "convert_now")
            for job in self.plan()
        ])
        ripple = build_ripple_jobs(self.run_dir)
        _write_jsonl(self.run_dir / "round2-responses.jsonl", [{
            "job_id": job["job_id"], "panelist_id": job["panelist"]["panelist_id"],
            "variant_id": job["exposure"]["variant_id"], "scenario_id": job["scenario"]["scenario_id"],
            "round2_action": "convert_now", "completed_at": "2020-01-01T00:00:00Z",
        } for job in ripple["jobs"]])
        index = self.import_saliency()
        with patch("aggregate_simulation.utc_now_iso", return_value="2026-01-02T00:00:00Z"):
            baseline = self.run_dir / "baseline-results.json"
            without = aggregate_simulation(self.run_dir, output_path=baseline)
            with_heatmap = aggregate_simulation(self.run_dir, saliency_index=index)
        self.assertEqual(without["variant_comparison"]["winner_variant_id"], "with-sandbox")
        self.assertEqual(without["variant_comparison"]["winner_delta_pts"], 100.0)
        self.assertTrue(without["ripple_analysis"]["cells"])
        self.assertTrue(without["what_if_comparisons"])
        self.assertNotIn("saliency", without)
        heatmap = with_heatmap.pop("saliency")
        self.assertEqual((json.dumps(with_heatmap, indent=2, ensure_ascii=False) + "\n").encode(), baseline.read_bytes())
        self.assertTrue((self.run_dir / heatmap["entries"][0]["overlay_path"]).is_file())
        self.assertNotIn("data:image/", (self.run_dir / "simulation-results.json").read_text())

    def test_saliency_aggregation_rejects_invalid_index_hashes_images_and_timing(self):
        original = self.add_visual()
        self.write_round1([self.response(job) for job in self.plan()])
        index_path = self.import_saliency()
        index = json.loads(index_path.read_text())
        first = index["entries"][0]
        overlay = Path(first["overlay_path"])
        invocation = ("--run-dir", self.run_dir, "--saliency-index", index_path)
        for field, value, reason in (
            ("original_sha256", "sha256:" + "1" * 64, "original_sha256 mismatch"),
            ("overlay_sha256", "", "overlay_sha256 mismatch"),
            ("overlay_sha256", first["original_sha256"], "overlay_sha256 mismatch"),
            ("intended_attention_target", "Changed target", "attention target mismatch"),
            ("condition", True, "condition"),
            ("variant_id", "alien", "Unknown or duplicate"),
        ):
            with self.subTest(field=field, value=value):
                index_path.write_text(json.dumps(dict(index, entries=[dict(first, **{field: value})])))
                proc = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", *invocation)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(reason, proc.stderr)
        index_path.write_text(json.dumps(dict(index, provider="invented")))
        proc = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", *invocation)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Unknown saliency provider", proc.stderr)
        index_path.write_text(json.dumps(index))
        original.write_bytes(_fixture_png((100, 100, 100)))
        with self.assertRaisesRegex(SimulationError, "original_sha256 does not match"):
            aggregate_simulation(self.run_dir, saliency_index=index_path)
        original.write_bytes(_fixture_png())
        saved_overlay = overlay.read_bytes()
        overlay.write_bytes(saved_overlay[:-12])
        with self.assertRaisesRegex(SimulationError, "Invalid PNG"):
            aggregate_simulation(self.run_dir, saliency_index=index_path)
        overlay.write_bytes(saved_overlay)
        # Aggregation checks Round 2 as well, even if the index predates this response file.
        r2_path = self.run_dir / "round2-responses.jsonl"
        _write_jsonl(r2_path, [{"completed_at": index["generated_after_reactions_utc"]}])
        proc = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", *invocation)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("later than every reaction timestamp", proc.stderr)
        _write_jsonl(r2_path, [{"collected_at": "2020-01-02T00:00:00"}])
        with self.assertRaisesRegex(SimulationError, "timezone-aware"):
            aggregate_simulation(self.run_dir, saliency_index=index_path)

    def test_attention_tab_key_and_full_drafts_render_only_when_applicable(self):
        probe = "Starter CTA </script><script>bad()</script>"
        original = self.add_visual(target=probe)
        body = "Full first line.\n" + "Full second line with details. " * 40
        self.request["variants"][0]["body"] = body
        self.write_round1([self.response(job, artifact_text=body) for job in self.plan()])
        aggregate_simulation(self.run_dir)
        report = render_simulation_html(self.run_dir)
        self.assertNotIn('data-tab="attention"', report)
        self.assertNotIn("Post-Reaction Attention Heatmaps", report)
        index = self.import_saliency()
        proc = self.run_cli(SCRIPTS_DIR / "aggregate_simulation.py", "--run-dir", self.run_dir, "--saliency-index", index)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = render_simulation_html(self.run_dir)
        for text in ('data-tab="attention"', 'id="tab-attention"', "Predicted attention",
                     "Intended focal point", "How to read this report",
                     "Diagnostic Scores (1–5)", "Post-Reaction Attention Heatmaps", "Collapse all"):
            self.assertIn(text, report)
        self.assertIn(f'<pre class="copy-block">{body.strip()}</pre>', report)
        self.assertIn('&lt;/script&gt;&lt;script&gt;bad()', report)
        self.assertIn(f'src="data:image/png;base64,{base64.b64encode(_fixture_png()).decode()}"', report)
        self.assertRegex(report, r'<img src="data:image/png;base64,[^"]+" alt="Original predicted attention overlay">')
        self.assertEqual(report.count("data:image/png;base64,"), 2)
        for telemetry in ("SHA-256", "SUM condition:", "Simulation ID:", "Technical provenance"):
            self.assertNotIn(telemetry, report)
        overlay = self.run_dir / "heatmap.png"
        frozen_overlay = overlay.read_bytes()
        overlay.write_bytes(_fixture_png((9, 7, 5)))
        with self.assertRaisesRegex(SimulationError, "overlay_sha256 changed"):
            render_simulation_html(self.run_dir)
        overlay.write_bytes(frozen_overlay)
        original.write_bytes(_fixture_png((1, 2, 3)))
        with self.assertRaisesRegex(SimulationError, "original_sha256 changed"):
            render_simulation_html(self.run_dir)
        original.write_bytes(b"0" * (5 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(SimulationError, "5 MB limit"):
            render_simulation_html(self.run_dir)
        embedded = self.payload(report)
        self.assertIn(r"\u003c/script>", embedded)
        self.assertNotIn(probe, embedded)
        payload = json.loads(embedded)
        self.assertEqual(payload["results"]["saliency"]["entries"][0]["intended_attention_target"], probe)
        self.assertEqual(payload["results"]["reactions"][0]["artifact_text"], body.strip())
        self.assertNotIn(str(self.run_dir), report)

    def test_saliency_readout_renders_after_moving_run_with_external_overlay(self):
        self.add_visual()
        self.write_round1([self.response(job) for job in self.plan()])
        with tempfile.TemporaryDirectory() as external, tempfile.TemporaryDirectory() as target:
            overlay = Path(external) / "imported.png"
            overlay.write_bytes(_fixture_png((111, 22, 33)))
            proc = self.run_saliency("--provider", "imported_heatmap", "--overlay", f"original={overlay}")
            self.assertEqual(0, proc.returncode, proc.stdout)
            results = aggregate_simulation(self.run_dir, saliency_index=self.run_dir / "saliency-index.json")
            entry = results["saliency"]["entries"][0]
            for field in ("original_path", "overlay_path"):
                self.assertFalse(Path(entry[field]).is_absolute())
                self.assertTrue((self.run_dir / entry[field]).is_file())
            moved = Path(target) / "moved-run"
            self.run_dir.rename(moved)
            overlay.unlink()
            self.assertEqual(2, render_simulation_html(moved).count('src="data:image/png;base64,'))

            with self.subTest("Relative escape and symlink escape are blocked and absolute legacy paths work"):
                run = moved
                results_path = run / "simulation-results.json"
                results = json.loads(results_path.read_text(encoding="utf-8"))
                entry = results["saliency"]["entries"][0]
                external = run.parent / "external-overlay.png"
                external.write_bytes((run / entry["overlay_path"]).read_bytes())
                (run / "linked-overlay.png").symlink_to(external)
                for escaped in ("../external-overlay.png", "linked-overlay.png"):
                    entry["overlay_path"] = escaped
                    results_path.write_text(json.dumps(results), encoding="utf-8")
                    with self.assertRaisesRegex(SimulationError, "inside the run directory"):
                        render_simulation_html(run)
                entry["overlay_path"] = str(external)
                results_path.write_text(json.dumps(results), encoding="utf-8")
                self.assertEqual(render_simulation_html(run).count('src="data:image/png;base64,'), 2)

    def test_saliency_requires_complete_timestamped_round_one_in_both_entrypoints(self):
        self.add_visual()
        rows = [self.response(job) for job in self.plan()]
        self.write_round1(rows)
        index = self.import_saliency()
        overlay = self.run_dir / "heatmap.png"
        args = ("--provider", "imported_heatmap", "--overlay", f"original={overlay}")
        without = self.run_saliency(*args, with_responses=False)
        self.assertEqual(without.returncode, 2)
        self.assertIn("Pass --responses", json.loads(without.stdout)["reason"])
        for broken, message in (
            (rows[:1], "all planned Round-1"),
            ([{key: val for key, val in rows[0].items() if key != "collected_at"}, *rows[1:]],
             "requires a collected_at or completed_at"),
            ([dict(rows[0], collected_at="bad timestamp"), *rows[1:]], "timezone-aware"),
        ):
            with self.subTest(message=message):
                self.write_round1(broken)
                proc = self.run_saliency(*args)
                self.assertEqual(proc.returncode, 2)
                self.assertIn(message, json.loads(proc.stdout)["reason"])
                with self.assertRaisesRegex(SimulationError, message):
                    aggregate_simulation(self.run_dir, saliency_index=index)

    def test_text_only_report_omits_attention_tab_and_index(self):
        self.write_round1([self.response(job) for job in self.plan()])
        self.assertNotIn("saliency", aggregate_simulation(self.run_dir))
        report = render_simulation_html(self.run_dir)
        self.assertNotIn('data-tab="attention"', report)
        self.assertNotIn('id="tab-attention"', report)
        proc = self.run_saliency("--provider", "imported_heatmap")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no visual assets", json.loads(proc.stdout)["reason"])


if __name__ == "__main__":
    unittest.main()
