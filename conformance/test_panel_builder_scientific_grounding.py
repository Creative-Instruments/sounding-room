"""Exercise optional voicebanks and US consumer weights outside sealed panels."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "audience-panel-builder" / "scripts"
VOICE = SCRIPTS / "prepare_transcript_voicebank.py"
RAKE = SCRIPTS / "rake_consumer_panel.py"
SAMPLE_QUOTES = [
    "I need a second pair of eyes before these numbers go upstairs.",
    "We already spend half the morning checking totals against the old sheet.",
    "A short pilot would give our team time to see what breaks.",
]
FICTIONAL_TRANSCRIPT = """Interviewer: What did the reporting team struggle with after the billing switch?
Mira Flint: I need a second pair of eyes before these numbers go upstairs.
Devon Vale: We already spend half the morning checking totals against the old sheet.
**Mira Flint:** A short pilot would give our team time to see what breaks.
Devon Vale: I need a second pair of eyes before these numbers go upstairs.
Mira Flint: Yeah, yes, absolutely, sure, okay, right, great, thank you!
Mira Flint: Devon Vale can confirm by writing devon@example.test or calling (202) 555-0123.
Devon Vale: Mira can check the form with SSN 987-65-4320 and EIN 12-3456789 before the deadline.
Devon Vale: Please send the spare router to 104 Cedar Lane, Suite 9, Pine Bluff, AR 71601 if needed.
Devon Vale: I used card 4111 1111 1111 1111 before I opened https://example.test/login?token=fake-secret to check the claim.
Mira Flint: You can find me as @fictional_mira if our team misses the update again.
"""


def load_script(script):
    spec = importlib.util.spec_from_file_location(script.stem, script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


voice = load_script(VOICE)
rake = load_script(RAKE)


class LocalCompanionTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temp = Path(temporary.name)

    def write_json(self, name, value):
        output = self.temp / name
        output.write_text(json.dumps(value), encoding="utf-8")
        return output

    def cli(self, script, *args, isolated=False):
        command = [sys.executable]
        if isolated:
            # Ignore site-packages even if the runner has DuckDB installed.
            command.append("-S")
        command.extend((str(script), *map(str, args)))
        return subprocess.run(
            command, cwd=self.temp, capture_output=True, text=True, check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )


class VoicebankTest(LocalCompanionTest):
    def test_permissioned_markdown_redacts_identifiers_counts_and_extracts_quotes(self):
        source = self.temp / "Mira Flint private notes.md"
        source.write_text(FICTIONAL_TRANSCRIPT, encoding="utf-8")
        completed = self.cli(VOICE, "--input", source, "--permissioned")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        output = self.temp / "voicebank-bundle.json"
        raw = output.read_text(encoding="utf-8")
        bundle = json.loads(raw)
        self.assertTrue(bundle["review_required"])
        self.assertTrue(set(SAMPLE_QUOTES).issubset(bundle["voice_samples"]))
        self.assertEqual(bundle["duplicate_quote_count"], 1)
        self.assertIn("repetitive_quote_pool", bundle["warnings"])
        self.assertEqual(bundle["redaction_counts"], {
            "email": 1, "phone": 1, "ssn_or_tax_id": 2, "street_address": 1,
            "card_like_number": 1, "url": 1, "handle": 1, "speaker_label": 11,
            "speaker_name_in_text": 2,
        })
        self.assertEqual(json.loads(completed.stdout)["redaction_counts"], bundle["redaction_counts"])
        private_fragments = (
            "Mira", "Devon", "example.test", "(202) 555-0123", "987-65-4320",
            "12-3456789", "Cedar Lane", "71601", "4111", "fake-secret",
            "@fictional_mira",
        )
        for value in private_fragments:
            self.assertNotIn(value, raw + completed.stdout + completed.stderr)
        self.assertNotIn("half the morning", completed.stdout)
        self.assertNotIn("absolutely", raw)
        self.assertFalse(output.stat().st_mode & 0o077)
        self.assertEqual(
            bundle["provenance"]["scrubbed_transcript_sha256"],
            voice.prepare_bundle(source)["provenance"]["scrubbed_transcript_sha256"],
        )

    def test_plain_text_and_structured_formats(self):
        line = "My team checks that report before I send it to anyone."
        source = self.temp / "interview.txt"
        source.write_text(f"[00:01:03] Rae Quinn: {line}\n", encoding="utf-8")
        record = {"speaker": "Rae Quinn", "text": line}
        json_input = self.write_json("interview.json", {"turns": [record]})
        json_text = self.write_json("text-wrapper.json", f"Rae Quinn: {line}")
        jsonl_input = self.temp / "interview.jsonl"
        jsonl_input.write_text(json.dumps(record) + "\n", encoding="utf-8")
        for candidate in (source, json_input, jsonl_input, json_text):
            with self.subTest(format=candidate.suffix):
                bundle = voice.prepare_bundle(candidate)
                self.assertEqual(bundle["voice_samples"], [line])
                self.assertEqual(bundle["redaction_counts"]["speaker_label"], 1)
                self.assertIn("thin_quote_pool", bundle["warnings"])
        self.assertEqual(
            voice.prepare_bundle(source)["provenance"]["scrubbed_transcript_sha256"],
            voice.prepare_bundle(jsonl_input)["provenance"]["scrubbed_transcript_sha256"],
        )

    def test_inventory_uses_verbatim_rows_and_ignores_untrusted_metadata(self):
        source = self.write_json("verbatim-inventory.json", {
            "schema_version": "audience-verbatim-inventory-v1",
            "excerpts": [
                {"excerpt": SAMPLE_QUOTES[0], "text_fidelity": "transcript",
                 "source_url": "https://example.test/?token=embedded"},
                {"excerpt": SAMPLE_QUOTES[1], "text_fidelity": "analyst_summary"},
                {"excerpt": SAMPLE_QUOTES[2], "text_fidelity": "verbatim_public_text"},
            ],
        })
        bundle = voice.prepare_bundle(source)
        self.assertEqual(bundle["voice_samples"], [SAMPLE_QUOTES[0], SAMPLE_QUOTES[2]])
        self.assertNotIn("embedded", json.dumps(bundle))

    def test_already_anonymized_retains_scrub_and_disable_requires_both_flags(self):
        source = self.write_json("pre-scrubbed.json", [
            "The sample inbox is dummy@example.test and the line is 202.555.0102 for fake account 987-65-4320.",
        ])
        first = self.cli(VOICE, "--input", source, "--already-anonymized", "--disable-pii-scrub")
        self.assertEqual(first.returncode, 2)
        self.assertIn("--confirm-non-pii", first.stderr)
        second = self.cli(VOICE, "--input", source, "--already-anonymized")
        self.assertEqual(second.returncode, 0, second.stderr)
        bundle = json.loads((self.temp / "voicebank-bundle.json").read_bytes())
        for category in ("email", "phone", "ssn_or_tax_id"):
            self.assertEqual(bundle["redaction_counts"][category], 1)
        self.assertNotIn("dummy@example.test", json.dumps(bundle))
        bypass = self.temp / "synthetic-only.json"
        third = self.cli(
            VOICE, "--input", source, "--already-anonymized", "--disable-pii-scrub",
            "--confirm-non-pii", "--output", bypass,
        )
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertFalse(json.loads(bypass.read_bytes())["provenance"]["pii_scrub_applied"])

    def test_permission_and_tabular_routing_and_safe_failure(self):
        for name in ("export.csv", "export.xlsx", "export.txt", "export.json"):
            with self.subTest(name=name):
                source = self.temp / name
                body = "name,email,deal_id\nMira Flint,mira@example.test,d-1"
                if source.suffix == ".json":
                    body = json.dumps([{"name": "Mira Flint", "email": "mira@example.test", "deal_id": "d-1"}])
                source.write_text(body, encoding="utf-8")
                result = self.cli(VOICE, "--input", source, "--permissioned")
                self.assertEqual(result.returncode, 2)
                self.assertIn("Audience Data Lab", result.stderr)
                self.assertNotIn("mira@example.test", result.stderr)
        source = self.write_json("transcript.json", SAMPLE_QUOTES)
        result = self.cli(VOICE, "--input", source)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--permissioned", result.stderr)
        self.assertFalse((self.temp / "voicebank-bundle.json").exists())

    def test_text_file_refuses_tabular_data_with_variant_headers_and_delimiters(self):
        source = self.temp / "export.txt"
        for body in (
            "First Name,Last Name,Email Address,Notes\nJennifer,Okafor,j@example.com,Follow up",
            "First Name;Last Name;Email Address;Notes\nJennifer;Okafor;j@example.com;Follow up",
            "First Name,Email Address",
            "Contact Owner;Notes\nRae Quinn;Follow up",
            "One,Two,Three\nA,B,C",
            "One;Two;Three\nA;B;C",
            "One\tTwo\tThree\nA\tB\tC",
        ):
            with self.subTest(header=body.splitlines()[0]):
                source.write_text(body, encoding="utf-8")
                result = self.cli(VOICE, "--input", source, "--permissioned")
                self.assertEqual(result.returncode, 2)
                self.assertIn("Audience Data Lab", result.stderr)
                self.assertFalse((self.temp / "voicebank-bundle.json").exists())

    def test_speaker_roles_qa_and_name_tokens_preserve_attribution(self):
        records = voice.text_records(
            "Sarah (Moderator): What would you check before the trial?\n"
            "Rae Garcia [Respondent]: A Garcia family member spoke with Sarah about the trial.\n"
            "Q: What did they say about the trial?\n"
            "A: A teammate asked whether the whole evening crew could join.\n"
        )
        scrubbed, counts = voice.scrub_records(records, redact_names=True, scrub_pii=True)
        self.assertEqual([True, False, True, False], [row["interviewer"] for row in scrubbed])
        self.assertEqual(2, counts["speaker_name_in_text"])
        self.assertEqual("A [REDACTED] family member spoke with [REDACTED] about the trial.", scrubbed[1]["text"])
        self.assertTrue(scrubbed[3]["text"].startswith("A teammate"))
        for line in ("Sarah (UnknownTag):", "Sarah (UnknownTag): I tried it.", "Sarah (Moderator):"):
            with self.subTest(line=line):
                with self.assertRaisesRegex(voice.VoicebankError, "Invalid role-tagged speaker header"):
                    voice.text_records(line)
        for tag in ("customer", "participant", "respondent", "buyer", "guest"):
            with self.subTest(tag=tag):
                self.assertEqual(voice.text_records(f"Rae Garcia ({tag}): I tried it."),
                                 [("Rae Garcia", "I tried it.", tag)])

    def test_colon_prose_preserves_current_speaker_and_verbatim_words(self):
        lines = [
            "We met at 3:30 and it was fine.",
            "Great product, see https://example.com for details",
            "One thing: shipping was slow",
            "Bottom line: it costs too much.",
            "My take: it would help if we could try a smaller plan.",
        ]
        for opening, expected_speaker in (("", None), ("Tom Reed: I tried it.\n", "Tom Reed")):
            with self.subTest(speaker=expected_speaker):
                records = voice.text_records(opening + "\n".join(lines))
                self.assertEqual(records[-len(lines):], [(expected_speaker, line, None) for line in lines])
                scrubbed, counts = voice.scrub_records(records, redact_names=True, scrub_pii=True)
                self.assertEqual(counts["speaker_name_in_text"], 0)
                self.assertEqual(counts["url"], 1)
                self.assertEqual([record["text"] for record in scrubbed[-len(lines):]],
                                 [line.replace("https://example.com", "[REDACTED]") for line in lines])
        for line in lines:
            with self.subTest(standalone=line):
                self.assertEqual(voice.text_records(line), [(None, line, None)])
        for label in ("X", "T" * 65):
            line = f"{label}: I tried it."
            self.assertEqual(voice.text_records(line), [(None, line, None)])

    def test_comma_delimited_prose_is_accepted_as_permissioned_text(self):
        source = self.temp / "reaction.txt"
        lines = (
            "I did like it, but the price was high.",
            "Great idea, consider providing a sandbox.",
            "We can provide a sample, and then the crew can consider it.",
        )
        for text in (*lines, "\n".join(lines)):
            with self.subTest(text=text):
                source.write_text(text, encoding="utf-8")
                bundle = voice.prepare_bundle(source)
                self.assertEqual(bundle["redaction_counts"]["speaker_name_in_text"], 0)
                self.assertEqual(voice.text_records(text), [(None, line, None) for line in text.splitlines()])

    def test_pack_binding_and_optional_fields_preserve_saved_panel(self):
        fixtures = ROOT / "conformance" / "fixtures"
        sources = {
            "v2": fixtures / "audience-research" / "approved-panel.json",
            "v3": fixtures / "population" / "public-proxy" / "expected-v3-panel.json",
        }
        for version, source in sources.items():
            panel_bytes = source.read_bytes()
            profile_id = json.loads(panel_bytes)["grounded_context_profiles"][0]["grounded_profile_id"]
            panel = self.temp / f"panel-{version}.json"
            panel.write_bytes(panel_bytes)
            pack = {
                "schema_version": "voicebank-pack-v1",
                "panel_sha256": hashlib.sha256(panel_bytes).hexdigest(),
                "profiles": [{
                    "grounded_profile_id": profile_id,
                    "profile_snapshot": {
                        "voice_samples": SAMPLE_QUOTES,
                        "contradictions": ["Wants speed but fears releasing a number that cannot be reconciled."],
                        "private_constraints": ["Must defend changes under a fixed department budget."],
                    },
                }],
            }
            pack_file = self.write_json("voicebank-pack.json", pack)
            result = self.cli(VOICE, "--validate-pack", pack_file, "--panel", panel)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"status": "valid", "profile_count": 1})
            self.assertEqual(panel.read_bytes(), panel_bytes)
            with self.assertRaisesRegex(voice.VoicebankError, "exact saved-panel bytes"):
                voice.validate_pack(pack, panel_bytes + b"\n")
        voice.validate_profile_snapshot({})
        voice.validate_profile_snapshot({"private_constraints": ["Has a tightly capped test budget."]})
        for invalid_snapshot in (
            {"voice_samples": SAMPLE_QUOTES[:2]},
            {"voice_samples": [SAMPLE_QUOTES[0]] * 3},
            {"private_constraints": ["Contact mira@example.test about the budget."]},
            {"contradictions": "not a list"},
            {"unrecognized": []},
        ):
            with self.subTest(fields=invalid_snapshot.keys()):
                with self.assertRaises(voice.VoicebankError):
                    voice.validate_profile_snapshot(invalid_snapshot)

    def test_repeated_run_does_not_overwrite_artifact(self):
        source = self.write_json("quotes.json", SAMPLE_QUOTES)
        command = ("--input", source, "--permissioned")
        self.assertEqual(self.cli(VOICE, *command).returncode, 0)
        output = self.temp / "voicebank-bundle.json"
        original = output.read_bytes()
        result = self.cli(VOICE, *command)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(output.read_bytes(), original)


class ConsumerRakingTest(LocalCompanionTest):
    def test_cli_fits_multivariate_targets_and_reports_kish_ess(self):
        pool = [
            {"id": "p1", "attributes": {"age_band": "18-34", "region": "West"}, "member_count": 8},
            {"id": "p2", "attributes": {"age_band": "18-34", "region": "South"}, "member_count": 2},
            {"id": "p3", "attributes": {"age_band": "35+", "region": "West"}, "member_count": 3},
            {"id": "p4", "attributes": {"age_band": "35+", "region": "South"}, "member_count": 9},
        ]
        pool_path = self.write_json("pool.json", {"segments": pool})
        targets = self.write_json("targets.json", {
            "marginals": {"age_band": {"18-34": 30, "35+": 70}, "region": {"West": .42, "South": .58}},
            "target_reference": "Fictional ACS-shaped example",
        })
        result = self.cli(RAKE, "--pool", pool_path, "--targets", targets, "--min-cell-count", "12")
        self.assertEqual(result.returncode, 0, result.stderr)
        fitted = json.loads(result.stdout)
        self.assertTrue(fitted["converged"])
        self.assertGreater(fitted["iterations"], 1)
        self.assertLess(fitted["max_marginal_error"], 1e-4)
        self.assertAlmostEqual(fitted["achieved_marginals"]["age_band"]["18-34"], .30)
        self.assertAlmostEqual(fitted["achieved_marginals"]["region"]["West"], .42)
        self.assertAlmostEqual(sum(row["weight"] for row in fitted["weights"]), 1.0)
        expected_ess = 1 / sum(row["weight"] ** 2 / row["member_count"] for row in fitted["weights"])
        self.assertAlmostEqual(fitted["effective_sample_size"], expected_ess)
        self.assertTrue(any(item["code"] == "under_covered_target_cell" for item in fitted["warnings"]))

    def test_zeros_remove_conflicting_rows_and_report_empty_cells(self):
        pool = [
            {"id": "p1", "attributes": {"age_band": "18-34", "region": "West"}},
            {"id": "p2", "attributes": {"age_band": "35+", "region": "South"}},
        ]
        fit = rake.fit_ipf(pool, {"age_band": {"18-34": 0, "35+": 1}, "region": {"West": 0, "South": 1}})
        self.assertEqual([row["weight"] for row in fit["weights"]], [0, 1])
        self.assertEqual(fit["effective_sample_size"], 1)
        targets = self.write_json("targets.json", {"marginals": {
            "age_band": {"18-34": 0, "35+": 1},
            "region": {"West": 1, "South": 1},
        }})
        result = self.cli(RAKE, "--pool", self.write_json("pool.json", pool), "--targets", targets)
        self.assertEqual(result.returncode, 2)
        fit = json.loads(result.stdout)
        self.assertEqual(fit["status"], "infeasible")
        self.assertIsNone(fit["weights"])
        self.assertIn(
            {"code": "empty_target_cell", "cell": "West", "dimension": "region",
             "candidate_members": 0, "target_share": 0.5},
            fit["warnings"],
        )

    def test_incompatible_joint_support_fails_even_with_full_marginal_coverage(self):
        pool = [
            {"id": "p1", "attributes": {"age_band": "18-34", "region": "West"}},
            {"id": "p2", "attributes": {"age_band": "35+", "region": "South"}},
        ]
        fit = rake.fit_ipf(
            pool, {"age_band": {"18-34": 1, "35+": 3}, "region": {"West": 3, "South": 1}},
            max_iterations=9,
        )
        self.assertFalse(fit["converged"])
        self.assertEqual(fit["status"], "not_converged")
        self.assertEqual(fit["iterations"], 9)
        self.assertAlmostEqual(fit["max_marginal_error"], .5)
        self.assertIsNone(fit["weights"])

    def test_invalid_marginals_and_missing_sample_labels_fail(self):
        pool = [{"id": "p1", "attributes": {"age_band": "18-34"}}]
        invalid_targets = (
            {"age_band": {"18-34": 0}},
            {"age_band": {"18-34": float("inf")}},
            {"age_band": {"18-34": True}},
            {"age_band": {"18-34": -1}},
            {"age_band": {"35+": 1}},
        )
        for targets in invalid_targets:
            with self.subTest(targets=targets), self.assertRaises(rake.RakingError):
                rake.fit_ipf(pool, targets)

    def test_duckdb_missing_has_structured_guidance(self):
        targets = self.write_json("targets.json", {"marginals": {"age_band": {"18-34": 1}}})
        result = self.cli(RAKE, "--nemotron-parquet", self.temp / "local.parquet", "--targets", targets, isolated=True)
        self.assertEqual(result.returncode, 2)
        error = json.loads(result.stderr)
        self.assertEqual(error["error"]["code"], "duckdb_required")
        self.assertIn("pip install duckdb", error["error"]["message"])
        self.assertIn("finance and healthcare", error["metadata"]["scope"])
        self.assertEqual(result.stdout, "")

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "optional DuckDB fixture route")
    def test_local_parquet_filters_and_rakes_seed_personas(self):
        import duckdb

        parquet = self.temp / "seeds.parquet"
        with duckdb.connect() as connection:
            connection.execute("""
                CREATE TABLE seeds AS SELECT * FROM (VALUES
                    ('seed-a', 'Reviews the household budget.', 23, 'Oregon', 'Retail worker', 'High school', 'Female'),
                    ('seed-b', 'Compares prices before shopping.', 41, 'OR', 'Retail lead', 'High school', 'Male'),
                    ('seed-c', 'Works shifts during school.', 17, 'Oregon', 'Retail worker', 'High school', 'Female'),
                    ('seed-d', 'Collects used bicycles.', 24, 'California', 'Retail worker', 'High school', 'Male'),
                    ('seed-e', 'Works on a loading dock.', 33, 'Oregon', 'Driver', 'High school', 'Male'),
                    ('seed-f', 'Tracks store deliveries.', 27, 'Unknown', 'Retail lead', 'High school', 'Male'),
                    ('seed-g', 'Plans the weekly grocery list.', 28, 'Oregon', 'Driver', 'High school', 'Male')
                ) AS t(uuid, persona, age, state, occupation, education_level, sex)
            """)
            connection.table("seeds").write_parquet(str(parquet))
        targets = self.write_json("targets.json", {"marginals": {
            "age_band": {"18-27": 40, "35+": 60}, "state": {"OR": 100},
            "region": {"West": 100}, "education": {"High school": 100},
        }})
        result = self.cli(
            RAKE, "--nemotron-parquet", parquet, "--targets", targets, "--state", "OR",
            "--min-age", "18", "--max-age", "45", "--occupation", "RETAIL", "--sample-size", "2",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        fit = json.loads(result.stdout)
        self.assertEqual(fit["metadata"]["seed_source"]["license"], "CC BY 4.0")
        weights = {row["id"]: row for row in fit["weights"]}
        filtered = self.cli(
            RAKE, "--nemotron-parquet", parquet, "--targets", targets,
        )
        self.assertEqual(filtered.returncode, 0, filtered.stderr)
        diagnostics = json.loads(filtered.stdout)["metadata"]["seed_source"]
        self.assertEqual(diagnostics["dropped_rows"], 5)
        self.assertEqual(diagnostics["unmapped_rows"], {"age": 3, "state": 2})
        weights = {row["id"]: row for row in json.loads(filtered.stdout)["weights"]}
        self.assertEqual(set(weights), {"seed-a", "seed-b"})
        self.assertAlmostEqual(weights["seed-a"]["weight"], .4)
        self.assertEqual(weights["seed-b"]["synthetic_seed"], "Compares prices before shopping.")


if __name__ == "__main__":
    unittest.main()
