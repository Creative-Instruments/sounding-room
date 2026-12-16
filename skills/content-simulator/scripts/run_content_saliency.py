#!/usr/bin/env python3
"""Create post-reaction Content Simulator attention evidence with SUM or imported PNGs."""

from __future__ import annotations

import argparse
import math
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Sequence
from uuid import uuid4

from aggregate_simulation import normalize_round1_responses, require_complete_saliency_responses
from content_simulator_lib import (
    JOBS_SCHEMA_VERSION,
    PLAN_SCHEMA_VERSION,
    SALIENCY_SCHEMA_VERSION,
    SimulationError,
    read_document,
    read_jsonl,
    read_saliency_original,
    read_saliency_png,
    saliency_assets,
    sha256_bytes,
    validate_saliency_timing,
    write_json,
)


SUM_WRAPPER = Path(__file__).resolve().parents[2] / "audience-ad-testing-lab/scripts/run-sum-saliency.py"


def _import_paths(values: Sequence[str], selectors: Sequence[str]) -> dict[str, Path]:
    overlays = {}
    for value in values:
        key, separator, filename = value.partition("=")
        if not separator or not filename or key not in selectors:
            raise SimulationError(f"Expected --overlay SELECTOR=PATH for a planned visual asset, got {value!r}.")
        if key in overlays:
            raise SimulationError(f"Duplicate --overlay for {key!r}.")
        overlays[key] = Path(filename).expanduser().resolve()
    if missing := set(selectors) - overlays.keys():
        raise SimulationError(f"Missing --overlay for {', '.join(sorted(missing))}.")
    return overlays


def _sum_overlay(
    original_bytes: bytes, output_dir: Path, condition: int, sum_repo: Path, from_pretrained: str,
    timeout: float,
) -> Path:
    # Give SUM the exact hashed bytes, even if the original path changes during inference.
    with TemporaryDirectory() as source_dir:
        original = Path(source_dir) / "original.png"
        original.write_bytes(original_bytes)
        command = [
            sys.executable, str(SUM_WRAPPER), "--img-path", str(original),
            "--output-dir", str(output_dir), "--condition", str(condition),
            "--heat-map-type", "Overlay", "--sum-repo", str(sum_repo),
        ]
        if from_pretrained:
            command.extend(["--from-pretrained", from_pretrained])
        try:
            completed = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise SimulationError(f"SUM timed out after {timeout:g} seconds.") from exc
    try:
        result = json.loads(completed.stdout)
    except ValueError:
        result = {}
    if not isinstance(result, dict):
        result = {}
    if completed.returncode or result.get("status") != "generated":
        reason = result.get("reason") or completed.stderr.strip() or "unexpected response from SUM wrapper"
        detail = str(result.get("stderr") or "").strip().splitlines()
        if detail:
            reason = f"{reason} ({detail[-1]})"
        raise SimulationError(f"SUM failed: {reason}")
    return output_dir / "original_overlay.png"


def build_index(args: argparse.Namespace) -> Path:
    plan_path = args.plan.expanduser().resolve()
    plan = read_document(plan_path, PLAN_SCHEMA_VERSION)
    visuals = list(saliency_assets(plan))
    if not visuals:
        raise SimulationError("The simulation plan has no visual assets.")

    if not args.responses:
        raise SimulationError("Pass --responses with the completed Round-1 responses.")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        raise SimulationError("--timeout must be a positive number of seconds.")
    response_paths = {path.expanduser().resolve() for path in args.responses}
    responses = [record for path in sorted(response_paths) for record in read_jsonl(path)]
    jobs = read_document(plan_path.parent / "round1-jobs.json", JOBS_SCHEMA_VERSION)["jobs"]
    accepted, _ = normalize_round1_responses(plan, jobs, responses)
    require_complete_saliency_responses(jobs, accepted)
    ripple_path = plan_path.parent / "round2-responses.jsonl"
    if ripple_path.is_file() and ripple_path.resolve() not in response_paths:
        responses.extend(read_jsonl(ripple_path))
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    validate_saliency_timing(generated_at, plan, responses)

    provider = "SUM" if args.provider == "sum" else "imported_heatmap"
    sum_repo = None
    overlays = {}
    if provider == "SUM":
        if args.overlay:
            raise SimulationError("--overlay is only for imported_heatmap.")
        repo = args.sum_repo or os.environ.get("SOUNDINGROOM_SUM_REPO") or os.environ.get("SUM_REPO")
        if not repo:
            raise SimulationError("Set --sum-repo, SOUNDINGROOM_SUM_REPO, or SUM_REPO to a SUM checkout.")
        sum_repo = Path(repo).expanduser().resolve()
        if not (sum_repo / "inference.py").is_file():
            raise SimulationError(f"SUM inference.py not found in {sum_repo}")
    else:
        selectors = [
            vid if position == 1 else f"{vid}:{position}" for vid, position, _, _ in visuals
        ]
        if len(set(selectors)) != len(selectors):
            raise SimulationError("Ambiguous overlay selectors. Use distinct variant IDs.")
        overlays = _import_paths(args.overlay, selectors)

    output_dir = (args.output_dir or plan_path.parent).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    with TemporaryDirectory(dir=output_dir) as staging_dir:
        stage = Path(staging_dir)
        output_media = output_dir / f"saliency-{uuid4().hex}"
        for index, (vid, position, asset, config) in enumerate(visuals, start=1):
            original = (plan_path.parent / asset["path"]).resolve()
            original_bytes, dimensions, original_hash = read_saliency_original(original, asset)
            if sum_repo is not None:
                overlay = _sum_overlay(
                    original_bytes, stage / "media" / f"asset-{index}", config["condition"],
                    sum_repo, args.from_pretrained, args.timeout,
                )
                indexed_overlay = output_media / overlay.relative_to(stage / "media")
            else:
                overlay = indexed_overlay = overlays[vid if position == 1 else f"{vid}:{position}"]
            overlay_bytes, overlay_dimensions = read_saliency_png(overlay)
            if overlay_dimensions != dimensions:
                raise SimulationError(f"Overlay dimensions must match the original PNG for {vid!r}, asset {position}.")
            entries.append({
                "variant_id": vid,
                "asset_position": position,
                "provider": provider,
                **config,
                "original_path": str(original),
                "original_sha256": original_hash,
                "overlay_path": str(indexed_overlay),
                "overlay_sha256": sha256_bytes(overlay_bytes),
            })

        staged_index = stage / "saliency-index.json"
        write_json(staged_index, {
            "schema_version": SALIENCY_SCHEMA_VERSION,
            "simulation_id": plan["simulation_id"],
            "status": "available",
            "provider": provider,
            "generated_after_reactions_utc": generated_at,
            "entries": entries,
        })
        if sum_repo is not None:
            (stage / "media").rename(output_media)
        target = output_dir / staged_index.name
        staged_index.replace(target)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True, help="Path to simulation-plan.json")
    parser.add_argument("--provider", choices=("sum", "imported_heatmap"), required=True)
    parser.add_argument("--output-dir", type=Path, help="Defaults to the plan's directory.")
    parser.add_argument("--responses", type=Path, action="append", default=[], help="Completed Round-1 response JSONL. Repeat for multiple files.")
    parser.add_argument("--timeout", type=float, default=300, help="Maximum seconds per SUM image (default: 300).")
    parser.add_argument("--overlay", action="append", default=[], metavar="SELECTOR=PATH", help="PNG for a variant's first image, or VARIANT_ID:N for image N > 1. Repeat for all assets.")
    parser.add_argument("--sum-repo", type=Path)
    parser.add_argument("--from-pretrained", default="")
    args = parser.parse_args(argv)
    try:
        index = build_index(args)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({"status": "blocked", "provider": args.provider, "reason": str(exc)}))
        return 2
    print(json.dumps({"status": "available", "index_path": str(index)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
