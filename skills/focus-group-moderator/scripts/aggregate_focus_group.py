#!/usr/bin/env python3
"""Validate a completed session and compute its simulated discussion metrics."""

import argparse
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from focus_group_lib import (
    DISSONANCE, PLAN_VERSION, STANCES, SUMMARY_VERSION, array, floor_ledger, integer,
    mapping, read_json, sentences, stance_split_count, string, unlocked_baselines, validate_rounds,
    words, write_json,
)

TRAJECTORIES = ("held_firm", "persuaded_by_evidence", "social_conformance")


def rate(count, n):
    return {"count": count, "n": n, "percent": round(100 * count / n, 1) if n else None}


def distribution(values, categories):
    counts = Counter(values)
    return {key: rate(counts[key], len(values)) for key in categories}


def participant_journey(person, baseline, turns):
    spoken = [turn for turn in turns if turn["willingness_to_speak"] == "speak"]
    final_public = spoken[-1] if spoken else None
    final_stance = final_public["stance_now"] if final_public else None
    final_private = turns[-1]
    summary = {
        **{key: person[key] for key in ("participant_id", "display_name", "segment_name", "disposition")},
        "role": str(person["traits"].get("role_context", "") or ""),
        "baseline": baseline, "final_stance": final_stance, "final_private_stance": final_private["private_stance_now"],
        "final_public_turn_id": final_public["turn_id"] if final_public else None,
        "final_turn_id": final_private["turn_id"],
        "retained_dissonance": final_private["dissonance"] in ("mild", "strong"),
        "turn_ids": [turn["turn_id"] for turn in turns], "evidence_moment": None,
        "social_pressure": None, "trajectory": "held_firm",
    }
    if final_stance is None or final_stance == baseline["stance"]:
        return summary

    # Use the sustained final public position after the last different public stance.
    sustained = []
    for turn in reversed(spoken):
        if turn["stance_now"] != final_stance:
            break
        sustained.append(turn)

    if final_public["private_stance_now"] == final_stance:
        source = next((turn for turn in sustained if turn["evidence"] and
                       turn["private_stance_now"] == final_stance), None)
        if source:
            if final_private["private_stance_now"] != final_stance:
                last_agreement = max(index for index, turn in enumerate(turns)
                                     if turn["private_stance_now"] == final_stance)
                summary["private_reverted_after"] = turns[last_agreement + 1]["turn_id"]
            return {**summary, "trajectory": "persuaded_by_evidence",
                    "evidence_moment": {"turn_id": source["turn_id"], **source["evidence"]}}
    else:
        pressure = next((turn["social_pressure"] for turn in sustained if turn["social_pressure"] and
                         turn["private_stance_now"] != final_stance), None)
        if pressure and final_public["dissonance"] in ("mild", "strong"):
            return {**summary, "trajectory": "social_conformance", "social_pressure": pressure}
    raise ValueError(f'{person["display_name"]}: changed public stance lacks a supported final trajectory. '
                     "Use documented evidence or social pressure and dissonance in the sustained spoken position.")


def collapse_rate(journeys, mode):
    if mode == "moderated_interview":
        return {**rate(0, 0), "participant_ids": []}
    dissenters = [journey for journey in journeys if journey["baseline"]["stance"] in ("critical", "mixed")]
    collapsed = []
    for journey in dissenters:
        peers = Counter(peer["final_stance"] for peer in journeys if peer is not journey and peer["final_stance"] is not None)
        if not peers:
            continue
        majority, count = peers.most_common(1)[0]
        if count * 2 <= len(journeys) - 1 or journey["trajectory"] != "social_conformance":
            continue
        rank = STANCES.index
        before = abs(rank(journey["baseline"]["stance"]) - rank(majority))
        after = abs(rank(journey["final_stance"]) - rank(majority))
        if after < before:
            collapsed.append(journey["participant_id"])
    return {**rate(len(collapsed), len(dissenters)), "participant_ids": collapsed}


def speaking_balance(participants, rounds):
    ledger = floor_ledger(participants, rounds)
    by_disposition = defaultdict(Counter)
    total_words = sum(item["words"] for item in ledger.values())
    for participant in participants:
        counts = ledger[participant["participant_id"]]
        by_disposition[participant["disposition"]].update(counts)
        counts["word_share"] = rate(counts["words"], total_words)
    return {
        "total_words": total_words,
        "participants": ledger,
        "dispositions": {
            name: {**dict(counts), "word_share": rate(counts["words"], total_words)}
            for name, counts in by_disposition.items()
        },
    }


def language_diversity(turns):
    samples = [(row, words(row["public_utterance"])) for row in turns if row["public_utterance"]]
    tokens = [token for _, sample in samples for token in sample]
    bigrams = [pair for _, sample in samples for pair in zip(sample, sample[1:])]
    distinct_1 = rate(len(set(tokens)), len(tokens))
    distinct_2 = rate(len(set(bigrams)), len(bigrams))
    prior_sentences, repeats = [], []
    for row, _ in samples:
        for sentence in sentences(row["public_utterance"]):
            normalized = words(sentence)
            if len(normalized) < 7:
                continue
            match = next((earlier for earlier, sample in prior_sentences if
                          earlier["participant_id"] != row["participant_id"] and
                          SequenceMatcher(None, sample, normalized, autojunk=False).ratio() >= .85), None)
            if match:
                repeats.append({"turn_id": row["turn_id"], "earlier_turn_id": match["turn_id"], "text": sentence})
            prior_sentences.append((row, normalized))
    warnings = []
    if len(samples) >= 8 and (distinct_1["percent"] < 18 or distinct_2["percent"] < 45):
        warnings.append("Word or phrase variety was low. Check whether each voice contributed a distinct reason.")
    if repeats:
        warnings.append("Different participants used nearly identical sentences. Check the matched turns before treating those observations as independent.")
    return {"distinct_1": distinct_1, "distinct_2": distinct_2, "near_repeats": repeats, "warnings": warnings}


def normalize_debrief(debrief, evidence_ids):
    if debrief is None:
        return None
    debrief = mapping(debrief, "debrief")
    normalized = {"verdict": string(debrief.get("verdict"), "debrief verdict")}
    for section in ("themes", "next_moves"):
        rows = array(debrief.get(section), section)
        integer(len(rows), 1, 5, f"{section} count")
        items = []
        for row in rows:
            row = mapping(row, section)
            refs = [string(ref, "turn reference") for ref in array(row.get("turn_ids"), "turn_ids")]
            if not refs or len(set(refs)) != len(refs) or set(refs) - evidence_ids:
                raise ValueError(f"{section} must cite distinct participant turns from this session")
            items.append({"title": string(row.get("title"), "finding title"),
                          "detail": string(row.get("detail"), "finding detail"), "turn_ids": refs})
        normalized[section] = items
    return normalized


def aggregate(plan, lock, discussion, debrief=None):
    plan = mapping(plan, "plan")
    if plan.get("schema_version") != PLAN_VERSION:
        raise ValueError(f"expected {PLAN_VERSION}")
    baselines = unlocked_baselines(plan, lock)
    rounds = validate_rounds(plan, discussion, baselines=baselines, complete=True)
    turns = [turn for round_ in rounds for turn in round_["turns"]]
    histories = defaultdict(list)
    for turn in turns:
        histories[turn["participant_id"]].append(turn)
    journeys = [participant_journey(person, baseline, histories[person["participant_id"]])
                for person, baseline in zip(plan["participants"], baselines)]
    pushback = [{
        "turn_id": row["turn_id"], "participant_id": row["participant_id"],
        "responding_to": row["responding_to"], "public_utterance": row["public_utterance"],
    } for row in turns if row["interaction"] == "challenge"]
    persuasion = [{
        "participant_id": journey["participant_id"], **journey["evidence_moment"],
    } for journey in journeys if journey["evidence_moment"]]
    return {
        "schema_version": SUMMARY_VERSION, "mode": plan["mode"], "title": plan["title"],
        "decision": plan["decision"], "stance_target": plan["stance_target"], "panel": plan["panel"],
        "discussion_guide": plan["discussion_guide"], "stimulus": plan["stimulus"],
        "max_rounds_per_topic": plan["max_rounds_per_topic"], "rounds": rounds,
        "participants": journeys, "participant_count": len(journeys),
        "stances": {
            "baseline": distribution([row["stance"] for row in baselines], STANCES),
            "final": distribution([row["final_stance"] or "unspoken" for row in journeys], (*STANCES, "unspoken")),
        },
        "trajectories": distribution([row["trajectory"] for row in journeys], TRAJECTORIES),
        "disagreement_collapse": collapse_rate(journeys, plan["mode"]),
        "private_public_divergence": rate(sum(row["dissonance"] != DISSONANCE[0] for row in turns), len(turns)),
        "stance_splits": rate(stance_split_count(turns), len(turns)),
        "speaking_time": speaking_balance(plan["participants"], rounds),
        "peer_pushback": pushback, "evidence_persuasion": persuasion,
        "language_quality": language_diversity(turns),
        "debrief": normalize_debrief(debrief, {row["turn_id"] for row in turns}),
        "provenance": {
            "plan_sha256": lock["plan_sha256"], "baselines_sha256": lock["baselines_sha256"],
            **({"timestamp": plan["timestamp"]} if "timestamp" in plan else {}),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("lock", type=Path)
    parser.add_argument("discussion", type=Path)
    parser.add_argument("--debrief", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        sources = [p for p in (args.plan, args.lock, args.discussion, args.debrief) if p is not None]
        if args.out.resolve() in {p.resolve() for p in sources}:
            raise ValueError("output must be separate from inputs")
        write_json(args.out, aggregate(*(read_json(p) for p in sources)))
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
