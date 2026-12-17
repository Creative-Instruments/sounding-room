#!/usr/bin/env python3
"""Deterministic aggregation engine for SoundingRoom Content Simulator.

Computes exact action-outcome distributions, primary-goal conversion rates,
A/B variant deltas, What-If scenario shifts, segment breakdowns, diagnostic
dimension means, and optional Round-2 Public Ripple shift matrices.
"""

from __future__ import annotations

import argparse
import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
import re
import sys
from tempfile import NamedTemporaryFile
from typing import Any, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from content_simulator_lib import (  # noqa: E402
    JOBS_SCHEMA_VERSION,
    PLAN_SCHEMA_VERSION,
    RESULTS_SCHEMA_VERSION,
    SALIENCY_PROVIDERS,
    SALIENCY_SCHEMA_VERSION,
    SIMULATED_REMINDER,
    SimulationError,
    read_document,
    read_jsonl,
    read_saliency_original,
    read_saliency_png,
    saliency_assets,
    response_quality,
    select_verbalized_response,
    VERBALIZED_INSTRUCTIONS,
    sha256_bytes,
    utc_now_iso,
    validate_saliency_timing,
    wilson_interval_95,
    write_json,
)

from ssr_scorer import score_texts, summarize_pmf  # noqa: E402


MIN_COMPARISON_COVERAGE = 0.8
COMPARISON_COVERAGE_NOTE = (
    f"Each cell needs at least {MIN_COMPARISON_COVERAGE:.0%} of its planned exposures "
    "and at least one accepted response."
)
NO_OBJECTION = re.compile(r"^none\s*[-–—,:.]", re.IGNORECASE)


def _goal_first_ranks(actions, goals):
    return {action["id"]: (action["id"] not in goals, index) for index, action in enumerate(actions)}


def _coverage(accepted: int, planned: int) -> dict[str, Any]:
    return {
        "accepted": accepted,
        "planned": planned,
        "complete": accepted > 0 and accepted >= MIN_COMPARISON_COVERAGE * planned,
    }


def _pct(rate: float) -> float:
    return round(rate * 100.0, 1)


def _delta_pts(new_rate: float, base_rate: float) -> float:
    return round((new_rate - base_rate) * 100.0, 1)


def _flatten_round1_records(raw_records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    flattened: list[dict[str, Any]] = []
    for rec in raw_records:
        if isinstance(rec.get("evaluations"), list):
            preferred = rec.get("preferred_variant_id")
            pref_reason = rec.get("preference_reason", "")
            for ev in rec["evaluations"]:
                if not isinstance(ev, Mapping):
                    continue
                item = dict(ev)
                item["job_id"] = rec.get("job_id")
                item["panelist_id"] = rec.get("panelist_id")
                item["scenario_id"] = rec.get("scenario_id")
                item["preferred_variant_id"] = preferred
                item["preference_reason"] = pref_reason
                flattened.append(item)
        else:
            flattened.append(dict(rec))
    return flattened


def _validate_round1_record(
    rec: Mapping[str, Any],
    assignments: Mapping[str, tuple[str, Mapping[str, str], str]],
    valid_action_ids: set[str],
    required_dim_ids: Sequence[str],
    job_claim_maps: Mapping[str, Mapping[str, Mapping[str, str]]],
) -> tuple[bool, str | None, dict[str, Any] | None]:
    job_id = str(rec.get("job_id", "")).strip()
    pid = str(rec.get("panelist_id", "")).strip()
    vid = str(rec.get("variant_id", "")).strip()
    sid = str(rec.get("scenario_id", "")).strip()
    action = str(rec.get("action", "")).strip()

    if job_id not in assignments:
        return False, f"Unknown job_id '{job_id}'", None
    assigned_pid, variants, assigned_sid = assignments[job_id]
    if pid != assigned_pid or sid != assigned_sid or vid not in variants:
        return False, f"Response does not match the panelist, variant, or scenario assigned to '{job_id}'", None
    preferred_option = str(rec.get("preferred_variant_id") or "").strip()
    preferred_id = variants.get(preferred_option)
    if action not in valid_action_ids:
        return False, f"Invalid action '{action}'", None

    raw_dims = rec.get("dimensions")
    if not isinstance(raw_dims, Mapping):
        return False, "Missing or invalid 'dimensions' object", None
    dims: dict[str, int] = {}
    for did in required_dim_ids:
        val = raw_dims.get(did)
        if not isinstance(val, int) or isinstance(val, bool) or not (1 <= val <= 5):
            return False, f"Dimension '{did}' must be an integer 1..5 (got {val!r})", None
        dims[did] = val

    conf = rec.get("confidence", 3)
    if not isinstance(conf, int) or isinstance(conf, bool) or not (1 <= conf <= 5):
        return False, f"confidence must be an integer 1..5 (got {conf!r})", None

    summary = str(rec.get("reaction_summary", "")).strip()
    artifact = str(rec.get("artifact_text", "")).strip()
    if not summary or not artifact:
        return False, "reaction_summary and artifact_text must be non-empty strings", None

    raw_claims = rec.get("claim_ratings")
    claim_ratings: dict[str, int] = {}
    claim_map = job_claim_maps.get(job_id)
    expected_claims = {}
    if claim_map is not None:
        expected_claims = claim_map.get(vid, {})
    if raw_claims in (None, {}):
        if expected_claims:
            return False, "claim_ratings must include an integer 1..5 for every claim", None
    elif not isinstance(raw_claims, Mapping):
        return False, "claim_ratings must be an object", None
    else:
        for cid, cval in raw_claims.items():
            canonical_id = str(cid) if claim_map is None else expected_claims.get(cid)
            if canonical_id is None or type(cval) is not int or not (1 <= cval <= 5):
                return False, f"Claim rating '{cid}' must be an integer 1..5", None
            claim_ratings[canonical_id] = cval
        if expected_claims and set(claim_ratings) != set(expected_claims.values()):
            return False, "claim_ratings must include an integer 1..5 for every claim", None

    cleaned = {
        "job_id": job_id,
        "panelist_id": pid,
        "variant_id": variants[vid],
        "scenario_id": sid,
        "action": action,
        "confidence": conf,
        "dimensions": dims,
        "claim_ratings": claim_ratings,
        "reaction_summary": summary,
        "artifact_text": artifact,
        "top_objection": str(rec.get("top_objection", "")).strip(),
        "top_tip": str(rec.get("top_tip", "")).strip(),
        "preferred_variant_id": preferred_id,
        "preferred_option": preferred_option,
        "preference_reason": str(rec.get("preference_reason") or ""),
    }
    return True, None, cleaned


def _job_assignments(jobs: Sequence[Mapping[str, Any]]) -> dict[str, tuple[str, Mapping[str, str], str]]:
    assignments = {}
    for job in jobs:
        exposure = job["exposure"]
        items = exposure.get("items", [exposure])
        # Legacy plans recorded canonical IDs in the exposure itself.
        variants = job.get("variant_map", {item["variant_id"]: item["variant_id"] for item in items})
        assignments[job["job_id"]] = (job["panelist"]["panelist_id"], variants, job["scenario"]["scenario_id"])
    return assignments


def normalize_round1_responses(plan, jobs, raw_records):
    assignments = _job_assignments(jobs)
    claim_maps = {job["job_id"]: job["claim_map"] for job in jobs if "claim_map" in job}
    valid_actions = {a["id"] for a in plan["channel"]["actions"]}
    required_dims = [d["id"] for d in plan["channel"]["dimensions"]]
    accepted, rejected = [], []
    seen_job_variants, seen_panelist_cells = set(), set()

    verbalized_jobs = {job["job_id"]: job["sampling_mode"] for job in jobs
                       if job.get("sampling_mode") in VERBALIZED_INSTRUCTIONS}
    selected = []
    for index, record in enumerate(raw_records):
        job_id = str(record.get("job_id", ""))
        if job_id in verbalized_jobs and "candidates" in record:
            try:
                record = select_verbalized_response(
                    record, f"{plan.get('seed', 42)}:{job_id}", mode=verbalized_jobs[job_id],
                )
            except SimulationError as exc:
                rejected.append({"record_index": index, "reason": str(exc)})
                continue
        selected.append(record)

    for index, record in enumerate(_flatten_round1_records(selected)):
        ok, error, cleaned = _validate_round1_record(record, assignments, valid_actions, required_dims, claim_maps)
        if not ok:
            rejected.append({"record_index": index, "reason": error})
            continue
        job_variant = (cleaned["job_id"], cleaned["variant_id"])
        panelist_cell = (cleaned["panelist_id"], cleaned["variant_id"], cleaned["scenario_id"])
        if job_variant in seen_job_variants or panelist_cell in seen_panelist_cells:
            rejected.append({"record_index": index, "reason": f"Duplicate record for {job_variant}"})
            continue
        seen_job_variants.add(job_variant)
        seen_panelist_cells.add(panelist_cell)
        accepted.append(cleaned)
    return accepted, rejected


def require_complete_saliency_responses(jobs, accepted):
    expected = {
        (job_id, variant_id)
        for job_id, (_, variants, _) in _job_assignments(jobs).items()
        for variant_id in variants.values()
    }
    observed = {(record["job_id"], record["variant_id"]) for record in accepted}
    if not expected or expected != observed:
        raise SimulationError(
            f"Saliency requires responses covering all planned Round-1 evaluations "
            f"({len(observed)} of {len(expected)} accepted)."
        )


def _side_by_side_preferences(plan, accepted):
    dropped = Counter()
    if plan["comparison_design"] != "side_by_side":
        return [], dropped
    by_job = {}
    for row in accepted:
        by_job.setdefault(row["job_id"], []).append(row)
    by_scenario = {}
    for rows in by_job.values():
        if not any(row["preferred_option"] or row["preference_reason"].strip() for row in rows):
            continue
        votes = {(row["preferred_variant_id"], row["preference_reason"]) for row in rows}
        if any(row["preferred_option"] and row["preferred_variant_id"] is None for row in rows):
            dropped["unknown_preferred_variant_id"] += 1
        elif len(rows) != len(plan["variants"]):
            dropped["incomplete_evaluations"] += 1
        elif len(votes) != 1:
            dropped["inconsistent_preference_or_reason"] += 1
        else:
            variant_id, reason = votes.pop()
            if variant_id is None:
                dropped["missing_preferred_variant_id"] += 1
                continue
            by_scenario.setdefault(rows[0]["scenario_id"], []).append({
                "preferred_variant_id": variant_id,
                "panelist_id": rows[0]["panelist_id"],
                "preference_reason": reason,
            })

    summaries = []
    for scenario in plan["scenarios"]:
        choices = by_scenario.get(scenario["scenario_id"], [])
        counts = Counter(choice["preferred_variant_id"] for choice in choices)
        summaries.append({
            "scenario_id": scenario["scenario_id"],
            "scenario_label": scenario["label"],
            "n": len(choices),
            "variants": [
                {
                    "variant_id": variant["variant_id"],
                    "variant_label": variant["label"],
                    "count": counts[variant["variant_id"]],
                    "share": round(counts[variant["variant_id"]] / len(choices), 4) if choices else None,
                }
                for variant in plan["variants"]
            ],
            "quotes": [choice for choice in choices if choice["preference_reason"].strip()],
        })
    return summaries, dropped


def _compute_action_distribution(
    records: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    action_key: str = "action",
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    n = len(records)
    counts = Counter(str(r[action_key]) for r in records)
    dist: list[dict[str, Any]] = []

    goal_count = 0
    pos_count = 0
    neu_count = 0
    neg_count = 0

    for action in actions:
        aid = action["id"]
        pol = action["polarity"]
        c = counts.get(aid, 0)
        share = (c / n) if n > 0 else 0.0
        dist.append(
            {
                "id": aid,
                "label": action["label"],
                "polarity": pol,
                "count": c,
                "share": round(share, 4),
                "pct": _pct(share),
            }
        )
        if pol == "primary_goal":
            goal_count += c
            pos_count += c
        elif pol == "positive":
            pos_count += c
        elif pol == "neutral":
            neu_count += c
        elif pol == "negative":
            neg_count += c

    rates = {
        "primary_goal_count": goal_count,
        "primary_goal_rate": round(goal_count / n, 4) if n > 0 else 0.0,
        "positive_rate": round(pos_count / n, 4) if n > 0 else 0.0,
        "neutral_rate": round(neu_count / n, 4) if n > 0 else 0.0,
        "negative_rate": round(neg_count / n, 4) if n > 0 else 0.0,
    }
    return dist, rates


def _compute_dimension_means(
    records: Sequence[Mapping[str, Any]],
    dimensions: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, dict[str, Any]], float]:
    out: dict[str, dict[str, Any]] = {}
    all_vals: list[int] = []
    for dim in dimensions:
        did = dim["id"]
        vals = [int(r["dimensions"][did]) for r in records if did in r["dimensions"]]
        all_vals.extend(vals)
        out[did] = {
            "id": did,
            "label": dim["label"],
            "mean": round(sum(vals) / len(vals), 2) if vals else 0.0,
            "min": min(vals) if vals else 0,
            "max": max(vals) if vals else 0,
            "count": len(vals),
        }
    overall = round(sum(all_vals) / len(all_vals), 2) if all_vals else 0.0
    return out, overall


def _top_unique_texts(
    records: Sequence[Mapping[str, Any]],
    field: str,
    panelist_lookup: Mapping[str, Mapping[str, Any]],
    limit: int = 6,
) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    sample_meta: dict[str, dict[str, Any]] = {}
    for rec in records:
        text = str(rec.get(field, "")).strip()
        if not text or text.casefold().rstrip(".!?,:; ") in {"none", "n/a", "no"}:
            continue
        if field == "top_objection" and NO_OBJECTION.match(text):
            continue
        counts[text] += 1
        if text not in sample_meta:
            pan = panelist_lookup.get(rec["panelist_id"], {})
            sample_meta[text] = {
                "text": text,
                "panelist_id": rec["panelist_id"],
                "segment_name": pan.get("segment_name", ""),
                "display_name": pan.get("display_name", ""),
                "action": rec["action"],
            }
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    result: list[dict[str, Any]] = []
    for text, cnt in ranked[:limit]:
        entry = dict(sample_meta[text])
        entry["count"] = cnt
        result.append(entry)
    return result


def _representative_artifacts(
    records: Sequence[Mapping[str, Any]],
    action_rank: Mapping[str, int],
    panelist_lookup: Mapping[str, Mapping[str, Any]],
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Pick representative verbatim artifacts spanning positive, neutral, and negative actions."""
    by_action: dict[str, list[Mapping[str, Any]]] = {}
    for rec in records:
        by_action.setdefault(rec["action"], []).append(rec)

    ordered_actions = sorted(by_action.keys(), key=lambda a: action_rank.get(a, 999))
    picked: list[dict[str, Any]] = []
    idx = 0
    while len(picked) < limit and ordered_actions:
        progressed = False
        for aid in ordered_actions:
            bucket = by_action[aid]
            if idx < len(bucket):
                rec = bucket[idx]
                pan = panelist_lookup.get(rec["panelist_id"], {})
                picked.append(
                    {
                        "panelist_id": rec["panelist_id"],
                        "display_name": pan.get("display_name", rec["panelist_id"]),
                        "segment_id": pan.get("segment_id", ""),
                        "segment_name": pan.get("segment_name", ""),
                        "action": rec["action"],
                        "artifact_text": rec["artifact_text"],
                        "reaction_summary": rec["reaction_summary"],
                    }
                )
                progressed = True
                if len(picked) >= limit:
                    break
        if not progressed:
            break
        idx += 1
    return picked


def _compute_paired_shifts(
    base_records: Sequence[Mapping[str, Any]],
    comp_records: Sequence[Mapping[str, Any]],
    action_rank: Mapping[str, tuple[bool, int]],
    goal_actions: set[str],
) -> dict[str, Any] | None:
    base_by_pid = {r["panelist_id"]: r for r in base_records}
    comp_by_pid = {r["panelist_id"]: r for r in comp_records}
    shared_pids = sorted(set(base_by_pid.keys()) & set(comp_by_pid.keys()))
    if not shared_pids:
        return None

    upgraded_to_goal = 0
    downgraded_from_goal = 0
    improved_ladder = 0
    worsened_ladder = 0
    unchanged = 0
    transitions: Counter[tuple[str, str]] = Counter()

    for pid in shared_pids:
        a_base = base_by_pid[pid]["action"]
        a_comp = comp_by_pid[pid]["action"]
        transitions[(a_base, a_comp)] += 1
        in_base = a_base in goal_actions
        in_comp = a_comp in goal_actions
        if not in_base and in_comp:
            upgraded_to_goal += 1
        elif in_base and not in_comp:
            downgraded_from_goal += 1

        r_base = action_rank[a_base]
        r_comp = action_rank[a_comp]
        if r_comp < r_base:
            improved_ladder += 1
        elif r_comp > r_base:
            worsened_ladder += 1
        else:
            unchanged += 1

    return {
        "paired_n": len(shared_pids),
        "upgraded_to_goal": upgraded_to_goal,
        "downgraded_from_goal": downgraded_from_goal,
        "improved_ladder": improved_ladder,
        "worsened_ladder": worsened_ladder,
        "unchanged": unchanged,
        "transitions": [
            {"from_action": fa, "to_action": ta, "count": cnt}
            for (fa, ta), cnt in sorted(transitions.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


def _compute_cell_delta(
    base_cell: Mapping[str, Any] | None,
    comp_cell: Mapping[str, Any] | None,
    actions: Sequence[Mapping[str, Any]],
    dimensions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if base_cell is None or comp_cell is None:
        return {
            "delta_primary_goal_pts": None, "delta_positive_pts": None, "delta_negative_pts": None,
            "delta_overall_dimension": None, "action_deltas": [], "dimension_deltas": [], "segment_deltas": [],
        }
    base_actions = {a["id"]: a for a in base_cell["action_distribution"]}
    comp_actions = {a["id"]: a for a in comp_cell["action_distribution"]}
    action_deltas = [
        {
            "id": a["id"],
            "label": a["label"],
            "polarity": a["polarity"],
            "baseline_share": base_actions[a["id"]]["share"],
            "comparison_share": comp_actions[a["id"]]["share"],
            "baseline_pct": base_actions[a["id"]]["pct"],
            "comparison_pct": comp_actions[a["id"]]["pct"],
            "delta_pts": _delta_pts(comp_actions[a["id"]]["share"], base_actions[a["id"]]["share"]),
        }
        for a in actions
    ]

    dim_deltas = []
    for dim in dimensions:
        did = dim["id"]
        b_mean = base_cell["dimension_means"][did]["mean"]
        c_mean = comp_cell["dimension_means"][did]["mean"]
        dim_deltas.append(
            {
                "id": did,
                "label": dim["label"],
                "baseline_mean": b_mean,
                "comparison_mean": c_mean,
                "delta": round(c_mean - b_mean, 2),
            }
        )

    base_segs = {s["segment_id"]: s for s in base_cell["segment_breakdown"]}
    comp_segs = {s["segment_id"]: s for s in comp_cell["segment_breakdown"]}
    seg_deltas = []
    for seg_id in sorted(set(base_segs.keys()) | set(comp_segs.keys())):
        bs = base_segs.get(seg_id)
        cs = comp_segs.get(seg_id)
        b_rate = bs["primary_goal_rate"] if bs else None
        c_rate = cs["primary_goal_rate"] if cs else None
        seg_name = (cs or bs)["segment_name"]
        seg_deltas.append(
            {
                "segment_id": seg_id,
                "segment_name": seg_name,
                "baseline_primary_goal_pct": _pct(b_rate) if b_rate is not None else None,
                "comparison_primary_goal_pct": _pct(c_rate) if c_rate is not None else None,
                "delta_primary_goal_pts": (
                    _delta_pts(c_rate, b_rate) if c_rate is not None and b_rate is not None else None
                ),
            }
        )

    return {
        "delta_primary_goal_pts": _delta_pts(comp_cell["primary_goal_rate"], base_cell["primary_goal_rate"]),
        "delta_positive_pts": _delta_pts(comp_cell["positive_rate"], base_cell["positive_rate"]),
        "delta_negative_pts": _delta_pts(comp_cell["negative_rate"], base_cell["negative_rate"]),
        "delta_overall_dimension": round(comp_cell["overall_dimension_mean"] - base_cell["overall_dimension_mean"], 2),
        "action_deltas": action_deltas,
        "dimension_deltas": dim_deltas,
        "segment_deltas": seg_deltas,
    }


def _aggregate_ripple(
    plan: Mapping[str, Any],
    r1_by_cell: Mapping[tuple[str, str], list[dict[str, Any]]],
    r2_raw: Sequence[Mapping[str, Any]],
    r2_jobs_doc: Mapping[str, Any] | None,
    panelist_lookup: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], dict[tuple[str, str, str], dict[str, Any]], int, Counter[str]]:
    channel = plan["channel"]
    actions = channel["actions"]
    valid_action_ids = {a["id"] for a in actions}
    action_rank = _goal_first_ranks(actions, set(channel["primary_goal_actions"]))
    action_polarity = {a["id"]: a["polarity"] for a in actions}
    variant_lookup = {v["variant_id"]: v for v in plan["variants"]}
    scenario_lookup = {s["scenario_id"]: s for s in plan["scenarios"]}

    r1_index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for (vid, sid), recs in r1_by_cell.items():
        for rec in recs:
            r1_index[(rec["panelist_id"], vid, sid)] = rec

    accepted_r2 = 0
    rejected_r2 = Counter()
    r2_by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    r2_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}

    assignments = _job_assignments((r2_jobs_doc or {}).get("jobs", []))
    seen_jobs = set()
    for rec in r2_raw:
        job_id = str(rec.get("job_id", "")).strip()
        pid = str(rec.get("panelist_id", "")).strip()
        vid = str(rec.get("variant_id", "")).strip()
        sid = str(rec.get("scenario_id", "")).strip()
        r2_action = str(rec.get("round2_action", "")).strip()
        assigned_pid, variants, assigned_sid = assignments.get(job_id, ("", {}, ""))
        key = (pid, variants.get(vid), sid)
        reason = None
        if r2_jobs_doc is None:
            reason = "Missing round2-ripple-jobs.json"
        elif job_id not in assignments:
            reason = "Unknown Round-2 job ID"
        elif job_id in seen_jobs or key in r2_by_key:
            reason = "Duplicate Round-2 response"
        elif pid != assigned_pid or sid != assigned_sid or vid not in variants:
            reason = "Response does not match its Round-2 assignment"
        elif key not in r1_index:
            reason = "Missing accepted Round-1 reaction"
        elif r2_action not in valid_action_ids:
            reason = "Invalid Round-2 action"
        if reason:
            rejected_r2[reason] += 1
            continue
        seen_jobs.add(job_id)
        vid = key[1]
        r1_rec = r1_index[key]
        r1_action = r1_rec["action"]
        r1_rank = action_rank[r1_action]
        r2_rank = action_rank[r2_action]
        r1_pol = action_polarity[r1_action]
        r2_pol = action_polarity[r2_action]

        if r2_rank == r1_rank:
            det_shift = "held_firm"
        elif r2_rank < r1_rank:
            det_shift = "shifted_positive"
        else:
            det_shift = "shifted_negative"

        tipped_backlash = (r1_pol != "negative") and (r2_pol == "negative")
        cleaned = {
            "job_id": job_id,
            "panelist_id": pid,
            "variant_id": vid,
            "scenario_id": sid,
            "round1_action": r1_action,
            "round2_action": r2_action,
            "deterministic_shift": det_shift,
            "tipped_into_backlash": tipped_backlash,
            "reported_shift_direction": str(rec.get("shift_direction", det_shift)).strip(),
            "social_influence_note": str(rec.get("social_influence_note", "")).strip(),
            "round2_artifact_text": str(rec.get("round2_artifact_text", "")).strip(),
        }
        r2_by_cell.setdefault((vid, sid), []).append(cleaned)
        r2_by_key[key] = cleaned
        accepted_r2 += 1

    seeds_by_cell = (r2_jobs_doc or {}).get("seeds_by_cell") or {}
    ripple_cells: list[dict[str, Any]] = []

    for (vid, sid), recs in sorted(r2_by_cell.items()):
        n_paired = len(recs)
        r1_dist, r1_rates = _compute_action_distribution(recs, actions, action_key="round1_action")
        r2_dist, r2_rates = _compute_action_distribution(recs, actions, action_key="round2_action")

        held_firm = sum(1 for r in recs if r["deterministic_shift"] == "held_firm")
        shifted_pos = sum(1 for r in recs if r["deterministic_shift"] == "shifted_positive")
        shifted_neg = sum(1 for r in recs if r["deterministic_shift"] == "shifted_negative")
        tipped_backlash = sum(1 for r in recs if r["tipped_into_backlash"])

        delta_goal_pts = _delta_pts(r2_rates["primary_goal_rate"], r1_rates["primary_goal_rate"])
        delta_neg_pts = _delta_pts(r2_rates["negative_rate"], r1_rates["negative_rate"])
        tipped_rate = round(tipped_backlash / n_paired, 4) if n_paired > 0 else 0.0
        shifted_neg_rate = round(shifted_neg / n_paired, 4) if n_paired > 0 else 0.0

        if tipped_rate >= 0.15 or delta_neg_pts >= 15.0:
            resilience_status = "pile_on_risk"
        elif shifted_neg_rate >= 0.10 or delta_neg_pts >= 5.0:
            resilience_status = "watch"
        else:
            resilience_status = "resilient"

        trans_counts = Counter((r["round1_action"], r["round2_action"]) for r in recs)
        transition_matrix = [
            {
                "round1_action": fa,
                "round2_action": ta,
                "count": cnt,
                "pct": _pct(cnt / n_paired) if n_paired > 0 else 0.0,
            }
            for (fa, ta), cnt in sorted(trans_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        shift_quotes = []
        for r in recs:
            if r["deterministic_shift"] != "held_firm" and (r["social_influence_note"] or r["round2_artifact_text"]):
                pan = panelist_lookup.get(r["panelist_id"], {})
                shift_quotes.append(
                    {
                        "panelist_id": r["panelist_id"],
                        "display_name": pan.get("display_name", r["panelist_id"]),
                        "segment_name": pan.get("segment_name", ""),
                        "round1_action": r["round1_action"],
                        "round2_action": r["round2_action"],
                        "deterministic_shift": r["deterministic_shift"],
                        "social_influence_note": r["social_influence_note"],
                        "round2_artifact_text": r["round2_artifact_text"],
                    }
                )

        ripple_cells.append(
            {
                "variant_id": vid,
                "variant_label": variant_lookup[vid]["label"],
                "scenario_id": sid,
                "scenario_label": scenario_lookup[sid]["label"],
                "n_paired": n_paired,
                "round1_primary_goal_rate": r1_rates["primary_goal_rate"],
                "round2_primary_goal_rate": r2_rates["primary_goal_rate"],
                "delta_primary_goal_pts": delta_goal_pts,
                "round1_negative_rate": r1_rates["negative_rate"],
                "round2_negative_rate": r2_rates["negative_rate"],
                "delta_negative_pts": delta_neg_pts,
                "held_firm_count": held_firm,
                "held_firm_rate": round(held_firm / n_paired, 4) if n_paired > 0 else 0.0,
                "shifted_positive_count": shifted_pos,
                "shifted_positive_rate": round(shifted_pos / n_paired, 4) if n_paired > 0 else 0.0,
                "shifted_negative_count": shifted_neg,
                "shifted_negative_rate": shifted_neg_rate,
                "tipped_into_backlash_count": tipped_backlash,
                "tipped_into_backlash_rate": tipped_rate,
                "resilience_status": resilience_status,
                "round1_action_distribution": r1_dist,
                "round2_action_distribution": r2_dist,
                "transition_matrix": transition_matrix,
                "seed_replies": seeds_by_cell.get(f"{vid}::{sid}", {"supportive_replies": [], "critical_replies": []}),
                "top_shift_quotes": shift_quotes[:8],
            }
        )

    return {"cells": ripple_cells}, r2_by_key, accepted_r2, rejected_r2


def _portable_saliency_path(path, data, digest, run_dir):
    root = run_dir.resolve()
    if path.is_relative_to(root):
        return path.relative_to(root).as_posix()
    # Snapshot external assets into the run so the report can be rebuilt after a move.
    media = root / "saliency-assets"
    media.mkdir(exist_ok=True)
    target = media / f"{digest.removeprefix('sha256:')}.png"
    with NamedTemporaryFile(dir=media, delete=False) as temp:
        temp.write(data)
        temp_path = Path(temp.name)
    try:
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return target.relative_to(root).as_posix()


def _validated_saliency(
    index_path: Path, run_dir: Path, plan: Mapping[str, Any], responses: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    index = read_document(index_path, SALIENCY_SCHEMA_VERSION)
    provider = index.get("provider")
    if not isinstance(provider, str) or provider not in SALIENCY_PROVIDERS:
        raise SimulationError("Unknown saliency provider.")
    if index.get("simulation_id") != plan["simulation_id"] or index.get("status") != "available":
        raise SimulationError("Saliency index must be available and belong to this simulation.")
    generated_at = index.get("generated_after_reactions_utc")
    validate_saliency_timing(generated_at, plan, responses)

    expected = {(vid, pos): (asset, config) for vid, pos, asset, config in saliency_assets(plan)}
    entries = index.get("entries")
    if not isinstance(entries, list) or not entries or len(entries) != len(expected):
        raise SimulationError("Saliency index must contain exactly one entry per planned visual asset.")
    validated = {}
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("variant_id"), str)
            or type(entry.get("asset_position")) is not int
        ):
            raise SimulationError("Saliency entries require a variant_id and integer asset_position.")
        key = (entry["variant_id"], entry["asset_position"])
        if key not in expected or key in validated:
            raise SimulationError(f"Unknown or duplicate saliency entry for {key}.")
        asset, config = expected[key]
        if (
            entry.get("provider") != provider
            or type(entry.get("condition")) is not int
            or any(field not in entry or entry[field] != value for field, value in config.items())
        ):
            raise SimulationError(f"Saliency provider, condition, or attention target mismatch for {key}.")

        for field in ("original_path", "overlay_path"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise SimulationError(f"Saliency entry {key} requires {field}.")
        original = (index_path.parent / entry["original_path"]).resolve()
        if original != (run_dir / asset["path"]).resolve():
            raise SimulationError(f"Saliency original_path does not match the planned asset for {key}.")
        original_bytes, dimensions, original_hash = read_saliency_original(original, asset)
        if entry.get("original_sha256") != original_hash:
            raise SimulationError(f"Saliency original_sha256 mismatch for {key}.")
        overlay = (index_path.parent / entry["overlay_path"]).resolve()
        overlay_bytes, overlay_dimensions = read_saliency_png(overlay)
        if overlay_dimensions != dimensions:
            raise SimulationError(f"Overlay dimensions must match the original PNG for {key}.")
        overlay_hash = sha256_bytes(overlay_bytes)
        if entry.get("overlay_sha256") != overlay_hash:
            raise SimulationError(f"Saliency overlay_sha256 mismatch for {key}.")
        validated[key] = {
            "variant_id": key[0],
            "asset_position": key[1],
            "provider": provider,
            **config,
            "original_sha256": original_hash,
            "overlay_sha256": overlay_hash,
            "original_path": _portable_saliency_path(original, original_bytes, original_hash, run_dir),
            "overlay_path": _portable_saliency_path(overlay, overlay_bytes, overlay_hash, run_dir),
            "width": dimensions[0],
            "height": dimensions[1],
        }
    return {
        "status": "available",
        "provider": provider,
        "generated_after_reactions_utc": generated_at,
        "entries": [validated[key] for key in expected],
    }


def audit_reactions(by_cell, panelists):
    groups = defaultdict(list)
    score_groups = defaultdict(list)
    for cell, rows in by_cell.items():
        for row in rows:
            segment = panelists[row["panelist_id"]]["segment_id"]
            groups[(*cell, segment)].append(row)
            for field in ("dimensions", "claim_ratings"):
                for key, rating in row[field].items():
                    score_groups[(*cell, field, key)].append((rating - 1) / 4)
    return response_quality(
        list(groups.values()), score_groups.values(),
        reaction_fields=("reaction_summary", "artifact_text", "top_objection"),
    )


def aggregate_simulation(
    run_dir: Path, output_path: Path | None = None, *, saliency_index: Path | None = None,
    ssr_mode: str = "off", ssr_model_path: Path | None = None
) -> dict[str, Any]:
    """Run deterministic aggregation over a Content Simulator run directory."""
    plan = read_document(run_dir / "simulation-plan.json", PLAN_SCHEMA_VERSION)
    r1_jobs_doc = read_document(run_dir / "round1-jobs.json", JOBS_SCHEMA_VERSION)
    raw_r1 = read_jsonl(run_dir / "round1-responses.jsonl")

    channel = plan["channel"]
    actions = channel["actions"]
    dimensions = channel["dimensions"]
    goal_actions = set(channel["primary_goal_actions"])
    paired_rank = _goal_first_ranks(actions, goal_actions)
    action_rank = {a["id"]: idx for idx, a in enumerate(actions)}
    panelist_lookup = {p["panelist_id"]: p for p in plan["panel"]["panelists"]}
    variant_lookup = {v["variant_id"]: v for v in plan["variants"]}
    scenario_lookup = {s["scenario_id"]: s for s in plan["scenarios"]}
    jobs = r1_jobs_doc["jobs"]
    accepted, rejected = normalize_round1_responses(plan, jobs, raw_r1)

    if not accepted:
        raise SimulationError(
            f"No valid Round-1 response records found ({len(rejected)} rejected). "
            + (f"First error: {rejected[0]['reason']}" if rejected else "")
        )

    baseline_variant_id = next(v["variant_id"] for v in plan["variants"] if v.get("is_baseline"))
    baseline_scenario_id = next(s["scenario_id"] for s in plan["scenarios"] if s.get("is_baseline"))

    # Group accepted Round-1 responses by (variant_id, scenario_id)
    by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in accepted:
        by_cell.setdefault((rec["variant_id"], rec["scenario_id"]), []).append(rec)

    ssr_by_cell = {}
    if ssr_mode != "off":
        texts = [row["reaction_summary"] for row in accepted]
        scores = score_texts(texts, ssr_mode, model_path=ssr_model_path)
        scores_by_cell = defaultdict(list)
        for row, score in zip(accepted, scores):
            scores_by_cell[(row["variant_id"], row["scenario_id"])].append(score)
        for cell, cell_scores in scores_by_cell.items():
            pmfs = [score["pmf"] for score in cell_scores if score["status"] == "scored"]
            statuses = Counter(score["status"] for score in cell_scores)
            ssr_by_cell[cell] = {
                "backend": ssr_mode,
                "status": ("non_diagnostic_smoke" if ssr_mode == "lexical"
                           else "scored" if pmfs else "unscored"),
                "scored_n": statuses["scored"],
                "unscored_n": statuses["unscored"],
                **({"smoke_n": statuses["non_diagnostic_smoke"]} if ssr_mode == "lexical" else {}),
                **(summarize_pmf([fmean(masses) for masses in zip(*pmfs)]) if pmfs else {}),
            }

    cells: list[dict[str, Any]] = []
    cells_by_key: dict[tuple[str, str], dict[str, Any]] = {}

    for scenario in plan["scenarios"]:
        sid = scenario["scenario_id"]
        for variant in plan["variants"]:
            vid = variant["variant_id"]
            cell_recs = by_cell.get((vid, sid), [])
            if not cell_recs:
                continue

            action_dist, rates = _compute_action_distribution(cell_recs, actions)
            dim_means, overall_dim = _compute_dimension_means(cell_recs, dimensions)

            # Claim means if variant has claims
            claim_means: dict[str, dict[str, Any]] = {}
            for claim in variant.get("claims") or []:
                cid = claim["claim_id"]
                cvals = [r["claim_ratings"][cid] for r in cell_recs if cid in r["claim_ratings"]]
                if cvals:
                    claim_means[cid] = {
                        "claim_id": cid,
                        "text": claim["text"],
                        "mean": round(sum(cvals) / len(cvals), 2),
                        "count": len(cvals),
                    }

            # Segment breakdown
            by_seg: dict[str, list[dict[str, Any]]] = {}
            by_prof: dict[str, list[dict[str, Any]]] = {}
            for rec in cell_recs:
                pan = panelist_lookup[rec["panelist_id"]]
                by_seg.setdefault(pan["segment_id"], []).append(rec)
                by_prof.setdefault(pan["grounded_profile_id"], []).append(rec)

            segment_breakdown: list[dict[str, Any]] = []
            for seg in plan["panel"]["segments"]:
                seg_recs = by_seg.get(seg["segment_id"], [])
                if not seg_recs:
                    continue
                s_dist, s_rates = _compute_action_distribution(seg_recs, actions)
                s_dims, s_overall = _compute_dimension_means(seg_recs, dimensions)
                segment_breakdown.append(
                    {
                        "segment_id": seg["segment_id"],
                        "segment_name": seg["name"],
                        "n": len(seg_recs),
                        "primary_goal_count": s_rates["primary_goal_count"],
                        "primary_goal_rate": s_rates["primary_goal_rate"],
                        "primary_goal_pct": _pct(s_rates["primary_goal_rate"]),
                        "positive_rate": s_rates["positive_rate"],
                        "positive_pct": _pct(s_rates["positive_rate"]),
                        "neutral_rate": s_rates["neutral_rate"],
                        "negative_rate": s_rates["negative_rate"],
                        "negative_pct": _pct(s_rates["negative_rate"]),
                        "overall_dimension_mean": s_overall,
                        "action_distribution": s_dist,
                        "dimension_means": s_dims,
                    }
                )

            profile_breakdown: list[dict[str, Any]] = []
            for prof in plan["panel"]["profiles"]:
                prof_recs = by_prof.get(prof["grounded_profile_id"], [])
                if not prof_recs:
                    continue
                p_dist, p_rates = _compute_action_distribution(prof_recs, actions)
                top_action = max(p_dist, key=lambda a: (a["count"], -action_rank[a["id"]]))
                profile_breakdown.append(
                    {
                        "grounded_profile_id": prof["grounded_profile_id"],
                        "display_name": prof["display_name"],
                        "segment_id": prof["segment_id"],
                        "segment_name": prof["segment_name"],
                        "n": len(prof_recs),
                        "primary_goal_rate": p_rates["primary_goal_rate"],
                        "primary_goal_pct": _pct(p_rates["primary_goal_rate"]),
                        "positive_rate": p_rates["positive_rate"],
                        "negative_rate": p_rates["negative_rate"],
                        "top_action_id": top_action["id"],
                        "top_action_label": top_action["label"],
                    }
                )

            ranked_dims = sorted(dim_means.values(), key=lambda d: (d["mean"], d["id"]))
            weakest_dims = [
                dim for rank, dim in enumerate(ranked_dims)
                if rank < 2 or dim["mean"] == ranked_dims[1]["mean"]
            ]
            strongest_dims = list(reversed(ranked_dims[-2:]))

            ci_low, ci_high = wilson_interval_95(rates["primary_goal_count"], len(cell_recs))

            cell_obj = {
                "variant_id": vid,
                "variant_label": variant["label"],
                "is_baseline_variant": bool(variant.get("is_baseline")),
                "scenario_id": sid,
                "scenario_label": scenario["label"],
                "is_baseline_scenario": bool(scenario.get("is_baseline")),
                "n": len(cell_recs),
                "unique_panelists": len({r["panelist_id"] for r in cell_recs}),
                "unique_profiles": len({panelist_lookup[r["panelist_id"]]["grounded_profile_id"] for r in cell_recs}),
                "primary_goal_count": rates["primary_goal_count"],
                "primary_goal_rate": rates["primary_goal_rate"],
                "primary_goal_pct": _pct(rates["primary_goal_rate"]),
                "primary_goal_ci95": [ci_low, ci_high],
                "positive_rate": rates["positive_rate"],
                "positive_pct": _pct(rates["positive_rate"]),
                "neutral_rate": rates["neutral_rate"],
                "neutral_pct": _pct(rates["neutral_rate"]),
                "negative_rate": rates["negative_rate"],
                "negative_pct": _pct(rates["negative_rate"]),
                "action_distribution": action_dist,
                "dimension_means": dim_means,
                "overall_dimension_mean": overall_dim,
                "claim_means": claim_means,
                "segment_breakdown": segment_breakdown,
                "profile_breakdown": profile_breakdown,
                "weakest_dimensions": weakest_dims,
                "strongest_dimensions": strongest_dims,
                "top_objections": _top_unique_texts(cell_recs, "top_objection", panelist_lookup),
                "top_tips": _top_unique_texts(cell_recs, "top_tip", panelist_lookup),
                "representative_artifacts": _representative_artifacts(cell_recs, action_rank, panelist_lookup),
            }
            if (vid, sid) in ssr_by_cell:
                cell_obj["ssr"] = ssr_by_cell[(vid, sid)]
            cells.append(cell_obj)
            cells_by_key[(vid, sid)] = cell_obj

    planned = Counter(
        (vid, sid) for _, variants, sid in _job_assignments(jobs).values() for vid in variants.values()
    )

    def coverage_for(vid, sid):
        return _coverage(len(by_cell.get((vid, sid), [])), planned[(vid, sid)])

    # Variant-vs-Variant Comparison (on baseline scenario when N >= 2)
    variant_comparison: dict[str, Any] | None = None
    if len(plan["variants"]) >= 2:
        coverage = [
            {"variant_id": vid, **coverage_for(vid, baseline_scenario_id)}
            for vid in variant_lookup
        ]
        complete = all(cell["complete"] for cell in coverage)
        baseline_key = (baseline_variant_id, baseline_scenario_id)
        base_cell = cells_by_key.get(baseline_key)
        base_recs = by_cell.get(baseline_key, [])
        baseline_cells_for_vars = [
            cells_by_key[(v["variant_id"], baseline_scenario_id)]
            for v in plan["variants"]
            if (v["variant_id"], baseline_scenario_id) in cells_by_key
        ]
        ranked_cells = sorted(
            baseline_cells_for_vars,
            key=lambda c: (-c["primary_goal_rate"], -c["positive_rate"], -c["overall_dimension_mean"], c["variant_id"]),
        )
        ranked_entries: list[dict[str, Any]] = []
        for rank_idx, cell in enumerate(ranked_cells, start=1):
            vid = cell["variant_id"]
            delta_bundle = _compute_cell_delta(base_cell, cell, actions, dimensions)
            paired = (
                None
                if vid == baseline_variant_id
                else _compute_paired_shifts(
                    base_recs,
                    by_cell[(vid, baseline_scenario_id)],
                    action_rank=paired_rank,
                    goal_actions=goal_actions,
                )
            )
            ranked_entries.append(
                {
                    "rank": rank_idx if complete else None,
                    "variant_id": vid,
                    "variant_label": cell["variant_label"],
                    "is_baseline": vid == baseline_variant_id,
                    "n": cell["n"],
                    "primary_goal_rate": cell["primary_goal_rate"],
                    "primary_goal_pct": cell["primary_goal_pct"],
                    "positive_pct": cell["positive_pct"],
                    "negative_pct": cell["negative_pct"],
                    "overall_dimension_mean": cell["overall_dimension_mean"],
                    **delta_bundle,
                    "paired_shifts": paired,
                }
            )
        winner = ranked_entries[0] if complete else {}
        variant_comparison = {
            "scenario_id": baseline_scenario_id,
            "baseline_variant_id": baseline_variant_id,
            "baseline_variant_label": variant_lookup[baseline_variant_id]["label"],
            "winner_status": "complete" if complete else "incomplete",
            "winner_explanation": (
                None if complete else
                f"Each variant needs responses to at least {MIN_COMPARISON_COVERAGE:.0%} of its planned baseline exposures, including at least one response."
            ),
            "coverage": coverage,
            "winner_variant_id": winner.get("variant_id"),
            "winner_label": winner.get("variant_label"),
            "winner_primary_goal_rate": winner.get("primary_goal_rate"),
            "winner_primary_goal_pct": winner.get("primary_goal_pct"),
            "winner_delta_pts": winner.get("delta_primary_goal_pts"),
            "ranked_variants": ranked_entries,
        }

    # What-If Scenario Comparisons (when len(scenarios) >= 2)
    what_if_comparisons: list[dict[str, Any]] = []
    if len(plan["scenarios"]) >= 2:
        for variant in plan["variants"]:
            vid = variant["variant_id"]
            base_cell = cells_by_key.get((vid, baseline_scenario_id))
            base_recs = by_cell.get((vid, baseline_scenario_id), [])
            baseline_coverage = coverage_for(vid, baseline_scenario_id)
            for scenario in plan["scenarios"]:
                sid = scenario["scenario_id"]
                if sid == baseline_scenario_id:
                    continue
                comp_cell = cells_by_key.get((vid, sid))
                comp_recs = by_cell.get((vid, sid), [])
                scenario_coverage = coverage_for(vid, sid)
                complete = baseline_coverage["complete"] and scenario_coverage["complete"]
                delta_bundle = _compute_cell_delta(
                    base_cell, comp_cell if complete else None, actions, dimensions,
                )
                paired = _compute_paired_shifts(
                    base_recs, comp_recs, action_rank=paired_rank, goal_actions=goal_actions,
                ) if complete else None
                what_if_comparisons.append(
                    {
                        "variant_id": vid,
                        "variant_label": variant["label"],
                        "baseline_scenario_id": baseline_scenario_id,
                        "baseline_scenario_label": scenario_lookup[baseline_scenario_id]["label"],
                        "scenario_id": sid,
                        "scenario_label": scenario["label"],
                        "scenario_description": scenario["description"],
                        "context_overrides": scenario["context_overrides"],
                        "comparison_status": "complete" if complete else "incomplete",
                        "comparison_explanation": None if complete else COMPARISON_COVERAGE_NOTE,
                        "coverage": {"baseline": baseline_coverage, "scenario": scenario_coverage},
                        "baseline_primary_goal_pct": base_cell["primary_goal_pct"] if base_cell else None,
                        "scenario_primary_goal_pct": comp_cell["primary_goal_pct"] if comp_cell else None,
                        **delta_bundle,
                        "paired_shifts": paired,
                    }
                )

    # Optional Round-2 Public Ripple aggregation
    ripple_analysis: dict[str, Any] | None = None
    r2_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    planned_r2_jobs = 0
    accepted_r2 = 0
    rejected_r2 = Counter()

    r2_path = run_dir / "round2-responses.jsonl"
    raw_r2 = []
    r2_jobs_path = run_dir / "round2-ripple-jobs.json"
    r2_jobs_doc = read_document(r2_jobs_path, JOBS_SCHEMA_VERSION) if r2_jobs_path.exists() else None
    if r2_jobs_doc is not None:
        planned_r2_jobs = len(r2_jobs_doc["jobs"])

    if r2_path.exists():
        raw_r2 = read_jsonl(r2_path)
        ripple_analysis, r2_by_key, accepted_r2, rejected_r2 = _aggregate_ripple(
            plan=plan,
            r1_by_cell=by_cell,
            r2_raw=raw_r2,
            r2_jobs_doc=r2_jobs_doc,
            panelist_lookup=panelist_lookup,
        )

    # Deterministic revision priorities (focus on primary target cell: winner or single asset)
    focus_vid = (variant_comparison or {}).get("winner_variant_id") or baseline_variant_id
    focus_cell = cells_by_key.get((focus_vid, baseline_scenario_id), cells[0])
    revision_priorities: list[dict[str, Any]] = []
    for dim in focus_cell["weakest_dimensions"]:
        if dim["mean"] < 4.2:
            revision_priorities.append(
                {
                    "type": "weak_dimension",
                    "priority": "high" if dim["mean"] < 3.2 else "medium",
                    "label": f"Strengthen {dim['label']}",
                    "metric": f"{dim['mean']:.2f} / 5.0",
                    "detail": f"Lowest-scoring diagnostic driver on {focus_cell['variant_label']}.",
                }
            )
    neg_actions = [a for a in focus_cell["action_distribution"] if a["polarity"] == "negative" and a["count"] > 0]
    neg_actions.sort(key=lambda a: -a["count"])
    for rank, na in enumerate(neg_actions[:2]):
        revision_priorities.append(
            {
                "type": "dropoff_action",
                "priority": "high" if na["pct"] >= 20.0 else "medium",
                "label": f"Reduce '{na['label']}' drop-off",
                "metric": f"{na['pct']:.1f}% ({na['count']}/{focus_cell['n']})",
                "detail": f"{'Leading' if rank == 0 else 'Another'} negative outcome in {channel['label']}.",
            }
        )
    for obj in focus_cell["top_objections"][:2]:
        revision_priorities.append(
            {
                "type": "top_objection",
                "priority": "medium",
                "label": "Address recurring objection",
                "metric": f"Cited {obj['count']}x",
                "detail": obj["text"],
            }
        )

    # Normalized flat reactions list for HTML filtering & CSV download
    action_label_map = {a["id"]: a["label"] for a in actions}
    action_pol_map = {a["id"]: a["polarity"] for a in actions}
    reactions: list[dict[str, Any]] = []
    for rec in accepted:
        pan = panelist_lookup[rec["panelist_id"]]
        var = variant_lookup[rec["variant_id"]]
        scen = scenario_lookup[rec["scenario_id"]]
        r2_match = r2_by_key.get((rec["panelist_id"], rec["variant_id"], rec["scenario_id"]))
        reactions.append(
            {
                "panelist_id": rec["panelist_id"],
                "display_name": pan["display_name"],
                "grounded_profile_id": pan["grounded_profile_id"],
                "segment_id": pan["segment_id"],
                "segment_name": pan["segment_name"],
                "role_context": pan["role_context"],
                "situational_modifiers": pan["situational_modifiers"],
                "variant_id": rec["variant_id"],
                "variant_label": var["label"],
                "scenario_id": rec["scenario_id"],
                "scenario_label": scen["label"],
                "action": rec["action"],
                "action_label": action_label_map[rec["action"]],
                "action_polarity": action_pol_map[rec["action"]],
                "confidence": rec["confidence"],
                "dimensions": rec["dimensions"],
                "reaction_summary": rec["reaction_summary"],
                "artifact_text": rec["artifact_text"],
                "top_objection": rec["top_objection"],
                "top_tip": rec["top_tip"],
                "round2": (
                    {
                        "round2_action": r2_match["round2_action"],
                        "round2_action_label": action_label_map[r2_match["round2_action"]],
                        "deterministic_shift": r2_match["deterministic_shift"],
                        "tipped_into_backlash": r2_match["tipped_into_backlash"],
                        "social_influence_note": r2_match["social_influence_note"],
                        "round2_artifact_text": r2_match["round2_artifact_text"],
                    }
                    if r2_match
                    else None
                ),
            }
        )

    preferences, dropped_preferences = _side_by_side_preferences(plan, accepted)
    results = {
        "schema_version": RESULTS_SCHEMA_VERSION,
        **({"sampling_mode": plan["sampling_mode"]} if "sampling_mode" in plan else {}),
        "generated_at": utc_now_iso(),
        "reminder": SIMULATED_REMINDER,
        "simulation_id": plan["simulation_id"],
        "title": plan["title"],
        "decision_question": plan["decision_question"],
        "mode": plan["mode"],
        "comparison_design": plan["comparison_design"],
        "channel": channel,
        "panel_summary": {
            "panel_id": plan["panel"]["panel_id"],
            "panel_name": plan["panel"]["panel_name"],
            "source_type": plan["panel"]["source_type"],
            "preset": plan["panel"]["preset"],
            "panel_size": plan["panel"]["panel_size"],
            "grounded_profile_count": plan["panel"]["grounded_profile_count"],
            "segment_count": plan["panel"]["segment_count"],
            "segments": plan["panel"]["segments"],
        },
        "counts": {
            "planned_round1_jobs": len(r1_jobs_doc["jobs"]),
            "accepted_round1_records": len(accepted),
            "rejected_round1_records": len(rejected),
            "unique_panelists_round1": len({r["panelist_id"] for r in accepted}),
            "planned_round2_jobs": planned_r2_jobs,
            "accepted_round2_records": accepted_r2,
            "rejected_round2_records": sum(rejected_r2.values()),
            "dropped_side_by_side_preferences": sum(dropped_preferences.values()),
        },
        "rejected_round1_details": rejected,
        "baseline_variant_id": baseline_variant_id,
        "baseline_scenario_id": baseline_scenario_id,
        "cells": cells,
        "variant_comparison": variant_comparison,
        "side_by_side_preferences": preferences,
        "dropped_side_by_side_preferences": sum(dropped_preferences.values()),
        "dropped_side_by_side_preference_reasons": dict(dropped_preferences),
        "rejected_round2_reasons": dict(rejected_r2),
        "what_if_comparisons": what_if_comparisons,
        "ripple_analysis": ripple_analysis,
        "revision_priorities": revision_priorities,
        "reactions": reactions,
        "response_quality": audit_reactions(by_cell, panelist_lookup),
    }

    if saliency_index is not None:
        require_complete_saliency_responses(jobs, accepted)
        results["saliency"] = _validated_saliency(saliency_index, run_dir, plan, raw_r1 + raw_r2)

    target = output_path or (run_dir / "simulation-results.json")
    write_json(target, results)
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministically aggregate a SoundingRoom Content Simulator run.")
    parser.add_argument("--run-dir", type=Path, required=True, help="Run directory containing plan, jobs, and responses")
    parser.add_argument("--output", type=Path, help="Optional output path (defaults to <run-dir>/simulation-results.json)")
    parser.add_argument("--saliency-index", type=Path, help="Optional post-reaction attention heatmap index.")
    parser.add_argument("--ssr-mode", choices=("off", "lexical", "local-dense"), default="off")
    parser.add_argument("--ssr-model-path", type=Path, help="Previously provisioned local dense model directory.")
    args = parser.parse_args(argv)

    try:
        results = aggregate_simulation(
            args.run_dir, output_path=args.output, saliency_index=args.saliency_index,
            ssr_mode=args.ssr_mode, ssr_model_path=args.ssr_model_path,
        )
        c = results["counts"]
        print(f"SoundingRoom Content Simulator — Aggregated ({results['simulation_id']})")
        print(f"  {SIMULATED_REMINDER}")
        print(
            f"  Round 1: {c['accepted_round1_records']} accepted / {c['rejected_round1_records']} rejected "
            f"({c['unique_panelists_round1']} panelists)"
        )
        if results["variant_comparison"]:
            vc = results["variant_comparison"]
            if vc["winner_status"] == "incomplete":
                print(f"  Variant comparison incomplete. {vc['winner_explanation']}")
            else:
                print(
                    f"  Top variant: {vc['winner_label']} — {vc['winner_primary_goal_pct']:.1f}% primary goal "
                    f"({vc['winner_delta_pts']:+.1f} pts vs baseline)"
                )
        else:
            cell = results["cells"][0]
            print(
                f"  Single-asset result: {cell['variant_label']} — {cell['primary_goal_pct']:.1f}% primary goal, "
                f"{cell['positive_pct']:.1f}% positive, {cell['negative_pct']:.1f}% negative"
            )
        if results["what_if_comparisons"]:
            incomplete = sum(wi["comparison_status"] == "incomplete" for wi in results["what_if_comparisons"])
            print(f"  What-If comparisons: {len(results['what_if_comparisons']) - incomplete} complete, {incomplete} incomplete")
        if results["ripple_analysis"]:
            print(f"  Round-2 Public Ripple cells computed: {len(results['ripple_analysis']['cells'])}")
        if c["rejected_round2_records"]:
            print(f"  Round-2: {c['accepted_round2_records']} accepted / {c['rejected_round2_records']} rejected")
            for reason, count in sorted(results["rejected_round2_reasons"].items()):
                print(f"    {reason} ({count})")
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, StopIteration) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
