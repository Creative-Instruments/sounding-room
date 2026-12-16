"""Conformance tests for optional live Apify MCP and Last30Days support in Panel Builder."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "audience-panel-builder"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

from audience_panel_builder.capabilities import (  # noqa: E402
    validate_capability_inventory,
    verified_capabilities,
)
from audience_panel_builder.common import ContractError  # noqa: E402
from audience_panel_builder.planning import build_source_plan  # noqa: E402
from audience_panel_builder.social import (  # noqa: E402
    normalize_last30days,
    normalize_mapped_export,
)


class PanelBuilderLiveConnectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = json.loads(
            (SKILL / "references" / "source-registry.json").read_text(encoding="utf-8")
        )

    def _base_intake(
        self,
        *,
        available_inputs: list[str] | None = None,
        connectors: list[str] | None = None,
    ) -> dict:
        return {
            "schema_version": "audience-panel-research-intake-v1",
            "research_id": "live-connector-check",
            "created_at": "2026-07-23T12:00:00Z",
            "workflow_route": "create_research_backed_panel",
            "target_audience": {
                "audience": "Operations leaders at mid-market software companies",
                "category": "Workflow software",
                "market": "B2B software",
                "geography": "United States",
                "buying_context": "Evaluating a replacement platform",
                "exclusions": ["Individual contributors without purchase influence"],
            },
            "audience_type": "b2b",
            "research_depth": "standard",
            "decision_to_support": "Build a reusable panel for content evaluation.",
            "available_inputs": available_inputs if available_inputs is not None else [],
            "requested_or_supplied_connectors": (
                connectors if connectors is not None else ["none"]
            ),
            "current_language_evidence": "required",
            "languages": ["en"],
            "as_of": "2026-07-23",
            "existing_panel": None,
        }

    def _inventory(
        self,
        *,
        connector_id: str,
        provider: str,
        server_or_tool: str,
        capabilities: list[str],
        status: str = "available_verified",
    ) -> dict:
        return {
            "schema_version": "connector-capability-inventory-v1",
            "detected_at": "2026-07-23T12:00:00Z",
            "runtime": "codex",
            "connectors": [
                {
                    "connector_id": connector_id,
                    "provider": provider,
                    "server_or_tool": server_or_tool,
                    "detection_method": "runtime tool schema inspection",
                    "status": status,
                    "schema_fingerprint": "sha256:" + "2" * 64,
                    "capabilities": capabilities,
                    "scope": "public social and community discussion",
                    "constraints": "read-only actor/query execution",
                    "privacy_risk": "public posts only; no DMs or private accounts",
                }
            ],
            "unresolved_capabilities": [],
        }

    def _last30days_payload(self) -> dict:
        return {
            "schema_version": "1.2",
            "query": "operations leaders workflow replacement",
            "generated_at": "2026-07-23T12:00:00Z",
            "window_days": 30,
            "source_status": {"reddit": "ok", "x": "ok"},
            "freshness_verdicts": [
                {"candidate_id": "reddit-1", "verdict": "current"}
            ],
            "clusters": [
                {
                    "title": "Migration proof",
                    "summary": "Leaders ask for migration proof.",
                    "sources": ["reddit"],
                    "engagement_total": 42,
                }
            ],
            "results": [
                {
                    "candidate_id": "reddit-1",
                    "title": "Switching workflow platforms",
                    "source": "reddit",
                    "url": "https://www.reddit.com/r/operations/live-example",
                    "published_at": "2026-07-20T10:00:00Z",
                    "summary": "@opslead needs rollout proof. Email ops@example.com.",
                    "engagement": {"score": 38, "num_comments": 4},
                    "relevance_score": 0.88,
                    "cluster": 0,
                }
            ],
        }

    def test_capability_inventory_accepts_live_apify_and_last30days_read_capabilities(self) -> None:
        inventory = self._inventory(
            connector_id="apify-and-l30d",
            provider="Apify",
            server_or_tool="apify-mcp",
            capabilities=["run_apify_actor", "run_last30days_export", "export_raw_rows"],
        )
        validated = validate_capability_inventory(inventory)
        self.assertEqual("connector-capability-inventory-v1", validated["schema_version"])
        self.assertEqual(
            {"run_apify_actor", "run_last30days_export", "export_raw_rows"},
            verified_capabilities(inventory),
        )

    def test_plan_selects_live_apify_mcp_only_when_verified(self) -> None:
        intake = self._base_intake(available_inputs=[], connectors=["apify_mcp"])
        verified_inv = self._inventory(
            connector_id="apify-mcp",
            provider="Apify",
            server_or_tool="mcp-apify",
            capabilities=["run_apify_actor", "export_raw_rows"],
            status="available_verified",
        )
        plan = build_source_plan(intake, self.registry, verified_inv)
        social_ids = {
            item["source_family_id"]
            for item in plan["selected_source_families"]
            if item["lane"] == "social_community"
        }
        self.assertIn("mapped-curated-social-export", social_ids)
        self.assertFalse(
            any(item["lane"] == "social_community" for item in plan["unresolved_requirements"])
        )

        # Unverified or missing capability must NOT select live Apify MCP.
        unverified_inv = self._inventory(
            connector_id="apify-mcp",
            provider="Apify",
            server_or_tool="mcp-apify",
            capabilities=["run_apify_actor"],
            status="available_unverified",
        )
        unverified_plan = build_source_plan(intake, self.registry, unverified_inv)
        unverified_social_ids = {
            item["source_family_id"]
            for item in unverified_plan["selected_source_families"]
            if item["lane"] == "social_community"
        }
        self.assertNotIn("mapped-curated-social-export", unverified_social_ids)

    def test_plan_selects_live_last30days_only_when_verified(self) -> None:
        intake = self._base_intake(available_inputs=[], connectors=["last30days_live"])
        verified_inv = self._inventory(
            connector_id="last30days-cli",
            provider="Last30Days",
            server_or_tool="/last30days",
            capabilities=["run_last30days_export"],
            status="available_verified",
        )
        plan = build_source_plan(intake, self.registry, verified_inv)
        social_ids = {
            item["source_family_id"]
            for item in plan["selected_source_families"]
            if item["lane"] == "social_community"
        }
        self.assertIn("last30days-social-discovery", social_ids)

        # Hint without verified capability must NOT select Last30Days.
        missing_cap_inv = self._inventory(
            connector_id="web-only",
            provider="Native",
            server_or_tool="web-search",
            capabilities=["search_public_web"],
            status="available_verified",
        )
        blocked_plan = build_source_plan(intake, self.registry, missing_cap_inv)
        blocked_social_ids = {
            item["source_family_id"]
            for item in blocked_plan["selected_source_families"]
            if item["lane"] == "social_community"
        }
        self.assertNotIn("last30days-social-discovery", blocked_social_ids)

    def test_manual_export_paths_remain_backward_compatible(self) -> None:
        intake = self._base_intake(
            available_inputs=["last30days_json", "mapped_social_export"],
            connectors=["last30days_json_import", "mapped_social_export"],
        )
        empty_inv = self._inventory(
            connector_id="none-active",
            provider="None",
            server_or_tool="none",
            capabilities=[],
            status="not_applicable",
        )
        plan = build_source_plan(intake, self.registry, empty_inv)
        social_ids = {
            item["source_family_id"]
            for item in plan["selected_source_families"]
            if item["lane"] == "social_community"
        }
        self.assertEqual(
            {"last30days-social-discovery", "mapped-curated-social-export"},
            social_ids,
        )

    def test_live_last30days_normalization_and_cli_access_route(self) -> None:
        payload = self._last30days_payload()
        default_batch = normalize_last30days(payload)
        self.assertEqual(
            "versioned_local_agent_export",
            default_batch["collection"]["access_route"],
        )

        live_batch = normalize_last30days(
            payload, access_route="live_last30days_agent_export"
        )
        self.assertEqual(
            "live_last30days_agent_export",
            live_batch["collection"]["access_route"],
        )
        self.assertEqual(0, live_batch["observations"][0]["engagement"]["prevalence_weight"])
        self.assertIn("[redacted handle]", live_batch["observations"][0]["text_excerpt"])
        self.assertIn("[redacted email]", live_batch["observations"][0]["text_excerpt"])

        with self.assertRaises(ContractError):
            normalize_last30days(payload, access_route="unverified_route")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            input_path = tmp_path / "l30d.json"
            output_path = tmp_path / "normalized.json"
            input_path.write_text(json.dumps(payload), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "normalize-social-evidence.py"),
                    "last30days",
                    str(input_path),
                    str(output_path),
                    "--access-route",
                    "live_last30days_agent_export",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            written = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(
                "live_last30days_agent_export",
                written["collection"]["access_route"],
            )

    def test_live_apify_mcp_dataset_normalizes_with_full_provenance_and_privacy(self) -> None:
        raw_dataset = [
            {
                "id": "post-991",
                "url": "https://www.reddit.com/r/ops/comments/991",
                "createdAt": "2026-07-21T14:30:00Z",
                "title": "Migration horror stories?",
                "body": "Switching broke our billing sync; contact @secretuser or lead@corp.test.",
                "authorUsername": "secretuser",
                "upvotes": 54,
                "commentsCount": 19,
            }
        ]
        mapping = {
            "schema_version": "social-export-mapping-v1",
            "batch": {
                "batch_id": "apify-mcp-live-reddit-ops",
                "created_at": "2026-07-23T12:00:00Z",
                "provider": "Apify",
                "collector": "trudax/reddit-scraper-lite",
                "collector_version": "0.1.42",
                "run_or_dataset_id": "run_abc123/dataset_xyz789",
                "query": "workflow replacement migration risk",
                "window_start": "2026-06-23T00:00:00Z",
                "window_end": "2026-07-23T00:00:00Z",
                "collection_method": "apify_mcp_live",
                "access_route": "apify_mcp_live",
                "permitted_use": "audience_research",
                "sort_mode": "relevance",
                "item_limit": 100,
                "pagination": "complete_to_limit",
                "completeness": "bounded_by_query_and_limit",
                "deduplication_control": "canonical URL and content hash",
                "bot_spam_control": "actor filter plus manual review",
            },
            "records_path": "",
            "fields": {
                "source_item_id": "id",
                "platform": None,
                "source_url": "url",
                "published_at": "createdAt",
                "unit_of_analysis": None,
                "title": "title",
                "text": "body",
                "relevance_score": None,
                "cluster_id": None,
                "role_status": None,
                "author_id": "authorUsername",
                "engagement": {
                    "upvotes": "upvotes",
                    "comments": "commentsCount",
                },
            },
            "constants": {
                "platform": "reddit",
                "unit_of_analysis": "post",
                "role_status": "unknown",
                "text_fidelity": "verbatim_public_text",
            },
        }
        batch = normalize_mapped_export(raw_dataset, mapping)
        self.assertEqual("social-observation-batch-v1", batch["schema_version"])
        self.assertEqual("Apify", batch["collection"]["provider"])
        self.assertEqual("trudax/reddit-scraper-lite", batch["collection"]["collector"])
        self.assertEqual("0.1.42", batch["collection"]["collector_version"])
        self.assertEqual("run_abc123/dataset_xyz789", batch["collection"]["run_or_dataset_id"])
        self.assertEqual("apify_mcp_live", batch["collection"]["access_route"])
        obs = batch["observations"][0]
        self.assertEqual(0, obs["engagement"]["prevalence_weight"])
        self.assertTrue(obs["author_group_token"].startswith("author-group-"))
        self.assertNotIn("secretuser", json.dumps(batch))
        self.assertNotIn("lead@corp.test", json.dumps(batch))

        # CLI must reject --access-route on mapped adapter.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data_path = tmp_path / "dataset.json"
            map_path = tmp_path / "mapping.json"
            out_path = tmp_path / "out.json"
            data_path.write_text(json.dumps(raw_dataset), encoding="utf-8")
            map_path.write_text(json.dumps(mapping), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "normalize-social-evidence.py"),
                    "mapped",
                    str(data_path),
                    str(out_path),
                    "--mapping",
                    str(map_path),
                    "--access-route",
                    "live_last30days_agent_export",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(2, proc.returncode)

    def test_skill_and_source_strategy_document_live_connectors_and_sibling_skills(self) -> None:
        skill_text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        strategy_text = (SKILL / "references" / "source-strategy.md").read_text(
            encoding="utf-8"
        )
        for token in (
            "run_apify_actor",
            "run_last30days_export",
            "live_last30days_agent_export",
            "ask-the-panel",
            "content-simulator",
            "crisis-simulator",
        ):
            self.assertIn(token, skill_text)
        for token in (
            "run_apify_actor",
            "apify_mcp_live",
            "run_last30days_export",
            "live_last30days_agent_export",
            "run-private acquisition zone",
        ):
            self.assertIn(token, strategy_text)


if __name__ == "__main__":
    unittest.main()
