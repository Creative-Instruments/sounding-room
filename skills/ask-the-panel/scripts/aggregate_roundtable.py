#!/usr/bin/env python3
"""Aggregate Ask the Panel roundtable responses and interview transcripts."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, median, pvariance

from panel_io import array, by_id, mapping, parse_json, read_json, string, write_json

import plan_roundtable  # Adds the bundled shared scripts to the import path.
from content_simulator_lib import (
    REACTION_QUALITY_MESSAGES, VERBALIZED_INSTRUCTIONS, response_quality, select_verbalized_response,
)

STANCE = ("supportive", "mixed", "critical")
AGREEMENT = ("agree", "neutral", "disagree")
DIRECTIONS = ("resonates", "concern")


def read_rows(source):
    if source.suffix.lower() != ".jsonl":
        data = read_json(source)
        return [data] if isinstance(data, dict) else array(data, "records")

    rows = []
    for number, line in enumerate(source.read_text(encoding="utf-8-sig").split("\n"), 1):
        if line.strip():
            try:
                rows.append(parse_json(line))
            except ValueError as exc:
                raise ValueError(f"{source.name}:{number}: {exc}") from exc
    return rows


def normalize_responses(plan, profiles, jobs, rows):
    request = plan["request"]
    planned_claims = by_id(request.get("claims"), "claim_id", "planned claims")
    themes = by_id(request.get("themes"), "theme_id", "planned themes")
    responses = by_id(rows, "job_id", "responses")
    unknown = responses.keys() - jobs.keys()
    if unknown:
        raise ValueError(f"unknown response job_id {min(unknown)!r}")

    completed = []
    for job_id, job in jobs.items():
        if job_id not in responses:
            continue
        response = responses[job_id]
        sampling_mode = job.get("sampling_mode")
        if sampling_mode in VERBALIZED_INSTRUCTIONS and "candidates" in response:
            response = select_verbalized_response(response, job_id, mode=sampling_mode)
        reaction = string(response.get("reaction"), f"{job_id}.reaction")
        stance = string(response.get("stance"), f"{job_id}.stance")
        if stance not in STANCE:
            raise ValueError(f"{job_id}.stance must be one of {', '.join(STANCE)}")
        objection = response.get("objection")
        if objection is not None:
            objection = string(objection, f"{job_id}.objection")
        signals = by_id(response.get("signals", []), "theme_id", f"{job_id}.signals")
        tags = []
        for theme_id, signal in signals.items():
            direction = string(signal.get("direction"), f"{job_id}.signal.direction")
            quote = string(signal.get("quote"), f"{job_id}.signal.quote")
            if theme_id not in themes or direction not in DIRECTIONS:
                raise ValueError(f"{job_id}.signals contains an unknown theme or direction")
            if quote not in reaction and quote not in (objection or ""):
                raise ValueError(f"{job_id}.signal.quote must be verbatim from the reaction or objection")
            tags.append({"theme_id": theme_id, "direction": direction, "quote": quote})
        submitted = by_id(response.get("ratings", []), "claim_id", f"{job_id}.ratings")
        if submitted.keys() != planned_claims.keys():
            raise ValueError(f"{job_id}.ratings must cover each planned claim exactly once")
        ratings = []
        for claim_id in planned_claims:
            rating = submitted[claim_id]
            why = string(rating.get("why"), f"{job_id}.rating.why")
            if request["rating_scale"] == "numeric":
                score = rating.get("score")
                if "agreement" in rating or type(score) is not int or not 0 <= score <= 10:
                    raise ValueError(f"{job_id}.rating requires an integer score from 0 to 10")
                ratings.append({"claim_id": claim_id, "score": score, "why": why})
            else:
                agreement = string(rating.get("agreement"), f"{job_id}.rating.agreement")
                if "score" in rating or agreement not in AGREEMENT:
                    raise ValueError(f"{job_id}.rating requires agree, neutral or disagree")
                ratings.append({"claim_id": claim_id, "agreement": agreement, "why": why})

        profile = profiles[job["profile_id"]]
        completed.append({
            "job_id": job_id,
            "profile_id": job["profile_id"],
            "display_name": profile["display_name"],
            "segment_id": profile["segment_id"],
            "segment_name": profile["segment_name"],
            "replicate": job["replicate"],
            "role_context": profile.get("traits", {}).get("role_context", ""),
            "situation": job["situation"],
            "stance": stance,
            "reaction": reaction,
            "objection": objection,
            "signals": tags,
            "ratings": ratings,
        })
    return completed


def normalize_follow_ups(plan, profiles, responses, rows):
    accepted = {row["job_id"]: row for row in responses}
    records = by_id(rows, "follow_up_id", "follow-ups")
    transcripts = []
    for follow_up_id, record in records.items():
        if record.get("plan_id") != plan["plan_id"]:
            raise ValueError(f"{follow_up_id} must bind to the current plan_id")
        profile_id = string(record.get("profile_id"), f"{follow_up_id}.profile_id")
        if profile_id not in profiles:
            raise ValueError(f"{follow_up_id} has an unknown profile_id")
        profile = profiles[profile_id]
        job_id = record.get("job_id")
        if job_id is not None:
            job_id = string(job_id, f"{follow_up_id}.job_id")
            if job_id not in accepted or accepted[job_id]["profile_id"] != profile_id:
                raise ValueError(f"{follow_up_id} must refer to an accepted response by that profile")
        turns = []
        for entry in array(record.get("turns"), f"{follow_up_id}.turns"):
            entry = mapping(entry, f"{follow_up_id}.turn")
            turns.append({
                "question": string(entry.get("question"), f"{follow_up_id}.turn.question"),
                "answer": string(entry.get("answer"), f"{follow_up_id}.turn.answer"),
            })
        if not turns:
            raise ValueError(f"{follow_up_id} requires at least one question and answer")
        transcripts.append({
            "follow_up_id": follow_up_id,
            "plan_id": plan["plan_id"],
            "profile_id": profile_id,
            "display_name": profile["display_name"],
            "segment_id": profile["segment_id"],
            "segment_name": profile["segment_name"],
            "job_id": job_id,
            "role_context": profile.get("traits", {}).get("role_context", ""),
            "stance": accepted[job_id]["stance"] if job_id else None,
            "turns": turns,
        })
    return transcripts


def distribution(values, categories):
    counts = Counter(values)
    total = sum(counts.values())
    return {
        "n": total,
        "counts": {category: counts[category] for category in categories},
        "shares": {category: counts[category] / total if total else None for category in categories},
    }


def score_bucket(score):
    if score >= 7:
        return "agree"
    if score <= 3:
        return "disagree"
    return "neutral"


def summarize_ratings(request, rows):
    ratings = defaultdict(list)
    for row in rows:
        for rating in row["ratings"]:
            value = rating["score"] if request["rating_scale"] == "numeric" else rating["agreement"]
            ratings[rating["claim_id"]].append(value)
    results = []
    numeric = request["rating_scale"] == "numeric"
    for claim in request["claims"]:
        values = ratings[claim["claim_id"]]
        buckets = [score_bucket(score) for score in values] if numeric else values
        result = {**claim, **distribution(buckets, AGREEMENT)}
        if numeric:
            counts = Counter(values)
            result.update({
                "mean": fmean(values) if values else None,
                "median": median(values) if values else None,
                "score_counts": {str(score): counts[score] for score in range(11)},
            })
        results.append(result)
    return results


def quote_by(row, quote):
    return {
        "quote": quote,
        "job_id": row["job_id"],
        "display_name": row["display_name"],
        "segment_name": row["segment_name"],
    }


def summarize_themes(request, rows):
    groups = defaultdict(list)
    for row in rows:
        for signal in row["signals"]:
            key = (signal["theme_id"], signal["direction"])
            groups[key].append(quote_by(row, signal["quote"]))
    themes = [
        {
            **theme,
            "direction": direction,
            "mentions": len(groups[(theme["theme_id"], direction)]),
            "share": len(groups[(theme["theme_id"], direction)]) / len(rows),
            "evidence": groups[(theme["theme_id"], direction)],
        }
        for theme in request["themes"]
        for direction in DIRECTIONS
        if groups[(theme["theme_id"], direction)]
    ]
    themes.sort(key=lambda theme: (-theme["mentions"], theme["theme_id"], theme["direction"]))
    return {
        "consensus": [theme for theme in themes if theme["mentions"] * 2 > len(rows)],
        "other_themes": [theme for theme in themes if theme["mentions"] * 2 <= len(rows)],
    }


def top_objections(rows):
    concerns = Counter(
        signal["theme_id"] for row in rows for signal in row["signals"]
        if signal["direction"] == "concern"
    )
    ranked = []
    for row in rows:
        objection = row["objection"]
        if objection is None:
            continue
        priority = max((
            concerns[signal["theme_id"]] for signal in row["signals"]
            if signal["direction"] == "concern" and signal["quote"] in objection
        ), default=0)
        ranked.append((priority, row))
    severity = {"critical": 0, "mixed": 1, "supportive": 2}
    ranked.sort(key=lambda item: (severity[item[1]["stance"]], -item[0], item[1]["job_id"]))
    quotes = {}
    for _, row in ranked:
        objection = row["objection"]
        key = " ".join(objection.casefold().split())
        quotes.setdefault(key, {**quote_by(row, objection), "stance": row["stance"]})
    return list(quotes.values())[:5]


def summarize_group(request, rows):
    return {
        "stance": distribution((row["stance"] for row in rows), STANCE),
        "claims": summarize_ratings(request, rows),
        **summarize_themes(request, rows),
        "objections": top_objections(rows),
    }


def fault_lines(request, segments):
    observed = [segment for segment in segments if segment["stance"]["n"]]
    if len(observed) < 2:
        return []
    metrics = [("stance", None, "Overall stance", [row["stance"] for row in observed])]
    for index, claim in enumerate(request["claims"]):
        metrics.append((
            "claim", claim["claim_id"], claim["text"], [row["claims"][index] for row in observed]
        ))
    result = []
    for kind, claim_id, label, splits in metrics:
        variance = sum(
            pvariance(split["shares"][category] for split in splits)
            for category in splits[0]["shares"]
        ) / 2
        if variance:
            result.append({
                "kind": kind,
                "claim_id": claim_id,
                "label": label,
                "variance": variance,
                "segments": [
                    {
                        "segment_id": segment["segment_id"],
                        "segment_name": segment["segment_name"],
                        **split,
                    }
                    for segment, split in zip(observed, splits)
                ],
            })
    result.sort(key=lambda line: -line["variance"])
    return result


def audit_reactions(request, rows_by_segment, responses):
    scores = defaultdict(list)
    numeric = request["rating_scale"] == "numeric"
    for row in responses:
        for rating in row["ratings"]:
            score = rating["score"] / 10 if numeric else 1 - AGREEMENT.index(rating["agreement"]) / 2
            scores[rating["claim_id"]].append(score)
    if not request["claims"]:
        scores["stance"] = [1 - STANCE.index(row["stance"]) / 2 for row in responses]
    return response_quality(
        list(rows_by_segment.values()), scores.values(), reaction_fields=("reaction", "objection"),
    )


def aggregate(plan, response_rows, follow_up_rows=()):
    plan = mapping(plan, "plan")
    if plan.get("schema_version") != "ask-the-panel-plan-v1":
        raise ValueError("expected ask-the-panel-plan-v1")
    profiles = by_id(plan.get("profiles"), "profile_id", "planned profiles")
    jobs = by_id(plan.get("jobs"), "job_id", "planned jobs")
    if len(jobs) != plan.get("planned_calls") or any(
        job.get("profile_id") not in profiles for job in jobs.values()
    ):
        raise ValueError("planned calls or job profiles do not match the plan")
    responses = normalize_responses(plan, profiles, jobs, response_rows)
    follow_ups = normalize_follow_ups(plan, profiles, responses, list(follow_up_rows))
    if plan["mode"] == "interview" and not follow_ups:
        raise ValueError("direct interview requires a follow-up transcript")

    request = plan["request"]
    segment_names = {
        profile["segment_id"]: profile["segment_name"] for profile in profiles.values()
    }
    planned_by_segment = Counter(profiles[job["profile_id"]]["segment_id"] for job in jobs.values())
    completed_by_segment = defaultdict(list)
    for row in responses:
        completed_by_segment[row["segment_id"]].append(row)
    segments = [
        {
            "segment_id": segment_id,
            "segment_name": segment_name,
            "planned_calls": planned_by_segment[segment_id],
            **summarize_group(request, completed_by_segment[segment_id]),
        }
        for segment_id, segment_name in sorted(segment_names.items(), key=lambda item: (item[1], item[0]))
    ]
    received = {row["job_id"] for row in responses}
    return {
        "schema_version": "ask-the-panel-summary-v1",
        "mode": plan["mode"],
        "plan_id": plan["plan_id"],
        "preset": plan["preset"],
        "panel_name": plan["panel"]["name"],
        "panel_source": plan["panel"]["source"],
        "request": request,
        "planned_calls": len(jobs),
        "completed_calls": len(responses),
        "missing_job_ids": [job_id for job_id in jobs if job_id not in received],
        **summarize_group(request, responses),
        "fault_lines": fault_lines(request, segments),
        "segments": segments,
        "panelists": responses,
        "follow_ups": follow_ups,
        **({"sampling_mode": plan["sampling_mode"]} if "sampling_mode" in plan else {}),
        "response_quality": audit_reactions(request, completed_by_segment, responses),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--responses", type=Path, help="Panelist records, as JSON or JSONL")
    parser.add_argument("--follow-ups", type=Path, help="Interview transcripts, as JSON or JSONL")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.out.resolve() in {
            source.resolve() for source in (args.plan, args.responses, args.follow_ups) if source is not None
        }:
            raise ValueError("output must be separate from inputs")
        if args.responses is None and args.follow_ups is None:
            raise ValueError("provide --responses, --follow-ups, or both")
        summary = aggregate(
            read_json(args.plan),
            read_rows(args.responses) if args.responses else [],
            read_rows(args.follow_ups) if args.follow_ups else [],
        )
        write_json(args.out, summary)
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")

    print(f"Roundtable responses: {summary['completed_calls']}/{summary['planned_calls']}")
    print(f"Interview transcripts: {len(summary['follow_ups'])}")
    print(f"Summary: {args.out}")


if __name__ == "__main__":
    main()
