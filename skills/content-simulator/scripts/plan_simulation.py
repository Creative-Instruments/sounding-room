#!/usr/bin/env python3
"""Deterministic planner for SoundingRoom Content Simulator.

Builds frozen simulation plans, Round-1 blind counterbalanced worker jobs,
and optional Round-2 Public Ripple jobs from Round-1 responses.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import random
import re
import sys
from typing import Any, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from content_simulator_lib import (  # noqa: E402
    JOBS_SCHEMA_VERSION,
    PLAN_SCHEMA_VERSION,
    REQUEST_SCHEMA_VERSION,
    SAMPLING_MODES,
    SIMULATED_REMINDER,
    VERBALIZED_INSTRUCTIONS,
    VALID_COMPARISON_DESIGNS,
    SimulationError,
    allocate_profile_slots,
    build_situational_modifiers,
    image_media_type,
    saliency_config,
    load_panel_source,
    profile_reaction_fields,
    read_json,
    read_jsonl,
    resolve_channel_spec,
    resolve_panel_size,
    sha256_bytes,
    utc_now_iso,
    write_json,
)
from aggregate_simulation import normalize_round1_responses  # noqa: E402


PRICING_OVERRIDE = re.compile(r"(?:^|[_ -])(?:price|pricing|discount|fee|billing)(?:$|[_ -])", re.I)
PRICING_FRAME = (
    "The underlying product, delivery quality, team, and market alternatives remain identical. "
    "Focus on the stated offer or price structure. Do not infer delivery quality from price alone."
)
SINGLE_PRICING_FRAME = (
    "Assess the offer and price shown in this scenario. Hold the underlying product, delivery "
    "quality, team, and market alternatives fixed. Do not infer delivery quality from price alone."
)


def _has_pricing_override(scenarios):
    baseline = next(scenario["context_overrides"] for scenario in scenarios if scenario["is_baseline"])
    for scenario in scenarios:
        overrides = scenario["context_overrides"]
        if any(
            PRICING_OVERRIDE.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", key))
            and overrides.get(key) != baseline.get(key)
            for key in overrides.keys() | baseline.keys()
        ):
            return True
    return False


def _normalize_variants(raw_variants: Any, base_dir: Path | None, channel_id: str) -> list[dict[str, Any]]:
    if not isinstance(raw_variants, list) or not (1 <= len(raw_variants) <= 100):
        raise SimulationError("variants must be a list of 1 to 100 content items.")

    seen_ids: set[str] = set()
    variants: list[dict[str, Any]] = []
    baseline_indices: list[int] = []

    for idx, item in enumerate(raw_variants):
        if not isinstance(item, Mapping):
            raise SimulationError(f"variants[{idx}] must be an object.")
        vid = str(item.get("variant_id", f"variant-{idx + 1}")).strip()
        if not vid:
            raise SimulationError(f"variants[{idx}].variant_id cannot be empty.")
        if vid in seen_ids:
            raise SimulationError(f"Duplicate variant_id '{vid}'.")
        seen_ids.add(vid)

        label = str(item.get("label", vid)).strip() or vid
        subject = str(item.get("subject_or_headline", "")).strip()
        body = str(item.get("body", "")).strip()
        cta = str(item.get("cta", "")).strip()
        pricing_summary = str(item.get("pricing_summary", "")).strip()

        raw_assets = item.get("assets") or []
        if not isinstance(raw_assets, list):
            raise SimulationError(f"variants[{idx}].assets must be a list when provided.")
        assets: list[dict[str, Any]] = []
        for a_idx, asset in enumerate(raw_assets):
            if not isinstance(asset, Mapping):
                raise SimulationError(f"variants[{idx}].assets[{a_idx}] must be an object.")
            apath = str(asset.get("path", "")).strip()
            if not apath:
                raise SimulationError(f"variants[{idx}].assets[{a_idx}].path cannot be empty.")
            resolved_path = Path(apath)
            if not resolved_path.is_absolute() and base_dir is not None:
                candidate = base_dir / resolved_path
                if candidate.exists():
                    resolved_path = candidate
            if not resolved_path.is_file():
                raise SimulationError(f"Visual asset file not found: {resolved_path}")
            resolved_path = resolved_path.resolve()
            with resolved_path.open("rb") as image:
                header = image.read(12)
                media_type = image_media_type(header)
                if media_type is None:
                    raise SimulationError(f"variants[{idx}].assets[{a_idx}] must be a PNG, JPEG, GIF, or WebP image.")
                content_hash = sha256_bytes(header + image.read())
            assets.append(
                {
                    "asset_id": str(asset.get("asset_id", f"{vid}-asset-{a_idx + 1}")).strip(),
                    "path": str(resolved_path),
                    "media_type": media_type,
                    "caption": str(asset.get("caption", "")).strip(),
                    "exists": True,
                    "content_hash": content_hash,
                    "media_sha256": content_hash,
                }
            )

        if not (subject or body or pricing_summary or assets):
            raise SimulationError(
                f"Variant '{vid}' must supply at least one of subject_or_headline, body, pricing_summary, or assets."
            )

        raw_claims = item.get("claims") or []
        if not isinstance(raw_claims, list):
            raise SimulationError(f"variants[{idx}].claims must be a list when provided.")
        claims: list[dict[str, str]] = []
        for c_idx, claim in enumerate(raw_claims):
            if isinstance(claim, str) and claim.strip():
                claims.append({"claim_id": f"claim-{c_idx + 1}", "text": claim.strip()})
            elif isinstance(claim, Mapping) and str(claim.get("text", "")).strip():
                claims.append(
                    {
                        "claim_id": str(claim.get("claim_id", f"claim-{c_idx + 1}")).strip(),
                        "text": str(claim["text"]).strip(),
                    }
                )

        is_base = bool(item.get("is_baseline", False))
        if is_base:
            baseline_indices.append(idx)

        variant = {
            "variant_id": vid,
            "label": label,
            "is_baseline": is_base,
            "subject_or_headline": subject,
            "body": body,
            "cta": cta,
            "pricing_summary": pricing_summary,
            "assets": assets,
            "claims": claims,
        }
        if assets:
            config = saliency_config(item, channel_id)
            variant["saliency_condition"] = config["condition"]
            if config["intended_attention_target"] is not None:
                variant["intended_attention_target"] = config["intended_attention_target"]
        variants.append(variant)

    if len(baseline_indices) > 1:
        raise SimulationError("At most one variant may set is_baseline: true.")
    if not baseline_indices:
        variants[0]["is_baseline"] = True

    return variants


def _normalize_scenarios(raw_scenarios: Any) -> list[dict[str, Any]]:
    if raw_scenarios is None or (isinstance(raw_scenarios, list) and len(raw_scenarios) == 0):
        return [
            {
                "scenario_id": "baseline",
                "label": "Baseline Context",
                "is_baseline": True,
                "description": "Default audience context with no counterfactual overrides.",
                "context_overrides": {},
            }
        ]
    if not isinstance(raw_scenarios, list):
        raise SimulationError("scenarios must be a list when provided.")

    seen_ids: set[str] = set()
    scenarios: list[dict[str, Any]] = []
    baseline_indices: list[int] = []

    for idx, item in enumerate(raw_scenarios):
        if not isinstance(item, Mapping):
            raise SimulationError(f"scenarios[{idx}] must be an object.")
        sid = str(item.get("scenario_id", f"scenario-{idx + 1}")).strip()
        if not sid:
            raise SimulationError(f"scenarios[{idx}].scenario_id cannot be empty.")
        if sid in seen_ids:
            raise SimulationError(f"Duplicate scenario_id '{sid}'.")
        seen_ids.add(sid)

        overrides = item.get("context_overrides") or {}
        if not isinstance(overrides, Mapping):
            raise SimulationError(f"scenarios[{idx}].context_overrides must be an object.")

        is_base = bool(item.get("is_baseline", False))
        if is_base:
            baseline_indices.append(idx)

        scenarios.append(
            {
                "scenario_id": sid,
                "label": str(item.get("label", sid)).strip() or sid,
                "is_baseline": is_base,
                "description": str(item.get("description", "")).strip(),
                "context_overrides": {str(k): str(v) for k, v in overrides.items()},
            }
        )

    if len(baseline_indices) > 1:
        raise SimulationError("At most one scenario may set is_baseline: true.")
    if not baseline_indices:
        scenarios[0]["is_baseline"] = True

    return scenarios


def _resolve_mode_and_design(
    variant_count: int,
    scenario_count: int,
    requested_design: str,
) -> tuple[str, str]:
    if requested_design not in VALID_COMPARISON_DESIGNS:
        raise SimulationError(
            f"Unsupported comparison_design '{requested_design}'. Allowed: {sorted(VALID_COMPARISON_DESIGNS)}."
        )

    if scenario_count >= 2:
        mode = "what_if"
    elif variant_count == 1:
        mode = "single_diagnostic"
    else:
        mode = "ab_comparison"

    if variant_count == 1:
        if requested_design in {"auto", "single_exposure", "paired_isolated", "between_subject"}:
            return mode, "single_exposure"
        raise SimulationError("comparison_design 'side_by_side' requires at least 2 variants.")

    if requested_design == "auto":
        return mode, ("paired_isolated" if variant_count <= 4 else "between_subject")

    if requested_design == "single_exposure":
        raise SimulationError("comparison_design 'single_exposure' is only valid when N = 1.")

    if requested_design == "side_by_side" and variant_count > 4:
        raise SimulationError("comparison_design 'side_by_side' supports 2 to 4 variants max.")

    return mode, requested_design


def _blind_exposure_payload(variant: Mapping[str, Any], option: int, label: str) -> dict[str, Any]:
    return {
        "variant_id": f"option-{option}",
        "blind_label": label,
        "subject_or_headline": variant["subject_or_headline"],
        "body": variant["body"],
        "cta": variant["cta"],
        "pricing_summary": variant["pricing_summary"],
        "assets": [
            {"asset_id": f"asset-{index}", "media_type": asset["media_type"], "caption": asset["caption"]}
            for index, asset in enumerate(variant["assets"], start=1)
        ],
        "claims": [
            {"claim_id": f"claim-{index}", "text": claim["text"]}
            for index, claim in enumerate(variant["claims"], start=1)
        ],
    }


def _round1_exposure(variants: Sequence[Mapping[str, Any]], side_by_side: bool) -> dict[str, Any]:
    items = [
        _blind_exposure_payload(variant, index, f"Option {index}" if side_by_side else "Content A")
        for index, variant in enumerate(variants, start=1)
    ]
    variant_map = {item["variant_id"]: variant["variant_id"] for item, variant in zip(items, variants)}
    claim_map = {
        item["variant_id"]: {
            blind["claim_id"]: original["claim_id"]
            for blind, original in zip(item["claims"], variant["claims"])
        }
        for item, variant in zip(items, variants) if item["claims"]
    }
    exposure = {"shown_order": list(variant_map), "items": items} if side_by_side else items[0]
    return {"exposure": exposure, "variant_map": variant_map, "claim_map": claim_map}


def plan_simulation(
    request: Mapping[str, Any],
    output_dir: Path | None = None,
    base_dir: Path | None = None,
    *,
    sampling_mode: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build deterministic simulation-plan.json and round1-jobs.json payloads."""
    if not isinstance(request, Mapping):
        raise SimulationError("Simulation request must be a JSON object.")

    schema_version = request.get("schema_version")
    if schema_version is not None and schema_version != REQUEST_SCHEMA_VERSION:
        raise SimulationError(
            f"Unexpected schema_version '{schema_version}'. Expected '{REQUEST_SCHEMA_VERSION}'."
        )

    simulation_id = str(request.get("simulation_id", "content-sim-run")).strip() or "content-sim-run"
    title = str(request.get("title", "Content Simulation")).strip() or "Content Simulation"
    decision_question = str(request.get("decision_question", "")).strip()
    raw_seed = request.get("seed", 42)
    try:
        seed = int(raw_seed)
    except (ValueError, TypeError, OverflowError) as exc:
        raise SimulationError("seed must be an integer.") from exc
    if isinstance(raw_seed, bool) or isinstance(raw_seed, float) and raw_seed != seed:
        raise SimulationError("seed must be an integer.")

    sampling_mode = request.get("sampling_mode", "standard") if sampling_mode is None else sampling_mode
    if sampling_mode not in SAMPLING_MODES:
        raise SimulationError("sampling_mode must be standard, verbalized, or verbalized_tail.")
    sampling_job = (
        {"sampling_mode": sampling_mode, "sampling_instruction": VERBALIZED_INSTRUCTIONS[sampling_mode]}
        if sampling_mode in VERBALIZED_INSTRUCTIONS else {}
    )

    channel_spec = resolve_channel_spec(
        channel_id=str(request.get("channel", "")),
        custom_channel=request.get("custom_channel"),
        primary_goal_actions=request.get("primary_goal_actions"),
    )

    variants = _normalize_variants(request.get("variants"), base_dir, channel_spec["channel_id"])
    scenarios = _normalize_scenarios(request.get("scenarios"))
    pricing_job = {}
    if channel_spec["channel_id"] == "pitch_and_pricing" or _has_pricing_override(scenarios):
        pricing_job["pricing_frame"] = SINGLE_PRICING_FRAME if len(variants) == 1 else PRICING_FRAME

    mode, comparison_design = _resolve_mode_and_design(
        variant_count=len(variants),
        scenario_count=len(scenarios),
        requested_design=str(request.get("comparison_design", "auto") or "auto").strip(),
    )

    panel_loaded = load_panel_source(request.get("panel_source"), base_dir=base_dir)
    preset = str(request.get("panel_preset", "standard") or "standard").strip()
    custom_size = request.get("panel_size")
    panel_size = resolve_panel_size(preset, custom_size, len(panel_loaded["profiles"]))

    slot_counts = allocate_profile_slots(panel_loaded["profiles"], panel_size)
    profiles_with_slots: list[dict[str, Any]] = []
    panelists: list[dict[str, Any]] = []
    panelist_seq = 0

    for p_idx, (profile, slots) in enumerate(zip(panel_loaded["profiles"], slot_counts)):
        enriched_profile = dict(profile)
        enriched_profile["allocated_slots"] = slots
        profiles_with_slots.append(enriched_profile)

        for rep_idx in range(slots):
            panelist_seq += 1
            modifiers = build_situational_modifiers(p_idx, rep_idx, seed)
            panelists.append(
                {
                    "panelist_id": f"panelist-{panelist_seq:03d}",
                    "grounded_profile_id": profile["grounded_profile_id"],
                    "segment_id": profile["segment_id"],
                    "segment_name": profile["segment_name"],
                    "persona_archetype_id": profile["persona_archetype_id"],
                    "display_name": profile["display_name"],
                    "role_context": profile["role_context"],
                    "decision_context": profile["decision_context"],
                    "motivations": profile["motivations"],
                    "anxieties": profile["anxieties"],
                    "objections": profile["objections"],
                    "proof_needs": profile["proof_needs"],
                    "context_attributes": profile["context_attributes"],
                    "replicate_index": rep_idx + 1,
                    "situational_modifiers": modifiers,
                    **profile_reaction_fields(profile),
                }
            )

    raw_ripple = request.get("ripple") or {}
    if not isinstance(raw_ripple, Mapping):
        raise SimulationError("ripple must be an object when provided.")
    ripple_config = {
        "enabled": bool(raw_ripple.get("enabled", False)),
        "positive_seeds": max(1, int(raw_ripple.get("positive_seeds", 2))),
        "critical_seeds": max(1, int(raw_ripple.get("critical_seeds", 2))),
        "custom_seed_replies": list(raw_ripple.get("custom_seed_replies") or []),
    }

    # Build deterministic, counterbalanced Round-1 jobs
    rng = random.Random(seed)
    jobs: list[dict[str, Any]] = []
    assignments_by_panelist: dict[str, list[dict[str, Any]]] = {}
    if comparison_design == "between_subject":
        var_order = list(variants)
        rng.shuffle(var_order)
        if len(variants) <= len(panelists):
            # Each profile and each segment occupies a contiguous portion of the
            # rotation, while the rotation carries across segment boundaries.
            strata = defaultdict(lambda: defaultdict(list))
            for panelist in panelists:
                strata[panelist["segment_id"]][panelist["grounded_profile_id"]].append(panelist)
            offset = 0
            for profiles in strata.values():
                for members in profiles.values():
                    for index, panelist in enumerate(members):
                        variant = var_order[(offset + index) % len(variants)]
                        assignments_by_panelist[panelist["panelist_id"]] = [variant]
                    offset += len(members)
        else:
            # Guarantee every variant is shown when there are fewer panelists than variants.
            assignments_by_panelist = {panelist["panelist_id"]: [] for panelist in panelists}
            for index, variant in enumerate(var_order):
                panelist = panelists[index % len(panelists)]
                assignments_by_panelist[panelist["panelist_id"]].append(variant)

    for s_idx, scenario in enumerate(scenarios, start=1):
        for p_idx, panelist in enumerate(panelists):
            side_by_side = comparison_design == "side_by_side"
            if comparison_design == "between_subject":
                assigned = assignments_by_panelist[panelist["panelist_id"]]
            else:
                shift = (p_idx + seed) % len(variants)
                assigned = variants[shift:] + variants[:shift]
            exposures = [assigned] if side_by_side else [[variant] for variant in assigned]
            for position, exposure in enumerate(exposures, start=1):
                slot = "sbs" if side_by_side else f"v{position:02d}"
                jobs.append({
                    "job_id": f"r1-{panelist['panelist_id']}-{slot}-s{s_idx:02d}",
                    "round": 1,
                    "simulation_id": simulation_id,
                    "mode": mode,
                    "comparison_design": comparison_design,
                    "panelist": panelist,
                    "scenario": scenario,
                    "channel": channel_spec,
                    **pricing_job,
                    **sampling_job,
                    **_round1_exposure(exposure, side_by_side),
                })

    round2_estimated = len(jobs) if (ripple_config["enabled"] and comparison_design != "side_by_side") else (
        len(jobs) * len(variants) if ripple_config["enabled"] else 0
    )

    plan: dict[str, Any] = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "created_at": utc_now_iso(),
        "reminder": SIMULATED_REMINDER,
        "simulation_id": simulation_id,
        "title": title,
        "decision_question": decision_question,
        "mode": mode,
        "comparison_design": comparison_design,
        "seed": seed,
        **({"sampling_mode": sampling_mode} if sampling_job else {}),
        "channel": channel_spec,
        "panel": {
            "source_type": panel_loaded["source_type"],
            "panel_id": panel_loaded["panel_id"],
            "panel_name": panel_loaded["panel_name"],
            "panel_version": panel_loaded["panel_version"],
            "panel_sha256": panel_loaded["panel_sha256"],
            "preset": preset,
            "panel_size": panel_size,
            "grounded_profile_count": len(profiles_with_slots),
            "segment_count": len(panel_loaded["segments"]),
            "segments": panel_loaded["segments"],
            "profiles": profiles_with_slots,
            "panelists": panelists,
        },
        "variants": variants,
        "scenarios": scenarios,
        "ripple": ripple_config,
        "call_budget": {
            "round1_jobs": len(jobs),
            "round2_estimated_jobs": round2_estimated,
            "total_planned_calls": len(jobs) + round2_estimated,
        },
    }

    jobs_doc: dict[str, Any] = {
        "schema_version": JOBS_SCHEMA_VERSION,
        "created_at": plan["created_at"],
        "simulation_id": simulation_id,
        "round": 1,
        "job_count": len(jobs),
        "jobs": jobs,
    }

    if output_dir is not None:
        write_json(output_dir / "simulation-plan.json", plan)
        write_json(output_dir / "round1-jobs.json", jobs_doc)

    return plan, jobs_doc


def _select_ripple_seeds(
    cell_responses: Sequence[Mapping[str, Any]],
    action_polarity: Mapping[str, str],
    panelist_lookup: Mapping[str, Mapping[str, Any]],
    positive_limit: int,
    critical_limit: int,
    custom_seeds: Sequence[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    supportive: list[dict[str, Any]] = []
    critical: list[dict[str, Any]] = []

    for seed_idx, item in enumerate(custom_seeds, start=1):
        stance = str(item.get("stance", "critical")).strip().lower()
        entry = {
            "seed_id": f"custom-seed-{seed_idx}",
            "stance": "supportive" if stance == "supportive" else "critical",
            "speaker_profile": str(item.get("speaker_profile", "Industry peer")).strip(),
            "action": str(item.get("action", "custom_seed")).strip(),
            "text": str(item.get("text", "")).strip(),
        }
        if entry["text"]:
            if entry["stance"] == "supportive":
                supportive.append(entry)
            else:
                critical.append(entry)

    pos_candidates: list[tuple[int, int, str, dict[str, Any]]] = []
    crit_candidates: list[tuple[int, int, str, dict[str, Any]]] = []

    for rec in cell_responses:
        text = str(rec.get("artifact_text", "")).strip()
        if not text:
            continue
        action = str(rec.get("action", "")).strip()
        pol = action_polarity.get(action, "neutral")
        conf = int(rec.get("confidence", 3) or 3)
        pan = panelist_lookup.get(str(rec.get("panelist_id", "")), {})
        speaker = f"{pan.get('display_name', 'Panelist')} ({pan.get('segment_name', 'Audience')})"
        item = {
            "seed_id": f"r1-seed-{rec.get('panelist_id', 'x')}",
            "panelist_id": rec["panelist_id"],
            "stance": "supportive" if pol in {"primary_goal", "positive"} else "critical",
            "speaker_profile": speaker,
            "action": action,
            "text": text,
        }
        if pol in {"primary_goal", "positive"}:
            priority = 2 if pol == "primary_goal" else 1
            pos_candidates.append((priority, conf, text, item))
        elif pol == "negative":
            crit_candidates.append((2, conf, text, item))

    pos_candidates.sort(key=lambda t: (-t[0], -t[1], -len(t[2]), t[3]["seed_id"]))
    crit_candidates.sort(key=lambda t: (-t[0], -t[1], -len(t[2]), t[3]["seed_id"]))

    for _, _, _, item in pos_candidates:
        if len(supportive) >= positive_limit:
            break
        supportive.append(item)

    for _, _, _, item in crit_candidates:
        if len(critical) >= critical_limit:
            break
        critical.append(item)

    return {"supportive_replies": supportive, "critical_replies": critical}


def build_ripple_jobs(run_dir: Path, output_dir: Path | None = None) -> dict[str, Any]:
    """Generate Round-2 Public Ripple jobs from a completed Round-1 run directory."""
    plan = read_json(run_dir / "simulation-plan.json")
    r1_records_raw = read_jsonl(run_dir / "round1-responses.jsonl")

    jobs = read_json(run_dir / "round1-jobs.json")["jobs"]
    r1_records, rejected = normalize_round1_responses(plan, jobs, r1_records_raw)
    for row in rejected:
        if row["reason"].startswith("confidence must"):
            raise SimulationError(row["reason"])

    if not r1_records:
        raise SimulationError("No Round-1 responses found to build Round-2 Public Ripple jobs.")

    channel = plan["channel"]
    action_polarity = {a["id"]: a["polarity"] for a in channel["actions"]}
    panelist_lookup = {p["panelist_id"]: p for p in plan["panel"]["panelists"]}
    variant_lookup = {v["variant_id"]: v for v in plan["variants"]}
    scenario_lookup = {s["scenario_id"]: s for s in plan["scenarios"]}
    ripple_cfg = plan.get("ripple") or {}
    pos_limit = max(1, int(ripple_cfg.get("positive_seeds", 2)))
    crit_limit = max(1, int(ripple_cfg.get("critical_seeds", 2)))
    custom_seeds = ripple_cfg.get("custom_seed_replies") or []

    # Group Round-1 responses by (variant_id, scenario_id)
    by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in r1_records:
        vid = str(rec.get("variant_id", "")).strip()
        sid = str(rec.get("scenario_id", "")).strip()
        if vid in variant_lookup and sid in scenario_lookup:
            by_cell.setdefault((vid, sid), []).append(rec)

    r2_jobs: list[dict[str, Any]] = []
    seeds_by_cell: dict[str, dict[str, list[dict[str, Any]]]] = {}

    for (vid, sid), recs in sorted(by_cell.items()):
        shown_seeds = {"supportive_replies": {}, "critical_replies": {}}
        variant = variant_lookup[vid]
        scenario = scenario_lookup[sid]
        for rec in recs:
            pid = str(rec.get("panelist_id", "")).strip()
            panelist = panelist_lookup.get(pid)
            if not panelist:
                continue
            thread = _select_ripple_seeds(
                [row for row in recs if row["panelist_id"] != pid],
                action_polarity, panelist_lookup, pos_limit, crit_limit, custom_seeds,
            )
            for stance, seeds in thread.items():
                shown_seeds[stance].update((seed["seed_id"], seed) for seed in seeds)
            r2_jobs.append(
                {
                    "job_id": f"r2-{len(r2_jobs) + 1:04d}",
                    "round": 2,
                    "simulation_id": plan["simulation_id"],
                    "panelist": panelist,
                    "scenario": scenario,
                    "channel": channel,
                    **_round1_exposure([variant], side_by_side=False),
                    "round1_stance": {
                        "action": rec.get("action"),
                        "reaction_summary": rec.get("reaction_summary", ""),
                        "artifact_text": rec.get("artifact_text", ""),
                    },
                    "public_thread_context": thread,
                }
            )

        seeds_by_cell[f"{vid}::{sid}"] = {stance: list(seeds.values()) for stance, seeds in shown_seeds.items()}

    r2_doc = {
        "schema_version": JOBS_SCHEMA_VERSION,
        "created_at": utc_now_iso(),
        "simulation_id": plan["simulation_id"],
        "round": 2,
        "job_count": len(r2_jobs),
        "seeds_by_cell": seeds_by_cell,
        "jobs": r2_jobs,
    }

    target_dir = output_dir or run_dir
    write_json(target_dir / "round2-ripple-jobs.json", r2_doc)
    return r2_doc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Plan a SoundingRoom Content Simulator run or generate Round-2 Public Ripple jobs."
    )
    parser.add_argument("--request", type=Path, help="Path to simulation-request.json")
    parser.add_argument("--ripple-from", type=Path, help="Existing run directory with round1-responses.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory to write plan and job files")
    parser.add_argument("--sampling-mode", choices=SAMPLING_MODES, help="Override request sampling mode (standard by default).")
    args = parser.parse_args(argv)

    try:
        if args.ripple_from:
            r2_doc = build_ripple_jobs(args.ripple_from, output_dir=args.output_dir)
            print(
                f"Prepared {r2_doc['job_count']} Round-2 Public Ripple jobs -> "
                f"{args.output_dir / 'round2-ripple-jobs.json'}"
            )
            return 0

        if not args.request:
            raise SimulationError("Provide either --request <simulation-request.json> or --ripple-from <run_dir>.")

        req = read_json(args.request)
        plan, _ = plan_simulation(
            req, output_dir=args.output_dir, base_dir=args.request.parent, sampling_mode=args.sampling_mode,
        )
        budget = plan["call_budget"]
        print(f"SoundingRoom Content Simulator — Plan Ready ({plan['simulation_id']})")
        print(f"  {SIMULATED_REMINDER}")
        print(f"  Mode: {plan['mode']} | Design: {plan['comparison_design']} | Channel: {plan['channel']['label']}")
        print(
            f"  Audience: {plan['panel']['panel_name']} | Preset: {plan['panel']['preset']} "
            f"| Panelists: {plan['panel']['panel_size']} across {plan['panel']['grounded_profile_count']} grounded profiles"
        )
        print(
            f"  Variants: {len(plan['variants'])} | Scenarios: {len(plan['scenarios'])} "
            f"| Public Ripple: {'enabled' if plan['ripple']['enabled'] else 'off'}"
        )
        print(
            f"  Planned model calls: Round 1 = {budget['round1_jobs']}, "
            f"Round 2 = {budget['round2_estimated_jobs']}, Total = {budget['total_planned_calls']}"
        )
        return 0
    except (ValueError, TypeError, OverflowError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
