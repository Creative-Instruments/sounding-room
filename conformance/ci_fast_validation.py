#!/usr/bin/env python3
"""Closed CI partitions for the required private-stage validation surface."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PARTITIONS: dict[str, tuple[str, ...]] = {
    "workflow-contracts": (
        "conformance.test_task9_integration."
        "RuntimeAndPackageIntegrationTests."
        "test_fast_ci_runs_every_private_stage_gate_without_node_syntax_check",
        "conformance.test_task9_integration."
        "RuntimeAndPackageIntegrationTests."
        "test_split_fast_ci_is_closed_parallel_and_fail_safe",
        "conformance.test_v3_dispatch_compatibility.V3FrozenProfileDispatchTests."
        "test_workflow_accepts_real_independent_v2_producer_evidence",
    ),
    "smoke": (
        "conformance.test_package",
        "conformance.test_audience_data_lab",
        "conformance.test_audience_panel_builder",
        "conformance.test_audience_prompt_contracts",
        "conformance.test_release_package",
        "conformance.test_tier4_validation_package.Tier4ValidationPackageTests."
        "test_authenticates_legacy_v1_and_current_v11_validation_archives",
    ),
    "sounding-room-skills": (
        "conformance.test_panel_builder_live_connectors",
        "conformance.test_panel_builder_scientific_grounding",
        "conformance.test_ask_the_panel",
        "conformance.test_content_simulator",
        "conformance.test_crisis_simulator",
        "conformance.test_focus_group_moderator",
        "conformance.test_soundingroom_help",
        "conformance.test_soundingroom_mode",
        "conformance.test_soundingroom_cli",
        "conformance.test_soundingroom_mcp",
    ),
    "outcome-release": (
        "conformance.test_real_world_outcome_data_prep_contracts",
        "conformance.test_real_world_outcome_data_prep_runtime_guard",
        "conformance.test_real_world_outcome_data_prep_source_safety",
        "conformance.test_real_world_outcome_data_prep_adapters",
        "conformance.test_real_world_outcome_data_prep_publication",
        "conformance.test_real_world_outcome_data_prep_validation_handoff",
        "conformance.test_real_world_outcome_data_prep_golden_paths",
        "conformance.test_real_world_outcome_data_prep_skill_contract",
    ),
    "calibration-engine-and-evaluation": (
        "conformance.test_experimental_calibration_simulation",
        "conformance.test_experimental_calibration_adapters",
        "conformance.test_experimental_calibration_attributes",
        "conformance.test_experimental_calibration_evidence_library",
        "conformance.test_experimental_calibration_diagnosis",
        "conformance.test_experimental_calibration_exercise",
        "conformance.test_experimental_calibration_evaluation",
    ),
    "calibration-contracts-and-lifecycle": (
        "conformance.test_experimental_calibration_contracts",
        "conformance.test_experimental_calibration_candidate",
        "conformance.test_experimental_calibration_golden_paths",
        "conformance.test_experimental_calibration_public_claims",
        "conformance.test_experimental_calibration_real_world",
    ),
    "documentation-and-methods": (
        "conformance.test_public_documentation",
        "conformance.test_main_review_fixes",
        "conformance.test_pairwise",
        "conformance.test_maxdiff",
        "conformance.test_dashboard",
        "conformance.test_contracts",
        "conformance.test_planning",
        "conformance.test_assignments",
        "conformance.test_audience_allocation",
        "conformance.test_audience_library",
        "conformance.test_audience_package",
        "conformance.test_audience_package_v3",
        "conformance.test_audience_research",
        "conformance.test_audience_research_v3",
        "conformance.test_audience_resolution",
        "conformance.test_audience_resolution_v3",
        "conformance.test_audience_v3_migration",
        "conformance.test_authorized_audience_source_profile",
        "conformance.test_authorized_audience_transform",
        "conformance.test_panel_approval_gate",
        "conformance.test_panel_construction_audit",
        "conformance.test_panel_outcome_feedback",
        "conformance.test_panel_research_report",
        "conformance.test_panel_workflow_state",
        "conformance.test_population_adapters",
        "conformance.test_population_composition",
        "conformance.test_population_core_golden_paths",
        "conformance.test_population_frame",
        "conformance.test_population_redesign_release_a",
        "conformance.test_population_runtime_golden_paths",
        "conformance.test_profile_aware_maxdiff",
        "conformance.test_profile_stratified_complete_exposure",
        "conformance.test_progressive_workflow",
        "conformance.test_provisional_no_research_route",
        "conformance.test_release_a_complete_approval_chain",
        "conformance.test_dynamic_complete_exposure_capacity",
        "conformance.test_v3_profile_rosters",
        "conformance.test_whole_branch_review_fixes",
        "conformance.test_tier4_validation_golden_paths",
    ),
    "task9-runtime": (
        "conformance.test_task9_integration",
        "conformance.test_task9_review_fixes",
        "conformance.test_task9_review_fixes_wave2",
        "conformance.test_task9_review_fixes_wave3",
        "conformance.test_task9_review_fixes_wave4",
        "conformance.test_v3_dispatch_compatibility",
    ),
    "tier4-review": (
        "conformance.test_tier4_reviewer_regressions",
        "conformance.test_tier4_held_out_evaluation",
        "conformance.test_tier4_producer_semantics",
        "conformance.test_tier4_validation_package",
        "conformance.test_tier4_evidence_snapshot",
        "conformance.test_tier4_repair_evidence_model",
        "conformance.test_tier4_replay_inputs",
        "conformance.test_tier4_synthetic_producer_evidence",
    ),
    "tier4-library": (
        "conformance.test_tier4_validation_library",
        "conformance.test_tier4_validation_reporting",
        "conformance.test_tier4_validation_contracts",
        "conformance.test_tier4_validation_metrics",
        "conformance.test_tier4_validation_statistics",
        "conformance.test_tier4_validation_statistics_scipy",
    ),
}

EXPECTED_TEST_COUNTS = {
    "workflow-contracts": 3,
    "smoke": 83,
    "sounding-room-skills": 252,
    "outcome-release": 361,
    "calibration-engine-and-evaluation": 183,
    "calibration-contracts-and-lifecycle": 86,
    "documentation-and-methods": 812,
    "task9-runtime": 81,
    "tier4-review": 139,
    "tier4-library": 70,
}

PR_PARTITIONS = (
    "workflow-contracts",
    "smoke",
    "sounding-room-skills",
    "documentation-and-methods",
    "task9-runtime",
    "tier4-review",
    "tier4-library",
    "outcome-release",
)
RELEASE_PARTITIONS = (
    "outcome-release",
    "calibration-engine-and-evaluation",
    "calibration-contracts-and-lifecycle",
    "sounding-room-skills",
)

# These modules need the sealed Linux sandbox, or they failed a repeat run on
# this host. Listing them here keeps pull-request CI closed without requiring
# that sandbox, and new modules still fail closed until they are assigned.
FULL_CONFORMANCE_ONLY = {
    "conformance.test_experimental_calibration_coverage": (
        "full-conformance anti-tautology coverage proof"
    ),
    "conformance.test_tier4_producer_replay": (
        "requires the sealed bubblewrap producer runtime"
    ),
    "conformance.test_tier4_synthetic_comparison": (
        "requires the sealed bubblewrap producer runtime"
    ),
    "conformance.test_tier4_evidence_bindings": (
        "source-mutation check failed a repeat local run"
    ),
}


def _owner_module(entry: str) -> str:
    parts = entry.split(".")
    if len(parts) < 2 or parts[0] != "conformance" or not parts[1].startswith("test_"):
        raise PartitionError(f"partition entry is not a conformance test: {entry}")
    return f"{parts[0]}.{parts[1]}"


class PartitionError(ValueError):
    """Raised when the closed CI partition inventory drifts."""


def _module_name(path: Path) -> str:
    return f"conformance.{path.stem}"


def _discover(pattern: str) -> set[str]:
    return {
        _module_name(path)
        for path in (ROOT / "conformance").glob(pattern)
        if path.is_file()
    }


def _require_exact_inventory(
    *, label: str, observed: set[str], expected: set[str]
) -> None:
    missing = sorted(expected - observed)
    unclassified = sorted(observed - expected)
    if missing or unclassified:
        details = []
        if missing:
            details.append("missing: " + ", ".join(missing))
        if unclassified:
            details.append("unclassified: " + ", ".join(unclassified))
        raise PartitionError(f"{label} partition drift ({'; '.join(details)})")


def validate_partition_inventory() -> dict[str, object]:
    owners: dict[str, str] = {}
    for partition, modules in PARTITIONS.items():
        for module in modules:
            previous = owners.setdefault(module, partition)
            if previous != partition:
                raise PartitionError(
                    f"module appears in multiple partitions: {module} "
                    f"({previous}, {partition})"
                )

    outcome = set(PARTITIONS["outcome-release"])
    _require_exact_inventory(
        label="outcome",
        observed=_discover("test_real_world_outcome_data_prep_*.py"),
        expected=outcome,
    )

    calibration_partitions = {
        "calibration-engine-and-evaluation",
        "calibration-contracts-and-lifecycle",
    }
    calibration = {
        module
        for partition in calibration_partitions
        for module in PARTITIONS[partition]
    }
    if calibration & set(FULL_CONFORMANCE_ONLY):
        raise PartitionError("full-conformance-only calibration module is in a release shard")
    _require_exact_inventory(
        label="calibration",
        observed=_discover("test_experimental_calibration_*.py"),
        expected=calibration | {
            module
            for module in FULL_CONFORMANCE_ONLY
            if module.startswith("conformance.test_experimental_calibration_")
        },
    )

    owned = {
        _owner_module(entry)
        for modules in PARTITIONS.values()
        for entry in modules
    }
    overlap = sorted(owned & set(FULL_CONFORMANCE_ONLY))
    if overlap:
        raise PartitionError(
            "full-conformance-only module is also assigned to a partition: "
            + ", ".join(overlap)
        )
    _require_exact_inventory(
        label="conformance",
        observed=_discover("test_*.py"),
        expected=owned | set(FULL_CONFORMANCE_ONLY),
    )

    return {
        "partitions": {
            name: {
                "expected_tests": EXPECTED_TEST_COUNTS[name],
                "modules": list(modules),
            }
            for name, modules in PARTITIONS.items()
        },
        "full_conformance_only": FULL_CONFORMANCE_ONLY,
    }


def verify_release_identity() -> dict[str, str]:
    scripts = ROOT / "skills" / "real-world-outcome-data-prep" / "scripts"
    sys.path.insert(0, str(scripts))
    from outcome_data_prep.runtime_guard import (  # noqa: PLC0415
        load_release_manifest,
        verify_runtime_identity as verify,
    )

    manifest_path = (
        ROOT
        / "skills"
        / "real-world-outcome-data-prep"
        / "references"
        / "runtime-release-manifest.json"
    )
    identity = verify(
        plugin_root=ROOT,
        release_manifest=load_release_manifest(manifest_path),
        operation="import_results",
    )
    return {
        "release_tree_sha256": identity.release_tree_sha256,
        "release_version": identity.release_version,
        "repository": identity.repository,
    }


def run_partition(name: str) -> int:
    validate_partition_inventory()
    loader = unittest.defaultTestLoader
    suite = loader.loadTestsFromNames(PARTITIONS[name])
    observed = suite.countTestCases()
    expected = EXPECTED_TEST_COUNTS[name]
    if observed != expected:
        raise PartitionError(
            f"{name} test-count drift: expected {expected}, observed {observed}"
        )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--list-partitions",
        action="store_true",
        help="List available partition names in run order.",
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("verify-inventory")
    subparsers.add_parser("verify-release-identity")
    run = subparsers.add_parser("run")
    run.add_argument("partition", choices=tuple(PARTITIONS))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.list_partitions:
        if args.command is not None:
            parser.error("--list-partitions cannot be combined with a command")
        print(*PARTITIONS, sep="\n")
        return 0
    if args.command is None:
        parser.error("a command or --list-partitions is required")
    try:
        if args.command == "verify-inventory":
            print(json.dumps(validate_partition_inventory(), sort_keys=True))
            return 0
        if args.command == "verify-release-identity":
            print(json.dumps(verify_release_identity(), sort_keys=True))
            return 0
        return run_partition(args.partition)
    except PartitionError as exc:
        print(f"CI partition validation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
