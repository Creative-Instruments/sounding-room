from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "ask-the-panel"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

from aggregate_roundtable import aggregate, read_rows
from plan_roundtable import create_plan, load_saved_panel
from render_roundtable_html import render


def inline_request(**changes):
    return {
        "question": "What would make you trust this price?",
        "content": "A flat USD 99 per workspace.",
        "audience": {
            "name": "Billing buyers",
            "description": "Teams considering a new billing tool.",
            "profiles": [
                {"name": "Budget lead", "segment": "Finance", "role": "Owns approval"},
                {"name": "Rollout lead", "segment": "Operations", "role": "Owns adoption"},
                {"name": "Team lead", "segment": "Operations", "role": "Owns training"},
            ],
        },
        "claims": [
            {"claim_id": "predictable", "text": "I can predict the bill."},
            {"claim_id": "relevant", "text": "This fits my team."},
        ],
        **changes,
    }


def saved_panel(version):
    return {
        "schema_version": f"saved-audience-panel-{version}",
        "panel_id": "building-managers",
        "panel_name": "Building managers",
        "version": "2.4.0",
        "audience_scope": {"audience": "Managers evaluating service vendors"},
        "governance": {
            "allowed_uses": ["Synthetic ad testing"],
            "excluded_uses": ["Individual targeting"],
            "privacy_confirmation": {"confirmed": True},
        },
        "segments": [{
            "segment_id": "facilities",
            "name": "Facilities",
            "description": "Managers of commercial buildings.",
            "study_weight": 1.0,
        }],
        "persona_archetypes": [{
            "persona_archetype_id": "skeptic",
            "segment_id": "facilities",
            "display_name": "Cautious facilities lead",
            "role_context": "Sources building services",
            "objections": ["Unclear response times"],
            "inference_boundary": "Applies to commercial buildings only.",
            "evidence_strength": "medium",
            "evidence_ids": ["source-1"],
            "finding_ids": ["finding-1"],
        }],
        "grounded_context_profiles": [{
            "grounded_profile_id": "large-buildings",
            "persona_archetype_id": "skeptic",
            "segment_id": "facilities",
            "context_stratum_id": "late-evaluation",
            "profile_snapshot": {"role_context": "Sources for a large building"},
            "context_attribute_provenance": [{"attribute": "decision_stage", "status": "observed"}],
        }],
        **({"claim_boundary": "Named public proxy only."} if version == "v3" else {}),
    }


def response(job, index, numeric=True):
    score = [10, 1, 4, 8, 3, 6][index]
    agreement = ["agree", "disagree", "neutral", "agree", "disagree", "neutral"][index]
    first = {"score": score} if numeric else {"agreement": agreement}
    second = {"score": 6} if numeric else {"agreement": "neutral"}
    objection = "Workspace is undefined." if index != 2 else "Can I see a sample invoice?"
    return {
        "job_id": job["job_id"],
        "stance": ["supportive", "critical", "mixed"][index % 3],
        "reaction": "The flat price is clear." if index != 5 else "This is hard to assess.",
        "objection": objection,
        "signals": [
            {"theme_id": "risk", "direction": "concern", "quote": objection},
            *([{"theme_id": "clarity", "direction": "resonates", "quote": "flat price is clear"}]
              if index != 5 else []),
        ],
        "ratings": [
            {"claim_id": "predictable", "why": "The price unit matters.", **first},
            {"claim_id": "relevant", "why": "I need a usage example.", **second},
        ],
    }


def transcript(plan, job=None):
    return {
        "follow_up_id": "budget-1",
        "plan_id": plan["plan_id"],
        "profile_id": job["profile_id"] if job else plan["profiles"][0]["profile_id"],
        "job_id": job["job_id"] if job else None,
        "turns": [
            {"question": "What proof would help?", "answer": "A sample invoice for two teams."},
            {"question": "What if there is a cap?", "answer": "Show the cap and any exceptions."},
        ],
    }


class ParsedReadout(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.embedded_json = None
        self.in_json = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == "script" and attrs.get("id") == "readout-data":
            self.in_json = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json = False

    def handle_data(self, data):
        if self.in_json:
            self.embedded_json = json.loads(data)


class AskThePanelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)

    def write_json(self, name, payload):
        path = self.tmp / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def run_cli(self, script, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *map(str, args)],
            cwd=self.tmp, text=True, capture_output=True, check=False,
        )

    def numeric_roundtable(self):
        plan = create_plan(inline_request(preset="custom", count=6, rating_scale="numeric"))
        answers = [response(job, index) for index, job in enumerate(plan["jobs"])]
        return plan, answers

    def test_saved_panel_json_and_zip_v2_and_v3(self):
        request = inline_request()
        del request["audience"]
        for version in ("v2", "v3"):
            with self.subTest(version=version):
                document = saved_panel(version)
                json_path = self.write_json(f"saved-{version}.json", document)
                zip_path = self.tmp / f"package-{version}.zip"
                with ZipFile(zip_path, "w") as archive:
                    archive.writestr("saved-audience-panel.json", json_path.read_bytes())
                    archive.writestr("package-manifest.json", "{}")
                    archive.writestr("../ignore-this-companion.txt", "Unused")
                plan = create_plan(request, load_saved_panel(json_path))
                self.assertEqual(plan, create_plan(request, load_saved_panel(zip_path)))
                self.assertFalse((self.tmp.parent / "ignore-this-companion.txt").exists())
                profile = plan["profiles"][0]
                self.assertEqual(profile["traits"]["role_context"], "Sources for a large building")
                self.assertEqual(profile["traits"]["objections"], ["Unclear response times"])
                self.assertEqual(profile["context_provenance"], document["grounded_context_profiles"][0]["context_attribute_provenance"])
                self.assertEqual(profile["evidence_ids"], ["source-1"])
                self.assertEqual(profile["profile_boundary"], "Applies to commercial buildings only.")
                self.assertEqual(plan["panel"]["claim_boundary"], document.get("claim_boundary", ""))
                self.assertEqual(plan["panel"]["excluded_uses"], ["Individual targeting"])
                self.assertEqual(plan["jobs"][0]["profile_id"], "large-buildings")

    def test_zip_requires_unique_root_member(self):
        path = self.tmp / "panel.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("nested/saved-audience-panel.json", "{}")
        with self.assertRaisesRegex(ValueError, "exactly one root"):
            load_saved_panel(path)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with ZipFile(path, "w") as archive:
                for _ in range(2):
                    archive.writestr("saved-audience-panel.json", "{}")
        with self.assertRaisesRegex(ValueError, "exactly one root"):
            load_saved_panel(path)

    def test_simple_inline_audience_requires_no_research(self):
        plan = create_plan(inline_request(audience="Specialty tea buyers", claims=[]))
        self.assertEqual(plan["panel"]["source"], "provisional")
        self.assertEqual(plan["panel"]["scope"]["audience"], "Specialty tea buyers")
        self.assertEqual(plan["profiles"][0]["traits"]["role_context"], "Specialty tea buyers")
        self.assertEqual(plan["profiles"][0]["evidence_ids"], [])
        self.assertEqual(plan["planned_calls"], 1)

    def test_presets_counts_and_balanced_profiles(self):
        for preset, count in (("pulse", 3), ("quick", 20), ("standard", 40), ("large", 100), ("custom", 111)):
            with self.subTest(preset=preset):
                request = inline_request(preset=preset)
                if preset == "custom":
                    request["count"] = count
                plan = create_plan(request)
                self.assertEqual(len(plan["jobs"]), count)
                self.assertEqual(plan["planned_calls"], count)
                self.assertEqual(len({job["job_id"] for job in plan["jobs"]}), count)
                hits = Counter(job["profile_id"] for job in plan["jobs"])
                self.assertEqual(len(hits), 3)
                self.assertLessEqual(max(hits.values()) - min(hits.values()), 1)
                by_profile = {}
                for job in plan["jobs"]:
                    by_profile.setdefault(job["profile_id"], []).append(job)
                for jobs in by_profile.values():
                    self.assertEqual([job["replicate"] for job in jobs], list(range(1, len(jobs) + 1)))
                    contexts = {(job["situation"]["reading_context"], job["situation"]["lens"]) for job in jobs}
                    self.assertEqual(len(contexts), min(15, len(jobs)))
                self.assertEqual(plan, create_plan(request))

    def test_large_keeps_profile_traits_fixed_across_twelve_roles(self):
        profiles = [
            {"name": f"Role {index}", "segment": f"Unit {index % 4}", "role": f"Role {index}"}
            for index in range(12)
        ]
        plan = create_plan(inline_request(
            preset="large", audience={"description": "Cross-functional buyers", "profiles": profiles}
        ))
        self.assertEqual(len(plan["profiles"]), 12)
        self.assertEqual(len(plan["jobs"]), 100)
        for profile in plan["profiles"]:
            jobs = [job for job in plan["jobs"] if job["profile_id"] == profile["profile_id"]]
            self.assertIn(len(jobs), (8, 9))
            self.assertEqual(profile["display_name"], profile["traits"]["role_context"])
            self.assertEqual(len({tuple(job["situation"].values()) for job in jobs}), len(jobs))

    def test_custom_below_roster_covers_distinct_segments_first(self):
        request = inline_request(preset="custom", count=2)
        plan = create_plan(request)
        profile_segments = {row["profile_id"]: row["segment_id"] for row in plan["profiles"]}
        self.assertEqual(len({profile_segments[row["profile_id"]] for row in plan["jobs"]}), 2)
        changed = create_plan({**request, "content": "Updated stimulus"})
        self.assertNotEqual(plan["plan_id"], changed["plan_id"])
        self.assertTrue({job["job_id"] for job in plan["jobs"]}.isdisjoint(
            job["job_id"] for job in changed["jobs"]
        ))

    def test_request_validation(self):
        for changes in (
            {"preset": "mystery"}, {"preset": "custom"}, {"preset": "custom", "count": 0},
            {"preset": "custom", "count": True}, {"preset": "custom", "count": 0.5},
            {"preset": "pulse", "count": 3},
            {"audience": {"description": "Buyers", "profiles": []}},
            {"rating_scale": "yes"}, {"question": "   "},
            {"mode": "interview", "preset": "pulse"}, {"mode": "interview"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                create_plan(inline_request(**changes))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            create_plan(inline_request(), saved_panel("v3"))

    def test_saved_panel_rejects_invalid_profile_links_and_privacy(self):
        request = {"question": "How does it land?"}
        panel = saved_panel("v2")
        panel["persona_archetypes"][0]["segment_id"] = "other"
        with self.assertRaisesRegex(ValueError, "crosses segment"):
            create_plan(request, panel)
        panel["governance"]["privacy_confirmation"]["confirmed"] = False
        with self.assertRaisesRegex(ValueError, "privacy confirmation"):
            create_plan(request, panel)

    def test_numeric_roundtable_consensus_fault_lines_distribution_and_quotes(self):
        plan, answers = self.numeric_roundtable()
        summary = aggregate(plan, list(reversed(answers)))
        self.assertEqual(summary, aggregate(plan, answers))
        self.assertEqual(summary["stance"]["counts"], {"supportive": 2, "mixed": 2, "critical": 2})
        self.assertEqual(summary["missing_job_ids"], [])
        self.assertEqual(
            [(row["theme_id"], row["direction"], row["mentions"]) for row in summary["consensus"]],
            [("risk", "concern", 6), ("clarity", "resonates", 5)],
        )
        self.assertEqual(summary["consensus"][1]["share"], 5 / 6)
        self.assertEqual(summary["consensus"][1]["evidence"][0]["quote"], "flat price is clear")
        self.assertEqual([row["quote"] for row in summary["objections"]], [
            "Workspace is undefined.", "Can I see a sample invoice?"
        ])
        segments = {row["segment_name"]: row for row in summary["segments"]}
        self.assertEqual(segments["Finance"]["stance"]["shares"]["supportive"], 1)
        self.assertEqual(segments["Operations"]["stance"]["counts"]["critical"], 2)
        self.assertEqual(segments["Operations"]["planned_calls"], 4)
        self.assertEqual(segments["Finance"]["claims"][0]["mean"], 9)
        claim = summary["claims"][0]
        self.assertAlmostEqual(claim["mean"], 32 / 6)
        self.assertEqual(claim["median"], 5)
        self.assertEqual(claim["shares"], {"agree": 1 / 3, "neutral": 1 / 3, "disagree": 1 / 3})
        self.assertEqual(claim["score_counts"]["10"], 1)
        self.assertEqual(claim["score_counts"]["9"], 0)
        self.assertEqual([(line["kind"], line["claim_id"]) for line in summary["fault_lines"]],
                         [("stance", None), ("claim", "predictable")])
        self.assertAlmostEqual(summary["fault_lines"][0]["variance"], 0.1875)
        self.assertEqual(summary["fault_lines"][1]["segments"][0]["n"], 2)

        with self.subTest("QA distinguishes a stock unanimous panel from varied natural responses"):
            bits = [
                "The line item answers my question.",
                "Our contractors cannot use the billing portal.",
                "I'd ask the warehouse lead to test it.",
                "Close one location and tell me what happens.",
                "I would give the sample invoice to Finance.",
                "Does access include people from other sites?",
            ]
            varied = [dict(row, reaction=bits[index], objection=None, signals=[])
                      for index, row in enumerate(answers)]
            healthy = aggregate(plan, varied)
            self.assertEqual(healthy["response_quality"]["warnings"], [])
            self.assertNotIn('class="quality-alert"', render(healthy))
            flagged = aggregate(plan, [
                dict(row, reaction="This compelling value proposition resonates strongly.",
                     ratings=[dict(rating, score=10) for rating in row["ratings"]])
                for row in varied
            ])
            self.assertEqual(set(flagged["response_quality"]["warnings"]),
                             {"repeated_reactions", "cliche_concentration", "positive_collapse"})
            self.assertIn('class="quality-alert"', render(flagged))
            self.assertIn("Nearly every response gave the highest rating", render(flagged))

    def test_agreement_scale_partial_sample_and_strict_consensus(self):
        plan = create_plan(inline_request(preset="custom", count=4))
        replies = [response(job, index, numeric=False) for index, job in enumerate(plan["jobs"][:2])]
        replies[1]["signals"] = [replies[1]["signals"][0]]
        summary = aggregate(plan, replies)
        claim = summary["claims"][0]
        self.assertEqual(claim["n"], 2)
        self.assertEqual(claim["shares"], {"agree": 0.5, "neutral": 0.0, "disagree": 0.5})
        self.assertNotIn("mean", claim)
        self.assertNotIn("median", claim)
        self.assertEqual(summary["other_themes"][0]["share"], 0.5)
        self.assertEqual(summary["missing_job_ids"], [job["job_id"] for job in plan["jobs"][2:]])
        finance_only = aggregate(plan, replies[:1])
        self.assertEqual(finance_only["fault_lines"], [])
        operations = next(row for row in finance_only["segments"] if row["segment_name"] == "Operations")
        self.assertEqual(operations["claims"][0]["shares"], dict.fromkeys(("agree", "neutral", "disagree")))
        self.assertIsNone(operations["stance"]["shares"]["supportive"])

    def test_fault_lines_distinguish_different_distributions_with_equal_means(self):
        request = inline_request(preset="custom", count=4, rating_scale="numeric")
        request["audience"]["profiles"].pop()
        plan = create_plan(request)
        replies = [response(job, index) for index, job in enumerate(plan["jobs"])]
        for reply, score in zip(replies, [3, 4, 7, 6]):
            reply["stance"] = "mixed"
            reply["ratings"][0]["score"] = score
        summary = aggregate(plan, replies)
        self.assertEqual(len(summary["fault_lines"]), 1)
        line = summary["fault_lines"][0]
        self.assertEqual(line["claim_id"], "predictable")
        self.assertEqual([segment["mean"] for segment in line["segments"]], [5, 5])
        self.assertAlmostEqual(line["variance"], 0.1875)

    def test_no_claims_or_responses(self):
        plan = create_plan(inline_request(claims=[]))
        summary = aggregate(plan, [])
        self.assertEqual(summary["completed_calls"], 0)
        self.assertEqual(summary["consensus"], [])
        self.assertEqual(summary["claims"], [])
        job = plan["jobs"][0]
        summary = aggregate(plan, [{"job_id": job["job_id"], "stance": "mixed", "reaction": "It depends."}])
        self.assertEqual(summary["panelists"][0]["ratings"], [])
        self.assertEqual(summary["stance"]["counts"]["mixed"], 1)

    def test_invalid_responses_cannot_change_counts(self):
        plan, answers = self.numeric_roundtable()
        first = answers[0]
        for invalid, match in (
            ([first, first], "duplicate job_id"),
            ([{**first, "job_id": "different-plan"}], "unknown response"),
            ([{**first, "ratings": []}], "cover each planned claim"),
            ([{**first, "stance": []}], "stance"),
            ([{**first, "ratings": [{**first["ratings"][0], "score": True}, first["ratings"][1]]}], "integer score"),
            ([{**first, "ratings": [{**first["ratings"][0], "score": 11}, first["ratings"][1]]}], "integer score"),
            ([{**first, "signals": [{**first["signals"][0], "quote": "fabricated"}]}], "verbatim"),
        ):
            with self.subTest(match=match), self.assertRaisesRegex(ValueError, match):
                aggregate(plan, invalid)

    def test_transcript_binds_profile_and_prior_answer(self):
        plan, answers = self.numeric_roundtable()
        row = transcript(plan, plan["jobs"][0])
        summary = aggregate(plan, answers, [row])
        self.assertEqual(summary["follow_ups"][0]["turns"], row["turns"])
        self.assertEqual(summary["follow_ups"][0]["display_name"], "Budget lead")
        with self.assertRaisesRegex(ValueError, "accepted response"):
            aggregate(plan, [], [row])
        with self.assertRaisesRegex(ValueError, "accepted response"):
            aggregate(plan, answers, [{**row, "profile_id": plan["jobs"][1]["profile_id"]}])
        with self.assertRaisesRegex(ValueError, "current plan_id"):
            aggregate(plan, answers, [{**row, "plan_id": "stale-plan"}])

    def test_html_is_offline_escaped_and_contains_single_reminder(self):
        unsafe = '</script><img src=x onerror="alert(1)">'
        request = inline_request(question=unsafe, content=unsafe, rating_scale="numeric")
        request["audience"]["profiles"][0]["segment"] = 'Finance "quoted" <test>'
        request["claims"][0]["text"] = unsafe
        plan = create_plan(request)
        answers = [response(job, index) for index, job in enumerate(plan["jobs"])]
        answers[0]["reaction"] += unsafe
        row = transcript(plan, plan["jobs"][0])
        row["turns"][0]["answer"] = unsafe
        summary = aggregate(plan, answers, [row])
        html = render(summary)
        parsed = ParsedReadout()
        parsed.feed(html)
        parsed.close()
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertEqual(html.count("Reminder: this is a simulated audience panel."), 1)
        self.assertEqual(html.count("Simulated audience readout"), 1)
        self.assertIn("SoundingRoom · Ask the Panel", html)
        self.assertIn("1-on-1 Follow-Ups", html)
        self.assertIn("Download JSON", html)
        self.assertIn("Score counts from 0 to 10", html)
        self.assertIn("&lt;/script&gt;&lt;img", html)
        self.assertNotIn(unsafe, html)
        self.assertNotRegex(html, r"\$\{?[a-z][a-z_]+")
        self.assertIn("data:font/woff2;base64,", html)
        self.assertIn("SIL OPEN FONT LICENSE", html.upper())
        ids = [attrs["id"] for _, attrs in parsed.elements if "id" in attrs]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("segment-filter", ids)
        for tag, attrs in parsed.elements:
            self.assertNotIn(tag, ("iframe", "img"))
            self.assertNotIn("src", attrs)
            self.assertNotIn("href", attrs)
            if attrs.get("role") == "tab":
                self.assertIn(attrs["aria-controls"], ids)
        self.assertEqual(parsed.embedded_json, summary)

    def test_executive_summary_and_individual_voices_show_the_full_source_text(self):
        question = "Is the pricing structure clear?\n\nWhich billing details would you need to see?"
        content = "A flat USD 99 per workspace.\n\nGuests can read shared reports without a paid seat."
        plan = create_plan(inline_request(question=question, content=content, rating_scale="numeric"))
        answers = [response(job, index) for index, job in enumerate(plan["jobs"])]
        reaction = "The flat price is clear.\n\nPlease show me what an invoice looks like with two workspaces."
        reasoning = "Workspaces have different budgets.\n\nI need a line item per team & a total."
        answers[0]["reaction"] = reaction
        answers[0]["ratings"][0]["why"] = reasoning
        html = render(aggregate(plan, answers, [transcript(plan, plan["jobs"][0])]))
        self.assertIn(question, html)
        overview = html.split('id="overview"')[1].split("</section>")[0]
        self.assertIn('<h2>Executive Summary</h2>', overview)
        self.assertIn(content, overview)
        self.assertIn("Executive Verdict &amp; Segment Split", overview)
        self.assertIn('<details class="report-key">', overview)
        for term in ("How to read this report", "Consensus", "Segment fault lines", "Stance distribution",
                     "Claim ratings", "Individual voices and 1-on-1 transcripts"):
            self.assertIn(term, overview)
        voices = html.split('id="panelists"')[1].split("</section>")[0]
        self.assertIn("<h2>Individual Voices</h2>", voices)
        self.assertIn(f'<blockquote class="prose">{reaction}</blockquote>', voices)
        self.assertIn(reasoning.replace("&", "&amp;"), voices)
        self.assertNotIn("<details", voices)
        self.assertIn('id="voice-stance"', voices)
        self.assertIn('data-stance="supportive"', voices)
        self.assertEqual(voices.count('class="card voice-card"'), len(answers))

    def test_direct_interview_renders_without_roundtable_calls(self):
        plan = create_plan(inline_request(mode="interview", claims=[]))
        self.assertEqual(plan["planned_calls"], 0)
        self.assertEqual(plan["jobs"], [])
        self.assertIsNone(plan["preset"])
        summary = aggregate(plan, [], [transcript(plan)])
        html = render(summary)
        self.assertIn("A sample invoice for two teams.", html)
        self.assertIn("1-on-1 Follow-Ups", html)
        self.assertNotIn("<h2>Individual Voices</h2>", html)
        self.assertNotIn("<dt>Consensus</dt>", html)
        self.assertNotIn("<dt>Claim ratings</dt>", html)
        self.assertEqual(html.count("Reminder: this is a simulated audience panel."), 1)
        with self.assertRaisesRegex(ValueError, "requires a follow-up transcript"):
            aggregate(plan, [])

    def test_file_reader_accepts_json_arrays_single_objects_and_jsonl(self):
        row = {"reaction": "Line separator \u2028 is valid JSON."}
        for filename, content in (
            ("array.json", json.dumps([row])),
            ("single.json", json.dumps(row)),
            ("lines.jsonl", "\n" + json.dumps(row, ensure_ascii=False) + "\n\n"),
        ):
            path = self.tmp / filename
            path.write_text(content, encoding="utf-8")
            self.assertEqual(read_rows(path), [row])
        path.write_text('{}\n"unfinished\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"lines.jsonl:2"):
            read_rows(path)

    def test_cli_saved_panel_jsonl_follow_up_and_html_pipeline(self):
        request = inline_request(preset="pulse", rating_scale="numeric")
        del request["audience"]
        request_path = self.write_json("request.json", request)
        panel_path = self.write_json("panel.json", saved_panel("v3"))
        plan_path = self.tmp / "plan.json"
        result = self.run_cli("plan_roundtable.py", request_path, "--panel", panel_path, "--out", plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Planned roundtable calls: 1", result.stdout)
        self.assertIn("Facilities: 1", result.stdout)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        answers_path = self.tmp / "answers.jsonl"
        answers_path.write_text(json.dumps(response(plan["jobs"][0], 0)) + "\n", encoding="utf-8")
        interviews_path = self.write_json("interviews.json", transcript(plan, plan["jobs"][0]))
        summary_path = self.tmp / "summary.json"
        result = self.run_cli(
            "aggregate_roundtable.py", plan_path, "--responses", answers_path,
            "--follow-ups", interviews_path, "--out", summary_path,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Roundtable responses: 1/1", result.stdout)
        html_path = self.tmp / "readout.html"
        result = self.run_cli("render_roundtable_html.py", summary_path, "--out", html_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("A sample invoice for two teams.", html_path.read_text(encoding="utf-8"))

        with self.subTest("Verbalized plan and aggregation preserve persona context and pick a whole tail response"):
            panel = saved_panel("v3")
            panel["persona_archetypes"][0]["voice_samples"] = ["sample voice"]
            profile = panel["grounded_context_profiles"][0]
            profile["contradictions"] = ["sample trade-off"]
            profile["profile_snapshot"]["private_constraints"] = ["private marker"]
            panel_path = self.write_json("panel.json", panel)
            result = self.run_cli(
                "plan_roundtable.py", request_path, "--panel", panel_path, "--out", plan_path,
                "--sampling-mode", "verbalized_tail",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            opted_in = json.loads(plan_path.read_text())
            self.assertNotEqual(opted_in["plan_id"], plan["plan_id"])
            self.assertIn("0.10", opted_in["jobs"][0]["sampling_instruction"])
            traits = opted_in["profiles"][0]["traits"]
            self.assertEqual(traits["voice_samples"], ["sample voice"])
            self.assertEqual(traits["contradictions"], ["sample trade-off"])
            self.assertEqual(traits["private_constraints"], ["private marker"])
            job = opted_in["jobs"][0]
            tail = response(job, 1)
            payload = {"job_id": job["job_id"], "candidates": [
                {"probability": 0.65, "response": response(job, 0)},
                {"probability": 0.09, "response": tail},
            ]}
            summary = aggregate(opted_in, [payload])
            self.assertEqual(summary, aggregate(opted_in, [tail]))
            self.assertNotIn("private marker", render(summary))

    def test_cli_invalid_input_uses_exit_two_and_keeps_existing_files(self):
        invalid = self.write_json("invalid.json", {"question": "Who?", "audience": None})
        destination = self.tmp / "result.json"
        destination.write_text("original", encoding="utf-8")
        for script, extra in (
            ("plan_roundtable.py", []),
            ("aggregate_roundtable.py", ["--responses", invalid]),
            ("render_roundtable_html.py", []),
        ):
            result = self.run_cli(script, invalid, *extra, "--out", destination)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(destination.read_text(encoding="utf-8"), "original")
        valid_request = self.write_json("request.json", inline_request())
        original = valid_request.read_bytes()
        result = self.run_cli("plan_roundtable.py", valid_request, "--out", valid_request)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(valid_request.read_bytes(), original)

    def test_cli_bad_zip_and_duplicate_json_fields(self):
        request = self.write_json("request.json", {"question": "Who?"})
        invalid_zip = self.tmp / "invalid.zip"
        invalid_zip.write_text("not an archive", encoding="utf-8")
        output = self.tmp / "plan.json"
        result = self.run_cli("plan_roundtable.py", request, "--panel", invalid_zip, "--out", output)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())
        request.write_text('{"question":"Who?","audience":"Buyers","audience":"Sellers"}', encoding="utf-8")
        result = self.run_cli("plan_roundtable.py", request, "--out", output)
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate JSON key", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
