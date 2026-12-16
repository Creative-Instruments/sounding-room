#!/usr/bin/env python3
"""Plan, route and aggregate a three-stage SoundingRoom crisis rehearsal."""

import argparse
from collections import Counter
from contextlib import contextmanager
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zipfile

GROUPS = (
    "affected_customers", "skeptical_journalists", "vocal_critics", "loyal_advocates",
    "employees_internal", "partners_or_regulators",
)
PRESETS = {"quick": 18, "standard": 42, "large": 100}
ENGINE_NATIVE = "Native Game Master"
ENGINE_CONCORDIA = "Concordia Engine"
REMINDER = "Reminder: this is a simulated audience panel."
STAGES = ("Incident Breaks", "Response / Statement Test", "Second-Wave Ripple & Press Follow-Up")
ACTIONS = (
    "escalate_publicly", "churn_or_boycott", "skeptical_wait", "ask_tough_questions",
    "reassured_neutral", "defend_brand",
)
STANCES = ("negative", "mixed", "neutral", "reassured", "supportive")
ELEVATED = frozenset(ACTIONS[:2])
FLAG_KINDS = ("screenshot_dunk", "evasive_pr")
KINDS = ("holding_statement", "ceo_email", "faq")
SLUG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}\Z")
MAX_PANEL_BYTES = 32 * 1024 * 1024


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as scratch:
        temp_path = Path(scratch.name)
        try:
            json.dump(data, scratch, ensure_ascii=False, indent=2, allow_nan=False)
            scratch.write("\n")
            scratch.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


@contextmanager
def state_write(path):
    lock = Path(str(path) + ".lock")
    try:
        handle = lock.open("x")
    except FileExistsError as exc:
        raise ValueError(
            f"State has a writer lock at {lock}. Run `ps -ax -o pid,command` and look for "
            "crisis_game_master.py or run_concordia_crisis.py with this run's path. "
            f"Confirm no Crisis Simulator process is writing this run before removing "
            f"the stale lock file at {lock}, then retry."
        ) from exc
    try:
        handle.close()
        yield
    finally:
        lock.unlink()


def require_object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def require_list(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return value


def require_text(value, label, *, allow_blank=False):
    if not isinstance(value, str) or (not allow_blank and not value.strip()):
        raise ValueError(f"{label} must be {'text' if allow_blank else 'nonempty text'}")
    return value.strip()


def require_id(value, label):
    value = require_text(value, label)
    if not SLUG.fullmatch(value):
        raise ValueError(f"{label} must be an ID using letters, digits, hyphens or underscores")
    return value


def normalize_audience(value, label):
    if value == "public":
        return "public"
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label} must be public or a nonempty list of group IDs")
    groups = list(dict.fromkeys(require_id(group, label) for group in value))
    if "public" in groups:
        raise ValueError(f"{label} must use the string public for public visibility")
    return groups


def visible(audience, group):
    return audience == "public" or group in audience


def normalize_brief(raw):
    raw = require_object(raw, "brief")
    facts = []
    for item in require_list(raw.get("observations", []), "observations"):
        item = require_object(item, "observation")
        stage = item.get("stage", 1)
        if type(stage) is not int or not 1 <= stage <= 3:
            raise ValueError("Observation stage must be 1, 2, or 3")
        facts.append({
            "text": require_text(item.get("text"), "observation text"),
            "stage": stage,
            "audience": normalize_audience(item.get("audience", "public"), "observation audience"),
        })
    drafts = []
    for item in require_list(raw.get("statements"), "statements"):
        item = require_object(item, "statement")
        kind = item.get("kind", "holding_statement")
        if kind not in KINDS:
            raise ValueError(f"Unknown statement kind. Choose from {', '.join(KINDS)}")
        draft_id = require_id(item.get("id"), "statement id")
        drafts.append({
            "id": draft_id,
            "label": require_text(item.get("label", draft_id), "statement label"),
            "text": require_text(item.get("text"), "statement text"),
            "kind": kind,
            "audience": normalize_audience(item.get("audience", "public"), "statement audience"),
        })
    if not 1 <= len(drafts) <= 3 or len({draft["id"] for draft in drafts}) != len(drafts):
        raise ValueError("Supply 1–3 statements with unique IDs")
    return {
        "title": require_text(raw.get("title"), "title"),
        "organization": require_text(raw.get("organization"), "organization"),
        "public_incident": require_text(raw.get("public_incident"), "public incident"),
        "observations": facts,
        "statements": drafts,
    }


def load_saved_panel(path):
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            entries = [
                entry for entry in archive.infolist()
                if not entry.is_dir() and entry.filename.rsplit("/", 1)[-1] == "saved-audience-panel.json"
            ]
            if len(entries) != 1 or entries[0].file_size > MAX_PANEL_BYTES:
                raise ValueError("ZIP must contain one saved-audience-panel.json under 32 MiB")
            return json.loads(archive.read(entries[0]))
    return read_json(path)


def panel_profiles(panel, group_map):
    panel = require_object(panel, "saved panel")
    if panel.get("schema_version") not in {"saved-audience-panel-v2", "saved-audience-panel-v3"}:
        raise ValueError("Expected an Audience Panel Builder saved-audience-panel-v2 or v3")
    governance = require_object(panel.get("governance", {}), "governance")
    privacy = require_object(governance.get("privacy_confirmation", {}), "privacy confirmation")
    if privacy.get("confirmed") is not True:
        raise ValueError("Saved panel lacks privacy confirmation. Set governance.privacy_confirmation.confirmed to true only after privacy review.")
    segments = {row["segment_id"] for row in require_list(panel.get("segments"), "segments")}
    archetypes = {row["persona_archetype_id"]: row for row in panel["persona_archetypes"]}
    strata = {row["context_stratum_id"]: row for row in panel["context_strata"]}
    profiles = []
    matched = set()
    for item in panel["grounded_context_profiles"]:
        profile_id = item["grounded_profile_id"]
        segment_id = item["segment_id"]
        if segment_id not in segments:
            raise ValueError(f"Saved panel has unknown segment_id {segment_id!r} for profile {profile_id!r}.")
        matched.update((profile_id, segment_id))
        archetype = archetypes[item["persona_archetype_id"]]
        # Include context used for simulation, excluding administrative and evidence records.
        snapshot = {
            key: value for key, value in item["profile_snapshot"].items()
            if key in {
                "role_context", "decision_context", "motivations", "anxieties",
                "proof_needs", "triggers", "objections",
            }
        }
        for key in ("triggers", "objections"):
            if key in archetype:
                snapshot.setdefault(key, archetype[key])
        for dimension in strata[item["context_stratum_id"]].get("dimensions", []):
            if dimension.get("status") in ("observed", "inferred") and dimension.get("value") is not None:
                snapshot.setdefault("context_stratum", {})[dimension["name"]] = dimension["value"]
        profiles.append({
            "id": profile_id,
            "name": archetype["display_name"],
            "group": group_map.get(profile_id, group_map.get(segment_id, "affected_customers")),
            "profile": json.dumps(snapshot, ensure_ascii=False, sort_keys=True),
        })
    if set(group_map) - matched:
        raise ValueError("Panel group map contains IDs absent from the saved panel")
    if not profiles:
        raise ValueError("Saved panel contains no grounded context profiles")
    return profiles


def source_profiles(roster=None, panel_path=None, group_map=None):
    roster = {"profiles": []} if roster is None else require_object(roster, "roster")
    profiles = list(require_list(roster.get("profiles"), "profiles"))
    if panel_path:
        profiles.extend(panel_profiles(load_saved_panel(panel_path), group_map or {}))
    return profiles


def expand_roster(raw_profiles, preset, size=None):
    profiles = []
    for raw in raw_profiles:
        raw = require_object(raw, "profile")
        profile_id = require_id(raw.get("id"), "profile id")
        group = require_id(raw.get("group"), "stakeholder group")
        if group == "public":
            raise ValueError("public is reserved for world observation visibility")
        profiles.append({
            "profile_id": profile_id,
            "group": group,
            "name": require_text(raw.get("name", profile_id), "profile name"),
            "profile": require_text(raw.get("profile"), "profile context"),
        })
    if not profiles or len({p["profile_id"] for p in profiles}) != len(profiles):
        raise ValueError("Supply stakeholder profiles with unique IDs")
    if size is not None and preset != "custom":
        raise ValueError("--size is only used with the custom preset")
    if preset == "pulse":
        total = len(profiles)
    elif preset == "custom":
        if type(size) is not int or size <= 0:
            raise ValueError("Custom size must be a positive integer")
        total = size
    else:
        total = PRESETS[preset]

    # Interleave groups before assigning replicates so a small panel gives each
    # stakeholder group a seat where the requested size allows.
    by_group = {}
    for profile in profiles:
        by_group.setdefault(profile["group"], []).append(profile)
    ordered = [
        members[index] for index in range(max(map(len, by_group.values())))
        for members in by_group.values() if index < len(members)
    ]
    members = []
    replicates = Counter()
    for index in range(total):
        profile = ordered[index % len(ordered)]
        replicates[profile["profile_id"]] += 1
        members.append({
            **profile, "stakeholder_id": f"p{index + 1:04d}",
            "replicate": replicates[profile["profile_id"]],
        })
    return members


def initialize(brief, profiles, preset, size=None, *, engine=ENGINE_NATIVE, dry_run=False):
    brief = normalize_brief(brief)
    members = expand_roster(profiles, preset, size)
    configured_groups = {profile["group"] for profile in profiles}
    represented_groups = {member["group"] for member in members}
    for item in brief["observations"] + brief["statements"]:
        audience = item["audience"]
        if audience != "public" and not set(audience) <= configured_groups:
            raise ValueError("Observation and statement audiences must use roster group IDs")
    if any(not any(visible(draft["audience"], group) for group in represented_groups)
           for draft in brief["statements"]):
        raise ValueError("Each draft needs a recipient in the planned panel")
    count = len(members)
    per_stage = [count, count * len(brief["statements"]), count * len(brief["statements"])]
    return {
        "schema_version": "crisis-world-v1",
        "run_id": hashlib.sha256(json.dumps(
            [brief, members, preset, engine, dry_run], sort_keys=True, ensure_ascii=False
        ).encode()).hexdigest()[:16],
        "engine": engine,
        "dry_run": dry_run,
        "preset": preset,
        "brief": brief,
        "members": members,
        "plan": {
            "stakeholders": count, "calls_by_stage": per_stage, "planned_calls": sum(per_stage),
            "profile_count": len(profiles),
            "omitted_profile_count": len(profiles) - len({m["profile_id"] for m in members}),
            "group_counts": dict(Counter(member["group"] for member in members)),
        },
        "completed_stage": 0,
        "rounds": [],
        "ledgers": {member["stakeholder_id"]: [] for member in members},
    }


def public_signals(rows):
    """Rank independently by signal kind so press questions survive popular quote-posts."""
    signals = []
    for kind, field in (("criticism", "rationale"), ("quote_post", "quote_post"),
                        ("press_question", "follow_up_question")):
        counts = Counter(
            row[field] for row in rows
            if row["share_publicly"] and row[field] and (
                row["press"] if kind == "press_question"
                else row["stance"] in ("negative", "mixed") or row["action"] in ELEVATED
            )
        )
        for item, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:2]:
            signals.append({"kind": kind, "text": item, "count": count})
    return signals


def stage_packets(state):
    stage = state["completed_stage"] + 1
    if stage > 3:
        raise ValueError("All three stages are complete")
    brief = state["brief"]
    drafts = [None] if stage == 1 else brief["statements"]
    signals = {}
    if stage == 3:
        rows = state["rounds"][1]
        signals = {
            draft["id"]: public_signals([r for r in rows if r["variant_id"] == draft["id"]])
            for draft in drafts
        }
    packets = []
    for branch, draft in enumerate(drafts, 1):
        variant_id = draft["id"] if draft else None
        for member in state["members"]:
            group = member["group"]
            facts = [
                {"stage": item["stage"], "text": item["text"]}
                for item in brief["observations"]
                if item["stage"] <= stage and visible(item["audience"], group)
            ]
            exposed = draft is not None and visible(draft["audience"], group)
            restricted = any(
                item["audience"] != "public" and item["stage"] <= stage and visible(item["audience"], group)
                for item in brief["observations"]
            )
            memory = [
                {key: value for key, value in row.items() if key != "variant_id"}
                for row in state["ledgers"][member["stakeholder_id"]]
                if row["variant_id"] in (None, variant_id)
            ]
            # Branch IDs and statement labels never become part of the simulated view.
            statement = {"kind": draft["kind"], "text": draft["text"]} if exposed else None
            packets.append({
                "packet_id": f'{state["run_id"]}:{stage}:{branch}:{member["stakeholder_id"]}',
                "stage": stage,
                "stakeholder": member,
                "organization": brief["organization"],
                "public_incident": brief["public_incident"],
                "observations": facts,
                "statement": statement,
                "memory": memory,
                "ripple": signals.get(variant_id, []),
                "can_share_publicly": stage == 2 and exposed and draft["audience"] == "public" and not restricted,
            })
    return copy.deepcopy(packets)


def reaction_row(raw, packet, variant_id):
    raw = require_object(raw, "reaction")
    if raw.get("packet_id") != packet["packet_id"]:
        raise ValueError("Reaction packet_id does not match the expected packet")
    stance, action = raw.get("stance"), raw.get("action")
    if stance not in STANCES or action not in ACTIONS:
        raise ValueError(f'{packet["packet_id"]}: invalid stance or action')
    flags = []
    tagged = set()
    statement = packet["statement"]
    for flag in require_list(raw.get("flags", []), "flags"):
        flag = require_object(flag, "flag")
        line = require_text(flag.get("line"), "flag line")
        kind = flag.get("kind")
        if (packet["stage"] != 2 or not statement or line not in statement["text"]
                or kind not in FLAG_KINDS):
            raise ValueError(f'{packet["packet_id"]}: flags need an exact visible draft quote and valid kind in Stage 2')
        if (line, kind) in tagged:
            raise ValueError(f'{packet["packet_id"]}: duplicate flag line and kind')
        tagged.add((line, kind))
        flags.append({"line": line, "kind": kind, "reason": require_text(flag.get("reason"), "flag reason")})
    is_shared = raw.get("share_publicly", False)
    if type(is_shared) is not bool:
        raise ValueError("share_publicly must be boolean")
    member = packet["stakeholder"]
    row = {
        "packet_id": packet["packet_id"],
        "stakeholder_id": member["stakeholder_id"],
        "group": member["group"],
        "stage": packet["stage"],
        "variant_id": variant_id,
        "exposed": statement is not None,
        "press": member["group"] == "skeptical_journalists",
        "stance": stance,
        "action": action,
        "rationale": require_text(raw.get("rationale"), "reaction rationale"),
        "share_publicly": is_shared and packet["can_share_publicly"],
        "flags": flags,
    }
    for field in ("headline", "quote_post", "follow_up_question", "answer_to_prepare"):
        row[field] = require_text(raw.get(field, ""), field, allow_blank=True)
    return row


def ingest(state, raw_rows):
    packets = stage_packets(state)
    stage = state["completed_stage"] + 1
    raw_rows = require_list(raw_rows, "reactions")
    provided = {}
    for row in raw_rows:
        row = require_object(row, "reaction")
        packet_id = require_text(row.get("packet_id"), "packet_id")
        if packet_id in provided:
            raise ValueError(f"Duplicate reaction for {packet_id}")
        provided[packet_id] = row
    expected = {packet["packet_id"] for packet in packets}
    missing, unexpected = expected - provided.keys(), provided.keys() - expected
    if missing or unexpected:
        raise ValueError(f"Stage {stage} needs exactly its planned reactions ({len(missing)} missing, {len(unexpected)} unexpected)")
    variant_ids = [None] if stage == 1 else [d["id"] for d in state["brief"]["statements"]]
    rows = [
        reaction_row(provided[packet["packet_id"]], packet, variant_id)
        for variant_id, start in zip(variant_ids, range(0, len(packets), len(state["members"])))
        for packet in packets[start:start + len(state["members"])]
    ]
    for row in rows:
        state["ledgers"][row["stakeholder_id"]].append({
            key: row[key] for key in ("stage", "variant_id", "stance", "action", "rationale",
                                      "headline", "quote_post", "follow_up_question")
        })
    state["rounds"].append(rows)
    state["completed_stage"] = stage


def summarize(rows):
    actions = Counter(row["action"] for row in rows)
    stances = Counter(row["stance"] for row in rows)
    return {
        "respondents": len(rows),
        "actions": {action: actions[action] for action in ACTIONS},
        "stances": {stance: stances[stance] for stance in STANCES},
        "elevated": sum(actions[action] for action in ELEVATED),
    }


def rate(summary):
    return 100 * summary["elevated"] / summary["respondents"]


def ranked_text(rows, field):
    counts = Counter(row[field] for row in rows if row[field])
    return [{"text": value, "count": count}
            for value, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


def ranked_flags(rows):
    grouped = {}
    for row in rows:
        for flag in row["flags"]:
            key = (flag["line"], flag["kind"])
            hits = grouped.setdefault(key, {})
            hits[row["stakeholder_id"]] = (row["group"], flag["reason"])
    return [
        {"line": line, "kind": kind, "count": len(hits),
         "groups": dict(sorted(Counter(group for group, _ in hits.values()).items())),
         "reasons": sorted({reason for _, reason in hits.values()})}
        for (line, kind), hits in
        sorted(grouped.items(), key=lambda item: (-len(item[1]), item[0]))
    ]


def ranked_questions(rows):
    grouped = {}
    for row in rows:
        question = row["follow_up_question"]
        if question:
            key = " ".join(question.casefold().rstrip("?").split())
            grouped.setdefault(key, []).append(row)
    return [
        {"question": hits[0]["follow_up_question"], "count": len(hits),
         "press_count": sum(row["press"] for row in hits),
         "elevated_count": sum(row["action"] in ELEVATED for row in hits),
         "groups": dict(sorted(Counter(row["group"] for row in hits).items())),
         "answers_to_prepare": sorted({row["answer_to_prepare"] for row in hits if row["answer_to_prepare"]})}
        for hits in sorted(grouped.values(), key=lambda hits: (
            -sum(row["press"] for row in hits), -sum(row["action"] in ELEVATED for row in hits),
            -len(hits), hits[0]["follow_up_question"],
        ))
    ]


def aggregate(state):
    if state["completed_stage"] != 3:
        raise ValueError("Complete all three stages before aggregating")
    baseline, responses, second_wave = state["rounds"]
    brief = state["brief"]
    names = {member["stakeholder_id"]: member["name"] for member in state["members"]}
    reactions = [
        {**row, "display_name": names[row["stakeholder_id"]]}
        for stage_rows in state["rounds"] for row in stage_rows
    ]
    variants = []
    timeline = [{"stage": 1, "variant_id": None, **summarize(baseline)}]
    groups = sorted(state["plan"]["group_counts"])
    matrix = []
    for draft in brief["statements"]:
        key = draft["id"]
        response = [row for row in responses if row["variant_id"] == key]
        ripple = [row for row in second_wave if row["variant_id"] == key]
        exposed_ids = {row["stakeholder_id"] for row in response if row["exposed"]}
        start = summarize([row for row in baseline if row["stakeholder_id"] in exposed_ids])
        end = summarize([row for row in response if row["exposed"]])
        late = summarize([row for row in ripple if row["exposed"]])
        variants.append({
            "id": key, "label": draft["label"], "kind": draft["kind"], "audience": draft["audience"],
            "text": draft["text"],
            "baseline": start, "response": end, "second_wave": late,
            "response_delta_pp": round(rate(end) - rate(start), 1),
            "second_wave_delta_pp": round(rate(late) - rate(end), 1),
            "flags": ranked_flags(response),
            "questions": ranked_questions(ripple),
            "public_ripple": public_signals(response),
        })
        timeline.extend([
            {"stage": 2, "variant_id": key, **summarize(response)},
            {"stage": 3, "variant_id": key, **summarize(ripple)},
        ])

    for stage, rows in enumerate(state["rounds"], 1):
        keys = [None] if stage == 1 else [draft["id"] for draft in brief["statements"]]
        for key in keys:
            branch = [row for row in rows if row["variant_id"] == key]
            for group in groups:
                cohort = [row for row in branch if row["group"] == group]
                matrix.append({
                    "stage": stage, "variant_id": key, "group": group,
                    "exposed": sum(row["exposed"] for row in cohort), **summarize(cohort),
                })
    return {
        "schema_version": "crisis-run-v1", "run_id": state["run_id"],
        "engine": state["engine"], "dry_run": state["dry_run"], "reminder": REMINDER,
        "title": brief["title"], "organization": brief["organization"],
        "public_incident": brief["public_incident"], "preset": state["preset"], "plan": state["plan"],
        "baseline": {
            **summarize(baseline),
            "headlines": ranked_text([row for row in baseline if row["press"]], "headline"),
            "pile_on_angles": ranked_text(
                [row for row in baseline if row["action"] in ELEVATED], "quote_post"
            ),
        },
        "variants": variants, "matrix": matrix, "timeline": timeline, "reactions": reactions,
    }


def add_input_arguments(parser):
    parser.add_argument("--brief", required=True)
    parser.add_argument("--roster")
    parser.add_argument("--panel", help="Saved Audience Panel Builder JSON or ZIP")
    parser.add_argument("--panel-group-map", help="JSON mapping grounded profile or segment IDs to stakeholder groups")
    parser.add_argument("--preset", default="standard", choices=("pulse", *PRESETS, "custom"))
    parser.add_argument("--size", type=int)


def initialize_from_args(args, **settings):
    if args.panel_group_map and not args.panel:
        raise ValueError("--panel-group-map needs --panel")
    group_map = (require_object(read_json(args.panel_group_map), "panel group map")
                 if args.panel_group_map else None)
    roster = read_json(args.roster) if args.roster else None
    return initialize(
        read_json(args.brief), source_profiles(roster, args.panel, group_map),
        args.preset, args.size, **settings,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create state and print planned call counts")
    add_input_arguments(init)
    init.add_argument("--state", required=True)
    for command in ("stage-packets", "ingest", "aggregate"):
        subparser = commands.add_parser(command)
        subparser.add_argument("--state", required=True)
        subparser.add_argument("--reactions" if command == "ingest" else "--output", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            with state_write(args.state):
                if Path(args.state).exists():
                    raise ValueError("State already exists. Choose a new --state path")
                state = initialize_from_args(args)
                write_json(args.state, state)
            print(json.dumps(state["plan"]))
        elif args.command == "ingest":
            with state_write(args.state):
                state = read_json(args.state)
                ingest(state, read_json(args.reactions))
                write_json(args.state, state)
        else:
            state = read_json(args.state)
            if Path(args.state).resolve() == Path(args.output).resolve():
                raise ValueError("Output must be separate from the state file")
            output = stage_packets(state) if args.command == "stage-packets" else aggregate(state)
            write_json(args.output, output)
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
        print(f"Crisis Simulator: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
