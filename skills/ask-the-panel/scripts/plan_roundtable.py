#!/usr/bin/env python3
"""Build a deterministic, local Ask the Panel dispatch plan."""

import argparse
from collections import Counter, deque
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from panel_io import array, by_id, mapping, parse_json, read_json, string, write_json

SIMULATOR_SCRIPTS = Path(__file__).resolve().parents[2] / "content-simulator" / "scripts"
if str(SIMULATOR_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SIMULATOR_SCRIPTS))

from content_simulator_lib import SAMPLING_MODES, VERBALIZED_INSTRUCTIONS, profile_reaction_fields

PANEL_MEMBER = "saved-audience-panel.json"
SUPPORTED_PANELS = {"saved-audience-panel-v2", "saved-audience-panel-v3"}
PRESET_COUNTS = {"quick": 20, "standard": 40, "large": 100}
PRESETS = ("pulse", *PRESET_COUNTS, "custom")
DEFAULT_THEMES = {
    "clarity": "Clarity",
    "relevance": "Relevance",
    "credibility": "Credibility",
    "value": "Value",
    "risk": "Risk",
    "differentiation": "Differentiation",
}
PERSONA_FIELDS = (
    "role_context", "decision_context", "motivations", "anxieties", "triggers",
    "objections", "proof_needs",
)
LENSES = (
    "First impression",
    "Practical fit",
    "Proof and verification",
    "Trade-offs",
    "Meaning of the exact wording",
)
READING_CONTEXTS = ("A quick scan", "A careful read", "A second look")


def fingerprint(value):
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def load_saved_panel(source):
    source = Path(source)
    if source.suffix.lower() == ".zip":
        with ZipFile(source) as archive:
            members = [info for info in archive.infolist() if info.filename == PANEL_MEMBER]
            if len(members) != 1:
                raise ValueError(f"ZIP must contain exactly one root {PANEL_MEMBER}")
            member = members[0]
            if member.file_size > 16 * 1024 * 1024:
                raise ValueError(f"{PANEL_MEMBER} in the ZIP exceeds 16 MiB")
            return parse_json(archive.read(member).decode("utf-8-sig"))
    return read_json(source)


def saved_roster(panel):
    panel = mapping(panel, "saved panel")
    version = string(panel.get("schema_version"), "saved panel.schema_version")
    if version not in SUPPORTED_PANELS:
        raise ValueError("expected saved-audience-panel-v2 or saved-audience-panel-v3")

    segments = by_id(panel.get("segments"), "segment_id", "segments")
    archetypes = by_id(panel.get("persona_archetypes"), "persona_archetype_id", "archetypes")
    profiles = by_id(
        panel.get("grounded_context_profiles"), "grounded_profile_id", "grounded profiles"
    )
    governance = mapping(panel.get("governance", {}), "governance")
    privacy = mapping(governance.get("privacy_confirmation", {}), "privacy confirmation")
    if privacy.get("confirmed") is not True:
        raise ValueError("Saved panel lacks privacy confirmation. Set governance.privacy_confirmation.confirmed to true only after privacy review.")

    roster = []
    for profile_id, profile in profiles.items():
        segment_id = string(profile.get("segment_id"), "profile.segment_id")
        archetype_id = string(profile.get("persona_archetype_id"), "profile.persona_archetype_id")
        if segment_id not in segments or archetype_id not in archetypes:
            raise ValueError(f"profile {profile_id!r} has an unknown segment or archetype")
        archetype = archetypes[archetype_id]
        if archetype.get("segment_id") != segment_id:
            raise ValueError(f"profile {profile_id!r} crosses segment boundaries")
        segment = segments[segment_id]
        snapshot = mapping(profile.get("profile_snapshot"), "profile snapshot")
        traits = {field: archetype[field] for field in PERSONA_FIELDS if field in archetype}
        traits.update(snapshot)
        traits.update(profile_reaction_fields(archetype, profile, snapshot))
        roster.append({
            "profile_id": profile_id,
            "display_name": string(archetype.get("display_name"), "archetype.display_name"),
            "segment_id": segment_id,
            "segment_name": string(segment.get("name"), "segment.name"),
            "segment_description": segment.get("description", ""),
            "traits": traits,
            "profile_boundary": archetype.get("inference_boundary", ""),
            "evidence_strength": archetype.get("evidence_strength"),
            "evidence_ids": archetype.get("evidence_ids", []),
            "finding_ids": archetype.get("finding_ids", []),
            "context_provenance": profile.get("context_attribute_provenance", []),
        })
    return {
        "source": "saved",
        "schema_version": version,
        "panel_id": string(panel.get("panel_id"), "saved panel.panel_id"),
        "name": string(panel.get("panel_name"), "saved panel.panel_name"),
        "version": string(panel.get("version"), "saved panel.version"),
        "scope": mapping(panel.get("audience_scope"), "audience scope"),
        "claim_boundary": panel.get("claim_boundary", ""),
        "allowed_uses": governance.get("allowed_uses", []),
        "excluded_uses": governance.get("excluded_uses", []),
    }, roster


def inline_roster(audience):
    if isinstance(audience, str):
        audience = {"description": audience}
    audience = mapping(audience, "audience")
    description = string(audience.get("description"), "audience.description")
    profiles = audience.get("profiles", [{"name": "Audience perspective", "role": description}])
    segment_ids = {}
    roster = []
    for index, profile in enumerate(array(profiles, "audience.profiles"), 1):
        profile = mapping(profile, f"audience.profiles[{index - 1}]")
        name = string(profile.get("name"), "inline profile.name")
        segment = string(profile.get("segment", "General audience"), "inline profile.segment")
        if segment not in segment_ids:
            segment_ids[segment] = f"segment-{len(segment_ids) + 1:03d}"
        traits = mapping(profile.get("traits", {}), "inline profile.traits").copy()
        traits.update(profile_reaction_fields(profile, traits))
        if "role" in profile:
            traits["role_context"] = string(profile["role"], "inline profile.role")
        roster.append({
            "profile_id": f"profile-{index:03d}",
            "display_name": name,
            "segment_id": segment_ids[segment],
            "segment_name": segment,
            "segment_description": "",
            "traits": traits,
            "profile_boundary": "Use the supplied audience description and stated profile traits.",
            "evidence_strength": "provisional",
            "evidence_ids": [],
            "finding_ids": [],
            "context_provenance": [],
        })
    return {
        "source": "provisional",
        "name": string(audience.get("name", "Provisional audience"), "audience.name"),
        "scope": {"audience": description},
        "claim_boundary": "Audience and role assumptions are run-local.",
        "allowed_uses": [],
        "excluded_uses": [],
    }, roster


def normalize_question(request):
    question = string(request.get("question"), "request.question")
    content = request.get("content", "")
    if not isinstance(content, str):
        raise ValueError("request.content must be a string")
    claims = by_id(request.get("claims", []), "claim_id", "claims")
    themes = by_id(request.get("themes", [
        {"theme_id": key, "label": label} for key, label in DEFAULT_THEMES.items()
    ]), "theme_id", "themes")
    rating_scale = string(request.get("rating_scale", "agreement"), "request.rating_scale")
    if rating_scale not in {"agreement", "numeric"}:
        raise ValueError("rating_scale must be agreement or numeric")
    return {
        "question": question,
        "content": content,
        "claims": [
            {"claim_id": key, "text": string(row.get("text"), "claim.text")}
            for key, row in claims.items()
        ],
        "themes": [
            {"theme_id": key, "label": string(row.get("label"), "theme.label")}
            for key, row in themes.items()
        ],
        "rating_scale": rating_scale,
    }


def profile_order(roster):
    """Deal each segment one profile per pass until every profile has a turn."""
    by_segment = {}
    for profile in sorted(roster, key=lambda row: (row["segment_id"], row["profile_id"])):
        by_segment.setdefault(profile["segment_id"], deque()).append(profile["profile_id"])
    queues = deque(by_segment.values())
    order = []
    while queues:
        queue = queues.popleft()
        order.append(queue.popleft())
        if queue:
            queues.append(queue)
    return order


def create_plan(request, saved_panel=None, *, sampling_mode=None):
    request = mapping(request, "request")
    if ("audience" in request) == (saved_panel is not None):
        raise ValueError("provide exactly one of --panel and request.audience")
    panel, roster = (
        inline_roster(request["audience"]) if saved_panel is None else saved_roster(saved_panel)
    )
    if not roster:
        raise ValueError("the audience must contain at least one profile")
    mode = string(request.get("mode", "roundtable"), "request.mode")
    if mode not in {"roundtable", "interview"}:
        raise ValueError("mode must be roundtable or interview")
    sampling_mode = request.get("sampling_mode", "standard") if sampling_mode is None else sampling_mode
    if sampling_mode not in SAMPLING_MODES:
        raise ValueError("sampling_mode must be standard, verbalized, or verbalized_tail.")
    if mode == "interview" and sampling_mode in VERBALIZED_INSTRUCTIONS:
        raise ValueError("verbalized sampling applies only to roundtables.")
    if mode == "interview" and ("preset" in request or "count" in request):
        raise ValueError("preset and count apply only to roundtables")
    preset = string(request.get("preset", "pulse"), "request.preset") if mode == "roundtable" else None
    if mode == "roundtable" and preset not in PRESETS:
        raise ValueError(f"preset must be one of {', '.join(PRESETS)}")
    if "count" in request and preset != "custom":
        raise ValueError("count applies only to the custom preset")
    count = request.get("count") if preset == "custom" else PRESET_COUNTS.get(preset, len(roster))
    if type(count) is not int or count < 1:
        raise ValueError("custom count must be a positive integer")
    if mode == "interview":
        count = 0
    if mode == "interview" and request.get("claims"):
        raise ValueError("structured claims apply only to roundtables")

    roster.sort(key=lambda row: row["profile_id"])
    plan = {
        "schema_version": "ask-the-panel-plan-v1",
        "mode": mode,
        "preset": preset,
        "planned_calls": count,
        "panel": panel,
        "profiles": roster,
        "request": normalize_question(request),
    }
    if sampling_mode in VERBALIZED_INSTRUCTIONS:
        plan["sampling_mode"] = sampling_mode
    plan_id = fingerprint(plan)
    order = profile_order(roster)
    replicates = Counter()
    jobs = []
    for index in range(count):
        profile_id = order[index % len(order)]
        replicate = replicates[profile_id]
        replicates[profile_id] += 1
        offset = int(fingerprint([profile_id, plan_id])[:8], 16)
        jobs.append({
            "job_id": f"{plan_id}-{index + 1:04d}",
            "profile_id": profile_id,
            "replicate": replicate + 1,
            **({"sampling_mode": sampling_mode, "sampling_instruction": VERBALIZED_INSTRUCTIONS[sampling_mode]}
               if sampling_mode in VERBALIZED_INSTRUCTIONS else {}),
            "situation": {
                "reading_context": READING_CONTEXTS[(offset + replicate // len(LENSES)) % len(READING_CONTEXTS)],
                "lens": LENSES[(offset + replicate) % len(LENSES)],
            },
        })
    return {**plan, "plan_id": plan_id, "jobs": jobs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--panel", type=Path, help="Saved Audience Panel Builder JSON or ZIP")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sampling-mode", choices=SAMPLING_MODES, help="Override request sampling mode (standard by default).")
    args = parser.parse_args()
    try:
        if args.out.resolve() in {
            source.resolve() for source in (args.request, args.panel) if source is not None
        }:
            raise ValueError("output must be separate from inputs")
        panel = load_saved_panel(args.panel) if args.panel is not None else None
        if args.panel is not None:
            panel = mapping(panel, "saved panel")
        plan = create_plan(read_json(args.request), panel, sampling_mode=args.sampling_mode)
        write_json(args.out, plan)
    except (OSError, ValueError, BadZipFile, RuntimeError, NotImplementedError, EOFError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")

    print(f"Planned roundtable calls: {plan['planned_calls']}")
    if plan["mode"] == "interview":
        print("Direct interview: one call per question.")
    else:
        profiles = {profile["profile_id"]: profile for profile in plan["profiles"]}
        segment_names = {profile["segment_id"]: profile["segment_name"] for profile in profiles.values()}
        allocations = Counter(profiles[job["profile_id"]]["segment_id"] for job in plan["jobs"])
        for segment_id, name in sorted(segment_names.items(), key=lambda item: (item[1], item[0])):
            print(f"  {name}: {allocations[segment_id]}")
    print(f"Plan: {args.out}")


if __name__ == "__main__":
    main()
