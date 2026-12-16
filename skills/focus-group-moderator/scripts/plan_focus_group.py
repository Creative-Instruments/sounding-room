#!/usr/bin/env python3
"""Plan a focus group or interview, seal Round 0, and prepare invitations."""

import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from focus_group_lib import (
    DISPOSITIONS, MODES, PLAN_VERSION, array, by_id, choice, integer, load_saved_panel,
    make_baseline_lock, mapping, moderator_probe, next_turn_guidance, optional_timestamp, public_history,
    read_json, saved_roster, string, unlocked_baselines, validate_rounds, write_json,
)


def inline_panel(audience, count):
    if isinstance(audience, str):
        audience = {"description": audience}
    audience = mapping(audience, "audience")
    description = string(audience.get("description"), "audience.description")
    profiles = audience.get("profiles")
    if profiles is None:
        # These are provisional lenses on the stated audience, independent of speaking style.
        lenses = ("Daily use", "First use", "Alternatives", "Decision context",
                  "Capacity", "Exceptions", "Trust", "Long-term fit")
        profiles = [{
            "name": f"Participant {index + 1}", "role": description,
            "traits": {"discussion_lens": lens},
        } for index, lens in enumerate(lenses[:count])]
    candidates = []
    for index, profile in enumerate(array(profiles, "audience.profiles"), 1):
        profile = mapping(profile, "inline profile")
        traits = dict(mapping(profile.get("traits", {}), "inline profile traits"))
        traits["role_context"] = string(profile.get("role", description), "inline profile role")
        candidate = {
            "profile_id": f"inline-{index}",
            "display_name": string(profile.get("name"), "inline profile name"),
            "segment_id": string(profile.get("segment", "General audience"), "inline profile segment"),
            "segment_name": profile.get("segment", "General audience"),
            "traits": traits,
        }
        if "disposition" in profile:
            disposition = profile["disposition"]
            if disposition == "practical_skeptic":
                disposition = "calibrated_skeptic"
            candidate["disposition"] = choice(disposition, DISPOSITIONS, f"inline profile {index} disposition")
        candidates.append(candidate)
    return {
        "source": "provisional", "name": string(audience.get("name", "Audience for this session"), "audience name"),
        "scope": {"audience": description}, "claim_boundary": "Audience and role assumptions are specific to this simulation.",
        "allowed_uses": [], "excluded_uses": [],
    }, candidates


def select_profiles(candidates, requested_ids, count):
    if requested_ids is not None:
        ids = [string(identifier, "profile ID") for identifier in array(requested_ids, "profile_ids")]
        indexed = by_id(candidates, "profile_id", "available profiles")
        if len(ids) != count or len(set(ids)) != len(ids) or set(ids) - set(indexed):
            raise ValueError("profile_ids must select exactly the requested number of distinct available profiles")
        return [indexed[identifier] for identifier in ids]
    # Give each available segment a seat before taking further profiles from the same segment.
    groups = {}
    for candidate in candidates:
        groups.setdefault(candidate["segment_id"], []).append(candidate)
    return [group[i] for i in range(count) for group in groups.values() if i < len(group)][:count]


def create_plan(request, panel=None):
    request = mapping(request, "request")
    mode = choice(request.get("mode", "focus_group"), MODES, "mode")
    if panel is not None and "audience" in request:
        raise ValueError("choose a saved panel or an inline audience")
    request_ids = request.get("profile_ids")
    default = len(array(request_ids, "profile_ids")) if request_ids is not None else (1 if mode == "moderated_interview" else 4)
    count = integer(request.get("participant_count", default), 1 if mode == "moderated_interview" else 4,
                    1 if mode == "moderated_interview" else 8, "participant_count")
    panel_context, candidates = saved_roster(panel) if panel is not None else inline_panel(request.get("audience"), count)
    selected = select_profiles(candidates, request_ids, count)
    if len(selected) != count:
        raise ValueError(f"The audience has {len(selected)} available profiles for {count} seats. Select another panel or revise the audience.")
    reserved_names = {p["display_name"].casefold() for p in selected}
    used_names = set()
    participants = []
    for index, p in enumerate(selected):
        name = p["display_name"]
        if name.casefold() in used_names:
            number = 2
            alias = f"{name} ({number})"
            while alias.casefold() in reserved_names:
                number += 1
                alias = f"{name} ({number})"
            name = alias
        used_names.add(name.casefold())
        reserved_names.add(name.casefold())
        participants.append({
            **p, "display_name": name, "participant_id": f"participant-{index + 1}",
            "disposition": p.get("disposition", "measured_contributor" if mode == "moderated_interview"
                                 else DISPOSITIONS[index % len(DISPOSITIONS)]),
        })
    topics = array(request.get("discussion_guide"), "discussion_guide")
    if not 2 <= len(topics) <= 5:
        raise ValueError("Discussion Guide needs 2–5 topics")
    guide = []
    for index, topic in enumerate(topics, 1):
        topic = mapping(topic, "guide topic")
        guide.append({
            "topic_id": f"topic-{index}",
            "title": string(topic.get("title"), "topic title"),
            "question": string(topic.get("question"), "topic question"),
        })
    openers = ([p["participant_id"] for p in participants if p["disposition"] != "dominant_driver"]
               or [p["participant_id"] for p in participants])
    budget = integer(request.get("max_rounds_per_topic", 2), 1, 3, "max_rounds_per_topic")
    stimulus = request.get("stimulus", "")
    if not isinstance(stimulus, str):
        raise ValueError("stimulus must be text")
    decision = string(request.get("decision", "Identify what to clarify or test next."), "decision")
    target = string(request.get("stance_target", stimulus.strip() or guide[0]["question"]), "stance_target")
    return {
        "schema_version": PLAN_VERSION, "mode": mode, "panel": panel_context,
        "title": string(request.get("title", "Focus group readout" if mode == "focus_group"
                                   else "Moderated interview readout"), "title"),
        "decision": decision, "stance_target": target,
        "stimulus": stimulus, "discussion_guide": guide, "max_rounds_per_topic": budget,
        "max_participant_turns": count * len(guide) * budget, "participants": participants,
        "opening_speakers": {topic["topic_id"]: openers[i % len(openers)] for i, topic in enumerate(guide)},
        **optional_timestamp(request),
    }


def seal(destination, plan, rows):
    """Publish a validated, complete baseline file without replacing any existing lock."""
    payload = json.dumps(make_baseline_lock(plan, rows), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        os.link(temporary, destination)  # Atomic create-if-absent on the session filesystem.
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def participant_packet(plan, baselines, rounds, *, participant_id, topic_id, round_number, moderator_prompt):
    """Build one seat's context from validated baseline and discussion rows."""
    participant = by_id(plan["participants"], "participant_id", "participants").get(participant_id)
    if participant is None:
        raise ValueError("unknown participant ID")
    next_turn_guidance(plan, baselines, rounds, topic_id=topic_id, round_number=round_number)
    moderator = moderator_probe(moderator_prompt)
    moderator_id = f"{topic_id}-r{round_number}-moderator"
    if rounds and rounds[-1]["moderator_id"] == moderator_id:
        current = rounds[-1]
        if any(row["participant_id"] == participant_id for row in current["turns"]):
            raise ValueError("participant already has a turn in this round")
        if current["moderator"] != moderator:
            raise ValueError("moderator prompt must match the recorded question for this round")
    history = [row for row in public_history(rounds) if row["turn_id"] != moderator_id]
    return {
        "participant": participant,
        "baseline": next(row for row in baselines if row["participant_id"] == participant_id),
        "prior_turns": [row for item in rounds for row in item["turns"]
                        if row["participant_id"] == participant_id],
        "public_history": history,
        "responding_to_turn_ids": [row["turn_id"] for row in history
                                   if row["topic_id"] == topic_id and "participant_id" in row
                                   and row["participant_id"] != participant_id],
        "topic_id": topic_id,
        "round": round_number,
        "moderator_turn_id": moderator_id,
        "moderator_prompt": moderator,
        "stance_target": plan["stance_target"],
        "stimulus": plan["stimulus"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("request", type=Path)
    plan.add_argument("--panel", type=Path)
    plan.add_argument("--out", required=True, type=Path)
    lock = commands.add_parser("seal-baselines")
    lock.add_argument("plan", type=Path)
    lock.add_argument("baselines", type=Path)
    lock.add_argument("--out", required=True, type=Path)
    guide = commands.add_parser("guide")
    guide.add_argument("plan", type=Path)
    guide.add_argument("lock", type=Path)
    guide.add_argument("discussion", type=Path)
    guide.add_argument("--topic", required=True)
    guide.add_argument("--round", required=True, type=int, dest="round_number")
    packet = commands.add_parser("packet", help="Build the isolated context for one participant turn")
    packet.add_argument("--plan", required=True, type=Path)
    packet.add_argument("--round0", required=True, type=Path, dest="lock")
    packet.add_argument("--discussion", required=True, type=Path)
    packet.add_argument("--participant-id", required=True)
    packet.add_argument("--topic-id", required=True, dest="topic")
    packet.add_argument("--round", required=True, type=int, dest="round_number")
    packet.add_argument("--moderator-prompt", required=True)
    packet.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "plan":
            if args.out.resolve() in {source.resolve() for source in (args.request, args.panel) if source}:
                raise ValueError("output must be separate from inputs")
            write_json(args.out, create_plan(read_json(args.request), load_saved_panel(args.panel) if args.panel else None))
        else:
            prepared = mapping(read_json(args.plan), "plan")
            if prepared.get("schema_version") != PLAN_VERSION:
                raise ValueError(f"expected {PLAN_VERSION}")
            if args.command == "seal-baselines":
                seal(args.out, prepared, read_json(args.baselines))
            else:
                baseline = unlocked_baselines(prepared, read_json(args.lock))
                rounds = validate_rounds(prepared, read_json(args.discussion), baselines=baseline)
                if args.command == "guide":
                    guidance = next_turn_guidance(prepared, baseline, rounds, topic_id=args.topic, round_number=args.round_number)
                    print(json.dumps({**guidance, "public_history": public_history(rounds)}, indent=2, ensure_ascii=False))
                else:
                    if args.output and args.output.resolve() in {
                        source.resolve() for source in (args.plan, args.lock, args.discussion)
                    }:
                        raise ValueError("output must be separate from inputs")
                    context = participant_packet(prepared, baseline, rounds, participant_id=args.participant_id,
                                                 topic_id=args.topic, round_number=args.round_number,
                                                 moderator_prompt=args.moderator_prompt)
                    if args.output:
                        write_json(args.output, context)
                    else:
                        print(json.dumps(context, indent=2, ensure_ascii=False, allow_nan=False))
    except (BadZipFile, KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
