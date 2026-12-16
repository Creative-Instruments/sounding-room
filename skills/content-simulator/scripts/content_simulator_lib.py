"""Shared channel playbooks, panel loaders, and deterministic helpers for Content Simulator."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
from statistics import pvariance
import struct
from typing import Any, Mapping, Sequence
import zipfile
import zlib


REQUEST_SCHEMA_VERSION = "content-simulation-request-v1"
PLAN_SCHEMA_VERSION = "content-simulation-plan-v1"
JOBS_SCHEMA_VERSION = "content-simulation-jobs-v1"
ROUND1_RESPONSE_SCHEMA_VERSION = "content-simulation-round1-response-v1"
ROUND2_RESPONSE_SCHEMA_VERSION = "content-simulation-round2-response-v1"
RESULTS_SCHEMA_VERSION = "content-simulation-results-v1"
SYNTHESIS_SCHEMA_VERSION = "content-simulation-synthesis-v1"
SALIENCY_SCHEMA_VERSION = "content-simulation-saliency-index-v1"
SALIENCY_PROVIDERS = frozenset({"SUM", "imported_heatmap", "another_computational_provider"})
MAX_ASSET_EMBED_BYTES = 5 * 1024 * 1024
SALIENCY_CONDITIONS = {
    0: "natural_scene_mouse",
    1: "natural_scene_eye_tracking",
    2: "e_commercial",
    3: "user_interface",
}

SIMULATED_REMINDER = "Reminder: this is a simulated audience panel."

VALID_POLARITIES = frozenset({"primary_goal", "positive", "neutral", "negative"})
VALID_PRESETS = frozenset({"pulse", "quick", "standard", "large", "custom"})
VALID_COMPARISON_DESIGNS = frozenset({"auto", "single_exposure", "paired_isolated", "between_subject", "side_by_side"})
VALID_SHIFT_DIRECTIONS = frozenset(
    {"held_firm", "converted_positive", "softened_positive", "tipped_negative", "escalated_negative"}
)

PRESET_DEFAULT_SIZES: dict[str, int] = {
    "quick": 18,
    "standard": 40,
    "large": 100,
}

DEFAULT_CUSTOM_DIMENSIONS: tuple[dict[str, str], ...] = (
    {"id": "relevance", "label": "Audience Relevance", "low_anchor": "Not relevant to this role", "high_anchor": "Directly hits a live priority"},
    {"id": "clarity", "label": "Message Clarity", "low_anchor": "Confusing or vague", "high_anchor": "Immediately clear"},
    {"id": "credibility", "label": "Trust & Credibility", "low_anchor": "Unproven hype", "high_anchor": "Concrete and believable"},
    {"id": "differentiation", "label": "Distinctiveness", "low_anchor": "Sounds like everyone else", "high_anchor": "Stands apart clearly"},
    {"id": "action_pull", "label": "Pull to Act", "low_anchor": "Easy to ignore", "high_anchor": "Compelling reason to act now"},
)

CHANNEL_CATALOG: dict[str, dict[str, Any]] = {
    "email": {
        "channel_id": "email",
        "label": "Email",
        "artifact_type": "simulated_email_reaction",
        "artifact_label": "Simulated Inbox Reply or Reaction",
        "supports_public_ripple": False,
        "actions": [
            {"id": "reply_or_book", "label": "Reply or Book", "polarity": "primary_goal"},
            {"id": "click_cta", "label": "Click CTA", "polarity": "primary_goal"},
            {"id": "forward_internally", "label": "Forward Internally", "polarity": "positive"},
            {"id": "save_for_later", "label": "Save for Later", "polarity": "neutral"},
            {"id": "open_and_delete", "label": "Open & Delete", "polarity": "negative"},
            {"id": "ignore_subject", "label": "Ignore Subject", "polarity": "negative"},
            {"id": "mark_spam", "label": "Mark Spam", "polarity": "negative"},
        ],
        "default_primary_goals": ["reply_or_book", "click_cta"],
        "dimensions": [
            {"id": "subject_pull", "label": "Subject & Hook Pull", "low_anchor": "Looks like bulk spam or vague fluff", "high_anchor": "Immediately earns an open"},
            {"id": "relevance", "label": "Role & Timing Relevance", "low_anchor": "Wrong person or wrong problem", "high_anchor": "Hits an active top priority"},
            {"id": "clarity", "label": "Offer Clarity", "low_anchor": "Unclear what is offered or asked", "high_anchor": "Crystal-clear value in 5 seconds"},
            {"id": "credibility", "label": "Trust & Proof Credibility", "low_anchor": "Unsubstantiated hype", "high_anchor": "Grounded, peer-relevant proof"},
            {"id": "cta_friction", "label": "Low Friction to Act", "low_anchor": "Too much commitment too early", "high_anchor": "Easy, low-risk next step"},
            {"id": "spam_safety", "label": "Authenticity vs. Pitch Fatigue", "low_anchor": "Screams automated sequence", "high_anchor": "Reads like a thoughtful human note"},
        ],
    },
    "landing_page": {
        "channel_id": "landing_page",
        "label": "Landing Page",
        "artifact_type": "simulated_page_reaction",
        "artifact_label": "Simulated On-Page Reaction",
        "supports_public_ripple": False,
        "actions": [
            {"id": "convert_now", "label": "Convert Now", "polarity": "primary_goal"},
            {"id": "check_pricing_or_proof", "label": "Check Pricing or Proof", "polarity": "positive"},
            {"id": "bookmark_compare", "label": "Bookmark & Compare", "polarity": "neutral"},
            {"id": "drop_at_form", "label": "Drop at Form", "polarity": "negative"},
            {"id": "bounce_at_hero", "label": "Bounce at Hero", "polarity": "negative"},
        ],
        "default_primary_goals": ["convert_now"],
        "dimensions": [
            {"id": "hero_clarity", "label": "Above-the-Fold Clarity", "low_anchor": "Unclear what it is in 5 seconds", "high_anchor": "Instant clarity on product and fit"},
            {"id": "value_specificity", "label": "Specificity of Value", "low_anchor": "Generic promises", "high_anchor": "Concrete outcome and mechanism"},
            {"id": "proof_strength", "label": "Social Proof & Credibility", "low_anchor": "Missing or unrelatable proof", "high_anchor": "Specific peer proof that reduces doubt"},
            {"id": "offer_fit", "label": "Offer & Pricing Fit", "low_anchor": "Wrong tier or hidden pricing", "high_anchor": "Matches how this buyer wants to start"},
            {"id": "form_friction", "label": "Low Conversion Friction", "low_anchor": "High-friction ask or gated basics", "high_anchor": "Transparent, effortless next step"},
            {"id": "differentiation", "label": "Distinctiveness", "low_anchor": "Sounds identical to alternatives", "high_anchor": "Clear reason to pick this option"},
        ],
    },
    "pitch_and_pricing": {
        "channel_id": "pitch_and_pricing",
        "label": "Pitch & Pricing",
        "artifact_type": "simulated_prospect_reply",
        "artifact_label": "Simulated Prospect Reply or Internal Note",
        "supports_public_ripple": False,
        "actions": [
            {"id": "book_call_or_buy", "label": "Book Call or Buy", "polarity": "primary_goal"},
            {"id": "reply_with_question", "label": "Reply with Question", "polarity": "positive"},
            {"id": "request_lower_tier_or_proof", "label": "Request Lower Tier or Proof", "polarity": "positive"},
            {"id": "stall_revisit_later", "label": "Stall / Revisit Later", "polarity": "neutral"},
            {"id": "pass_on_price", "label": "Pass on Price", "polarity": "negative"},
            {"id": "pass_on_relevance", "label": "Pass on Relevance", "polarity": "negative"},
        ],
        "default_primary_goals": ["book_call_or_buy"],
        "dimensions": [
            {"id": "problem_fit", "label": "Problem & Priority Fit", "low_anchor": "Low-priority or misdiagnosed headache", "high_anchor": "Nails an expensive, top-3 pain point"},
            {"id": "roi_believability", "label": "ROI & Supporting Evidence", "low_anchor": "Unproven claims; feels risky", "high_anchor": "Concrete peer proof makes ROI easy to defend"},
            {"id": "price_value_ratio", "label": "Price-to-Value Fairness", "low_anchor": "Overpriced or disconnected from deliverables", "high_anchor": "Clearly worth the fee for the outcome"},
            {"id": "scope_clarity", "label": "Scope & Deliverable Clarity", "low_anchor": "Vague or generic offer jargon", "high_anchor": "Concrete deliverables, timeline, and roles"},
            {"id": "risk_reversal", "label": "Low Engagement Risk", "low_anchor": "High lock-in or heavy client lift", "high_anchor": "Easy entry point or low-risk structure"},
            {"id": "urgency", "label": "Reason to Act Now", "low_anchor": "Easy to defer indefinitely", "high_anchor": "Clear cost of waiting or timely catalyst"},
        ],
    },
    "social_and_pr": {
        "channel_id": "social_and_pr",
        "label": "Social & PR",
        "artifact_type": "simulated_public_reaction",
        "artifact_label": "Simulated Comment, Quote-Post, or Feed Reaction",
        "supports_public_ripple": True,
        "actions": [
            {"id": "amplify_or_share", "label": "Amplify or Share", "polarity": "primary_goal"},
            {"id": "comment_positive", "label": "Comment Positive", "polarity": "primary_goal"},
            {"id": "save_or_like", "label": "Save or Like", "polarity": "positive"},
            {"id": "scroll_past", "label": "Scroll Past", "polarity": "neutral"},
            {"id": "skeptical_comment", "label": "Skeptical Comment", "polarity": "negative"},
            {"id": "quote_critique_or_backlash", "label": "Quote-Critique or Backlash", "polarity": "negative"},
        ],
        "default_primary_goals": ["amplify_or_share", "comment_positive"],
        "dimensions": [
            {"id": "thumb_stop", "label": "Hook & Scroll-Stop", "low_anchor": "Generic opening; invisible in a fast feed", "high_anchor": "Immediately earns a pause"},
            {"id": "insight_novelty", "label": "Novelty & Substance", "low_anchor": "Recycled platitudes", "high_anchor": "Sharp POV, concrete data, or earned lesson"},
            {"id": "authenticity", "label": "Voice & Authenticity", "low_anchor": "Corporate PR spin or generic AI copy", "high_anchor": "Real, credible human voice"},
            {"id": "shareability", "label": "Social Currency / Shareability", "low_anchor": "No reason to attach your name", "high_anchor": "Makes the sharer look smart and helpful"},
            {"id": "reputation_safety", "label": "Low Backlash Risk", "low_anchor": "Tone-deaf or invites cynical pile-ons", "high_anchor": "Grounded and resilient under scrutiny"},
            {"id": "clarity", "label": "Takeaway Clarity", "low_anchor": "Rambling or buried point", "high_anchor": "Clean, memorable takeaway"},
        ],
    },
    "decks_and_longform": {
        "channel_id": "decks_and_longform",
        "label": "Decks & Longform",
        "artifact_type": "simulated_reader_note",
        "artifact_label": "Simulated Reader Note or Team Forward",
        "supports_public_ripple": False,
        "actions": [
            {"id": "champion_internally", "label": "Champion Internally", "polarity": "primary_goal"},
            {"id": "read_and_follow_up", "label": "Read & Follow Up", "polarity": "primary_goal"},
            {"id": "skim_and_park", "label": "Skim & Park", "polarity": "neutral"},
            {"id": "tune_out_midway", "label": "Tune Out Midway", "polarity": "negative"},
            {"id": "challenge_premise", "label": "Challenge Premise", "polarity": "negative"},
        ],
        "default_primary_goals": ["champion_internally", "read_and_follow_up"],
        "dimensions": [
            {"id": "narrative_arc", "label": "Narrative Flow & Structure", "low_anchor": "Disjointed or buried lead", "high_anchor": "Tight, logical arc"},
            {"id": "executive_clarity", "label": "So-What / Executive Clarity", "low_anchor": "Unclear decision or takeaway", "high_anchor": "Unmistakable executive takeaway"},
            {"id": "evidence_rigor", "label": "Evidence & Data Rigor", "low_anchor": "Hand-wavy assertions", "high_anchor": "Credible data and honest tradeoffs"},
            {"id": "practical_utility", "label": "Actionable Utility", "low_anchor": "Pure theory with nothing usable", "high_anchor": "Immediately usable playbook or framework"},
            {"id": "pacing_density", "label": "Pacing & Cognitive Load", "low_anchor": "Wall of text or bloated slides", "high_anchor": "Crisp, scannable, respects time"},
            {"id": "persuasiveness", "label": "Buy-In & Shareability", "low_anchor": "Leaves reader unmoved", "high_anchor": "Earns conviction worth defending"},
        ],
    },
}

SITUATIONAL_MODIFIER_AXES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "attention_budget",
        (
            "Rushed between meetings — 15-second skim unless hooked immediately",
            "Normal workday scan — reads carefully if first two lines feel relevant",
            "Focused review block — willing to inspect details, pricing, and proof closely",
        ),
    ),
    (
        "skepticism_posture",
        (
            "Pragmatic and open — willing to act if proof matches real-world constraints",
            "Burned by past vendors — looks closely for hidden costs, lock-in, or vague claims",
            "Evidence-first analyst — checks claims against internal numbers before engaging",
        ),
    ),
    (
        "timing_pressure",
        (
            "Active need this quarter — looking for a credible solution soon",
            "Simmering frustration — not actively shopping, but movable by a sharp offer",
            "Status-quo comfortable — needs clear ROI or urgency to break inertia",
        ),
    ),
    (
        "buying_dynamic",
        (
            "Can greenlight or take the first step solo",
            "Needs something easy to forward and defend to a co-founder, CFO, or peer",
        ),
    ),
)


class SimulationError(ValueError):
    """Raised when simulation inputs, plans, or responses fail validation."""


PROFILE_REACTION_FIELDS = ("voice_samples", "contradictions", "private_constraints")
VERBALIZED_INSTRUCTION = (
    "Write five distinct, plausible reactions from this same persona. Give each an estimated "
    "probability in the full distribution. "
    "Keep those estimates on their original scale. The five estimates can sum to less than one."
)
VERBALIZED_INSTRUCTIONS = {
    "verbalized": VERBALIZED_INSTRUCTION,
    "verbalized_tail": VERBALIZED_INSTRUCTION
    + " Include plausible tail reactions at or below 0.10 for this tail-prioritized run.",
}
SAMPLING_MODES = ("standard", *VERBALIZED_INSTRUCTIONS)
REACTION_QUALITY_MESSAGES = {
    "repeated_reactions": "Several panelists used nearly the same wording. Read repeated reactions as one perspective.",
    "cliche_concentration": "Several reactions rely on stock marketing phrases. Give more weight to specific reasons.",
    "positive_collapse": "Nearly every response gave the highest rating in part of this run. Treat that agreement as tentative.",
}
SYNTHETIC_SAMPLE_NOTE = "More simulated responses do not increase statistical confidence about real people."
_CLICHES = (
    "compelling value proposition", "resonates strongly", "game changer",
    "seamless integration", "in today s fast paced", "in todays fast paced",
)


def profile_reaction_fields(*sources):
    """Copy optional arrays, preferring the most specific profile source."""
    return {
        key: value for source in sources for key in PROFILE_REACTION_FIELDS
        if isinstance((value := source.get(key)), list)
    }


def sample_verbalized_candidate(candidates, seed, *, mode="verbalized", tau=0.10):
    """Draw by relative probability from the full pool or an explicitly requested tail."""
    if not isinstance(candidates, list) or not candidates:
        raise SimulationError("candidates must be a nonempty array.")
    weights = []
    for candidate in candidates:
        weight = candidate.get("probability") if isinstance(candidate, Mapping) else None
        if type(weight) not in (int, float) or not 0 < weight <= 1:
            raise SimulationError("Each candidate needs a numeric probability greater than 0 and at most 1.")
        weights.append(weight)
    tail = [index for index, weight in enumerate(weights) if weight <= tau] if mode == "verbalized_tail" else []
    pool = tail or list(range(len(candidates)))
    index = random.Random(seed).choices(pool, weights=[weights[index] for index in pool], k=1)[0]
    return candidates[index]


def select_verbalized_response(record, seed, *, mode="verbalized"):
    candidate = sample_verbalized_candidate(record["candidates"], seed, mode=mode)
    response = candidate.get("response")
    if not isinstance(response, Mapping):
        raise SimulationError("The selected candidate needs a response object.")
    # The job identity and collection timestamp come from the outer envelope.
    fields = ("schema_version", "job_id", "round", "panelist_id", "scenario_id", "variant_id", "collected_at")
    return {**response, **{key: record[key] for key in fields if key in record}}


def _reaction_tokens(value):
    return tuple(re.findall(r"\w+", (value or "").casefold()))


def _near_duplicate_rate(reactions):
    phrases = []
    by_phrase = defaultdict(list)
    repeated = set()
    for index, tokens in enumerate(reactions):
        ngrams = set(zip(tokens, tokens[1:], tokens[2:], tokens[3:]))
        matches = Counter(other for phrase in ngrams for other in by_phrase[phrase])
        for other, overlap in matches.items():
            if overlap / (len(ngrams) + phrases[other] - overlap) >= 0.6:
                repeated.update((index, other))
        for phrase in ngrams:
            by_phrase[phrase].append(index)
        phrases.append(len(ngrams))
    return len(repeated) / len(reactions) if reactions else 0.0


def response_quality(groups, score_groups, *, reaction_fields):
    """Audit accepted responses grouped by comparable exposure and segment.

    Each score series uses its own scale, expressed as values from 0 to 1.
    Keep examples and profile metadata out of the audit.
    """
    counts = Counter()
    segment_stats = []
    for rows in groups:
        for field in reaction_fields:
            reactions = [tokens for row in rows if (tokens := _reaction_tokens(row[field]))]
            sizes = Counter(reactions)
            counts["words"] += sum(map(len, reactions))
            for tokens in reactions:
                phrase_text = f" {' '.join(tokens)} "
                matches = sum(phrase_text.count(f" {phrase} ") for phrase in _CLICHES)
                counts["phrases"] += matches
                counts["cliche_reactions"] += bool(matches)
            counts["reactions"] += len(reactions)
            comparable = [tokens for tokens in reactions if len(tokens) >= 4]
            if len(comparable) >= 2:
                exact = sum(sizes[tokens] for tokens in set(comparable) if sizes[tokens] > 1)
                segment_stats.append((len(comparable), exact / len(comparable), _near_duplicate_rate(comparable)))
    primary = [
        tokens for rows in groups for row in rows
        if (tokens := _reaction_tokens(row[reaction_fields[0]]))
    ]
    unigrams = [word for tokens in primary for word in tokens]
    bigrams = [pair for tokens in primary for pair in zip(tokens, tokens[1:])]
    exact_rate = max((exact for _, exact, _ in segment_stats), default=0.0)
    ngram_rate = max((ngram for _, _, ngram in segment_stats), default=0.0)
    duplicate_warning = any(count >= 3 and max(exact, ngram) >= 0.5 for count, exact, ngram in segment_stats)
    scores = [(series.count(1) / len(series), pvariance(series)) for series in score_groups if len(series) >= 5]
    collapse = any(share > 0.85 and variance <= 0.01 for share, variance in scores)
    cliche_share = counts["cliche_reactions"] / max(counts["reactions"], 1)
    return {
        "distinct_1": len(set(unigrams)) / len(unigrams) if unigrams else None,
        "distinct_2": len(set(bigrams)) / len(bigrams) if bigrams else None,
        "max_segment_verbatim_duplicate_rate": exact_rate,
        "max_segment_ngram_duplicate_rate": ngram_rate,
        "max_top_box_share": max((share for share, _ in scores), default=None),
        "top_box_positive_collapse": collapse,
        "cliches_per_100_words": 100 * counts["phrases"] / max(counts["words"], 1),
        "warnings": [
            code for code, triggered in (
                ("repeated_reactions", duplicate_warning),
                ("cliche_concentration", counts["cliche_reactions"] >= 2 and cliche_share >= 0.15),
                ("positive_collapse", collapse),
            ) if triggered
        ],
        "sample_size_note": SYNTHETIC_SAMPLE_NOTE,
    }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return sha256_bytes(canonical)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SimulationError(f"Invalid UTF-8 in {path}") from exc
    except OSError as exc:
        raise SimulationError(f"Could not read {path}: {exc.strerror}") from exc


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"{value} is not a valid JSON number")


def read_json(path: Path) -> Any:
    text = read_text(path)
    try:
        return json.loads(text, parse_constant=_reject_json_constant)
    except ValueError as exc:
        raise SimulationError(f"Invalid JSON in {path}: {exc}") from exc


def read_document(path: Path, schema_version: str) -> dict[str, Any]:
    document = read_json(path)
    if not isinstance(document, dict) or document.get("schema_version") != schema_version:
        raise SimulationError(f"Expected a {schema_version} document in {path}")
    return document


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_jsonl(text: str, path: Path) -> list[dict[str, Any]]:
    records = []
    for line_no, raw in enumerate(text.split("\n"), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped, parse_constant=_reject_json_constant)
        except ValueError as exc:
            raise SimulationError(f"Invalid JSON on line {line_no} of {path}: {exc}") from exc
        if not isinstance(parsed, dict):
            raise SimulationError(f"Expected JSON object on line {line_no} of {path}")
        records.append(parsed)
    return records


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return parse_jsonl(read_text(path), path)


def resolve_channel_spec(
    channel_id: str,
    custom_channel: Mapping[str, Any] | None = None,
    primary_goal_actions: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Resolve a built-in or custom channel spec and validate its action ladder and dimensions."""
    if not isinstance(channel_id, str) or not channel_id.strip():
        raise SimulationError("channel must be a non-empty string.")
    key = channel_id.strip()

    if key == "custom":
        if not isinstance(custom_channel, Mapping):
            raise SimulationError("custom_channel object is required when channel is 'custom'.")
        raw_actions = custom_channel.get("actions")
        if not isinstance(raw_actions, list) or len(raw_actions) < 2:
            raise SimulationError("custom_channel.actions must contain at least 2 ordered actions.")
        seen_ids: set[str] = set()
        actions: list[dict[str, str]] = []
        default_goals: list[str] = []
        for idx, item in enumerate(raw_actions):
            if not isinstance(item, Mapping):
                raise SimulationError(f"custom_channel.actions[{idx}] must be an object.")
            aid = str(item.get("id", "")).strip()
            alabel = str(item.get("label", "")).strip()
            polarity = str(item.get("polarity", "")).strip()
            if not aid or not alabel:
                raise SimulationError(f"custom_channel.actions[{idx}] requires non-empty id and label.")
            if aid in seen_ids:
                raise SimulationError(f"Duplicate action id '{aid}' in custom_channel.actions.")
            if polarity not in VALID_POLARITIES:
                raise SimulationError(
                    f"Invalid polarity '{polarity}' for action '{aid}'. Allowed: {sorted(VALID_POLARITIES)}."
                )
            seen_ids.add(aid)
            actions.append({"id": aid, "label": alabel, "polarity": polarity})
            if polarity == "primary_goal":
                default_goals.append(aid)

        raw_dims = custom_channel.get("dimensions")
        if raw_dims is None:
            dimensions = [dict(d) for d in DEFAULT_CUSTOM_DIMENSIONS]
        else:
            if not isinstance(raw_dims, list) or not (1 <= len(raw_dims) <= 8):
                raise SimulationError("custom_channel.dimensions must contain 1 to 8 items when provided.")
            dimensions = []
            seen_dims: set[str] = set()
            for idx, item in enumerate(raw_dims):
                if not isinstance(item, Mapping):
                    raise SimulationError(f"custom_channel.dimensions[{idx}] must be an object.")
                did = str(item.get("id", "")).strip()
                dlabel = str(item.get("label", "")).strip()
                if not did or not dlabel:
                    raise SimulationError(f"custom_channel.dimensions[{idx}] requires id and label.")
                if did in seen_dims:
                    raise SimulationError(f"Duplicate dimension id '{did}' in custom_channel.dimensions.")
                seen_dims.add(did)
                dimensions.append(
                    {
                        "id": did,
                        "label": dlabel,
                        "low_anchor": str(item.get("low_anchor", "Weak")).strip() or "Weak",
                        "high_anchor": str(item.get("high_anchor", "Strong")).strip() or "Strong",
                    }
                )

        spec = {
            "channel_id": "custom",
            "label": str(custom_channel.get("label", "Custom Channel")).strip() or "Custom Channel",
            "artifact_type": str(custom_channel.get("artifact_type", "simulated_reaction")).strip() or "simulated_reaction",
            "artifact_label": str(custom_channel.get("artifact_label", "Simulated Reaction")).strip() or "Simulated Reaction",
            "supports_public_ripple": bool(custom_channel.get("supports_public_ripple", False)),
            "actions": actions,
            "default_primary_goals": default_goals,
            "dimensions": dimensions,
        }
    else:
        if key not in CHANNEL_CATALOG:
            raise SimulationError(
                f"Unsupported channel '{key}'. Supported: {sorted(CHANNEL_CATALOG.keys()) + ['custom']}."
            )
        base = CHANNEL_CATALOG[key]
        spec = {
            "channel_id": base["channel_id"],
            "label": base["label"],
            "artifact_type": base["artifact_type"],
            "artifact_label": base["artifact_label"],
            "supports_public_ripple": bool(base["supports_public_ripple"]),
            "actions": [dict(a) for a in base["actions"]],
            "default_primary_goals": list(base["default_primary_goals"]),
            "dimensions": [dict(d) for d in base["dimensions"]],
        }

    valid_action_ids = {a["id"] for a in spec["actions"]}
    if primary_goal_actions is not None:
        if not isinstance(primary_goal_actions, Sequence) or isinstance(primary_goal_actions, str) or len(primary_goal_actions) == 0:
            raise SimulationError("primary_goal_actions must be a non-empty list of action IDs when provided.")
        goals = [str(a).strip() for a in primary_goal_actions]
        unknown = [a for a in goals if a not in valid_action_ids]
        if unknown:
            raise SimulationError(f"Unknown primary_goal_actions for channel '{key}': {unknown}.")
    else:
        goals = list(spec["default_primary_goals"])
    if not goals:
        raise SimulationError(
            f"Channel '{key}' must have at least one primary_goal action or explicit primary_goal_actions."
        )

    # Sync action polarity so primary_goal_actions matches the resolved primary goals
    goal_set = set(goals)
    for action in spec["actions"]:
        if action["id"] in goal_set:
            action["polarity"] = "primary_goal"
        elif action["polarity"] == "primary_goal":
            action["polarity"] = "positive"

    spec["primary_goal_actions"] = goals
    return spec


def _normalize_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        v = value.strip()
        return [v] if v else []
    if isinstance(value, Sequence):
        return [str(x).strip() for x in value if str(x).strip()]
    return []


def image_media_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def saliency_config(variant: Mapping[str, Any], channel_id: str) -> dict[str, Any]:
    condition = variant.get("saliency_condition", 2 if channel_id == "social_and_pr" else 3)
    if type(condition) is not int or condition not in SALIENCY_CONDITIONS:
        raise SimulationError("saliency_condition must be an integer from 0 to 3.")
    target = variant.get("intended_attention_target")
    if target is not None and (not isinstance(target, str) or not target.strip()):
        raise SimulationError("intended_attention_target must be a nonempty string when supplied.")
    return {
        "condition": condition,
        "condition_label": SALIENCY_CONDITIONS[condition],
        "intended_attention_target": target.strip() if target is not None else None,
    }


def saliency_assets(plan: Mapping[str, Any]):
    """Yield each planned visual in exposure order with its frozen attention metadata."""
    for variant in plan["variants"]:
        assets = variant.get("assets", [])
        if assets:
            config = saliency_config(variant, plan["channel"]["channel_id"])
            for position, asset in enumerate(assets, start=1):
                yield variant["variant_id"], position, asset, config


def read_saliency_png(path: Path) -> tuple[bytes, tuple[int, int]]:
    """Enforce SUM's PNG header checks and reject incomplete or damaged chunk data."""
    with path.open("rb") as stream:
        data = stream.read(MAX_ASSET_EMBED_BYTES + 1)
    if len(data) > MAX_ASSET_EMBED_BYTES:
        raise SimulationError(f"Saliency image exceeds the 5 MB limit: {path}")
    if (
        len(data) >= 33 and image_media_type(data) == "image/png"
        and data[8:16] == b"\x00\x00\x00\x0dIHDR"
    ):
        width, height = struct.unpack_from(">II", data, 16)
        offset = 8
        has_image_data = False
        while width > 0 and height > 0 and offset + 12 <= len(data):
            length, kind = struct.unpack_from(">I4s", data, offset)
            end = offset + 8 + length
            if end + 4 > len(data) or zlib.crc32(data[offset + 4:end]) != struct.unpack_from(">I", data, end)[0]:
                break
            offset = end + 4
            if kind == b"IDAT" and length:
                has_image_data = True
            if kind == b"IEND":
                if has_image_data and length == 0 and offset == len(data):
                    return data, (width, height)
                break
    raise SimulationError(f"Invalid PNG for saliency: {path}")


def read_saliency_original(path: Path, asset: Mapping[str, Any]) -> tuple[bytes, tuple[int, int], str]:
    data, dimensions = read_saliency_png(path)
    digest = sha256_bytes(data)
    if (
        asset.get("media_sha256", asset.get("content_hash")) != digest
        or asset.get("content_hash", digest) != digest
    ):
        raise SimulationError(f"original_sha256 does not match the frozen plan for {path}")
    return data, dimensions, digest


def _saliency_timestamp(value: Any, field: str) -> datetime:
    try:
        stamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        if stamp.utcoffset() is not None:
            return stamp
    except (ValueError, TypeError, AttributeError):
        pass
    raise SimulationError(f"{field} must be a timezone-aware ISO 8601 timestamp.")


def validate_saliency_timing(
    generated_at: str, plan: Mapping[str, Any], responses: Sequence[Mapping[str, Any]]
) -> None:
    generated = _saliency_timestamp(generated_at, "generated_after_reactions_utc")
    if "created_at" in plan and generated <= _saliency_timestamp(plan["created_at"], "plan.created_at"):
        raise SimulationError("Saliency must be indexed after the plan was created.")
    for response in responses:
        if not {"collected_at", "completed_at"}.intersection(response):
            raise SimulationError("Each response requires a collected_at or completed_at timestamp.")
        records = [response]
        if isinstance(response.get("evaluations"), list):
            records.extend(row for row in response["evaluations"] if isinstance(row, Mapping))
        for record in records:
            for field in ("collected_at", "completed_at"):
                if field in record and generated <= _saliency_timestamp(record[field], field):
                    raise SimulationError("generated_after_reactions_utc must be later than every reaction timestamp.")


def _positive_weight(value: Any) -> float:
    try:
        weight = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SimulationError(f"Panel weight must be a finite number greater than zero (got {value!r}).") from exc
    if isinstance(value, bool) or not math.isfinite(weight) or weight <= 0:
        raise SimulationError(f"Panel weight must be a finite number greater than zero (got {value!r}).")
    return weight


def _extract_from_saved_panel(
    panel_data: Mapping[str, Any],
    composition_data: Mapping[str, Any] | None,
    source_type: str,
    panel_bytes: bytes,
) -> dict[str, Any]:
    """Normalize saved-audience-panel-v2 or saved-audience-panel-v3 into Content Simulator's panel model."""
    if not isinstance(panel_data, Mapping):
        raise SimulationError("Saved panel JSON must be a JSON object.")
    governance = panel_data.get("governance", {})
    if not isinstance(governance, Mapping):
        raise SimulationError("Saved panel governance must be an object.")
    privacy = governance.get("privacy_confirmation", {})
    if not isinstance(privacy, Mapping):
        raise SimulationError("Saved panel privacy confirmation must be an object.")
    if privacy.get("confirmed") is not True:
        raise SimulationError("Saved panel lacks privacy confirmation. Set governance.privacy_confirmation.confirmed to true only after privacy review.")

    panel_id = str(panel_data.get("panel_id", "saved-panel")).strip() or "saved-panel"
    panel_name = str(panel_data.get("panel_name", panel_id)).strip() or panel_id
    panel_version = str(panel_data.get("version", "1.0.0")).strip() or "1.0.0"

    raw_segments = panel_data.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        raise SimulationError("Saved panel JSON must contain a non-empty 'segments' list.")

    segments_by_id: dict[str, dict[str, Any]] = {}
    segments: list[dict[str, Any]] = []
    for seg in raw_segments:
        if not isinstance(seg, Mapping) or not seg.get("segment_id"):
            raise SimulationError("Each segment in saved panel must be an object with 'segment_id'.")
        sid = str(seg["segment_id"]).strip()
        weight = _positive_weight(seg.get("study_weight", seg.get("weight", 1.0)))
        entry = {
            "segment_id": sid,
            "name": str(seg.get("name", sid)).strip() or sid,
            "weight": max(weight, 0.0001),
            "description": str(seg.get("description", "")).strip(),
            "primary_needs": _normalize_str_list(seg.get("primary_needs")),
            "primary_objections": _normalize_str_list(seg.get("primary_objections")),
        }
        segments_by_id[sid] = entry
        segments.append(entry)

    archetypes_by_id: dict[str, Mapping[str, Any]] = {}
    for arch in panel_data.get("persona_archetypes") or []:
        if isinstance(arch, Mapping) and arch.get("persona_archetype_id"):
            archetypes_by_id[str(arch["persona_archetype_id"]).strip()] = arch

    strata_by_id: dict[str, Mapping[str, Any]] = {}
    for stratum in panel_data.get("context_strata") or []:
        if isinstance(stratum, Mapping) and stratum.get("context_stratum_id"):
            strata_by_id[str(stratum["context_stratum_id"]).strip()] = stratum

    # Optional v3 composition plan weights
    comp_weights: dict[str, float] = {}
    if isinstance(composition_data, Mapping):
        for prof in composition_data.get("profiles") or []:
            if isinstance(prof, Mapping) and prof.get("profile_id"):
                eff = prof.get("effective_profile_allocation")
                if isinstance(eff, (int, float)) and eff > 0:
                    comp_weights[str(prof["profile_id"]).strip()] = float(eff)

    raw_profiles = panel_data.get("grounded_context_profiles")
    profiles: list[dict[str, Any]] = []

    if isinstance(raw_profiles, list) and raw_profiles:
        # Count profiles per (segment_id, context_stratum_id) for fallback weight splitting
        pair_counts: dict[tuple[str, str], int] = {}
        for gp in raw_profiles:
            if not isinstance(gp, Mapping):
                continue
            sid = str(gp.get("segment_id", "")).strip()
            stid = str(gp.get("context_stratum_id", "")).strip()
            pair_counts[(sid, stid)] = pair_counts.get((sid, stid), 0) + 1

        for idx, gp in enumerate(raw_profiles):
            if not isinstance(gp, Mapping):
                raise SimulationError(f"grounded_context_profiles[{idx}] must be an object.")
            gid = str(gp.get("grounded_profile_id", f"profile-{idx + 1}")).strip()
            sid = str(gp.get("segment_id", segments[0]["segment_id"])).strip()
            if sid not in segments_by_id:
                raise SimulationError(f"Saved panel has unknown segment_id {sid!r}.")
            seg = segments_by_id[sid]
            arch_id = str(gp.get("persona_archetype_id", "")).strip()
            arch = archetypes_by_id.get(arch_id, {})
            stid = str(gp.get("context_stratum_id", "")).strip()
            stratum = strata_by_id.get(stid, {})
            snap = gp.get("profile_snapshot") if isinstance(gp.get("profile_snapshot"), Mapping) else {}

            display_name = str(
                gp.get("display_name")
                or arch.get("display_name")
                or gid.replace("-", " ").replace("_", " ").title()
            ).strip()

            if gid in comp_weights:
                raw_weight = comp_weights[gid]
            else:
                seg_w = seg["weight"]
                strat_w = _positive_weight(stratum.get("planned_weight", 1.0))
                denom = max(pair_counts.get((sid, stid), 1), 1)
                raw_weight = max((seg_w * strat_w) / denom, 0.0001)

            context_attrs: dict[str, str] = {}
            for prov in gp.get("context_attribute_provenance") or []:
                if isinstance(prov, Mapping) and prov.get("attribute"):
                    context_attrs[str(prov["attribute"])] = str(prov.get("value", ""))

            profiles.append(
                {
                    "grounded_profile_id": gid,
                    "segment_id": seg["segment_id"],
                    "segment_name": seg["name"],
                    "persona_archetype_id": arch_id or gid,
                    "context_stratum_id": stid or "default",
                    "display_name": display_name,
                    "role_context": str(snap.get("role_context") or arch.get("role_context") or seg["description"] or display_name).strip(),
                    "decision_context": str(snap.get("decision_context") or arch.get("decision_context") or "").strip(),
                    "motivations": _normalize_str_list(snap.get("motivations") or arch.get("motivations") or seg["primary_needs"]),
                    "anxieties": _normalize_str_list(snap.get("anxieties") or arch.get("anxieties") or seg["primary_objections"]),
                    "objections": _normalize_str_list(arch.get("objections") or seg["primary_objections"]),
                    "proof_needs": _normalize_str_list(snap.get("proof_needs") or arch.get("proof_needs")),
                    "context_attributes": context_attrs,
                    "weight": raw_weight,
                    **profile_reaction_fields(arch, gp, snap),
                }
            )
    elif archetypes_by_id:
        for arch_id, arch in archetypes_by_id.items():
            sid = str(arch.get("segment_id", segments[0]["segment_id"])).strip()
            if sid not in segments_by_id:
                raise SimulationError(f"Saved panel has unknown segment_id {sid!r}.")
            seg = segments_by_id[sid]
            profiles.append(
                {
                    "grounded_profile_id": arch_id,
                    "segment_id": seg["segment_id"],
                    "segment_name": seg["name"],
                    "persona_archetype_id": arch_id,
                    "context_stratum_id": "default",
                    "display_name": str(arch.get("display_name", arch_id)).strip(),
                    "role_context": str(arch.get("role_context") or seg["description"]).strip(),
                    "decision_context": str(arch.get("decision_context") or "").strip(),
                    "motivations": _normalize_str_list(arch.get("motivations") or seg["primary_needs"]),
                    "anxieties": _normalize_str_list(arch.get("anxieties") or seg["primary_objections"]),
                    "objections": _normalize_str_list(arch.get("objections") or seg["primary_objections"]),
                    "proof_needs": _normalize_str_list(arch.get("proof_needs")),
                    "context_attributes": {},
                    "weight": seg["weight"],
                    **profile_reaction_fields(arch),
                }
            )
    else:
        for seg in segments:
            profiles.append(
                {
                    "grounded_profile_id": f"{seg['segment_id']}-profile",
                    "segment_id": seg["segment_id"],
                    "segment_name": seg["name"],
                    "persona_archetype_id": f"{seg['segment_id']}-archetype",
                    "context_stratum_id": "default",
                    "display_name": seg["name"],
                    "role_context": seg["description"] or seg["name"],
                    "decision_context": "",
                    "motivations": seg["primary_needs"],
                    "anxieties": seg["primary_objections"],
                    "objections": seg["primary_objections"],
                    "proof_needs": [],
                    "context_attributes": {},
                    "weight": seg["weight"],
                }
            )

    _normalize_weights(profiles)
    _normalize_weights(segments)

    return {
        "source_type": source_type,
        "panel_id": panel_id,
        "panel_name": panel_name,
        "panel_version": panel_version,
        "panel_sha256": sha256_bytes(panel_bytes),
        "segments": segments,
        "profiles": profiles,
    }


def _normalize_weights(items: list[dict[str, Any]]) -> None:
    total = sum(max(float(item.get("weight", 1.0)), 0.0001) for item in items)
    if total <= 0:
        equal = 1.0 / len(items)
        for item in items:
            item["weight"] = round(equal, 6)
        return
    for item in items:
        item["weight"] = round(max(float(item.get("weight", 1.0)), 0.0001) / total, 6)


def load_panel_source(panel_source: Mapping[str, Any], base_dir: Path | None = None) -> dict[str, Any]:
    """Load saved panel JSON, saved panel ZIP (v2 or v3), or inline audience specification."""
    if not isinstance(panel_source, Mapping):
        raise SimulationError("panel_source must be an object.")
    source_type = str(panel_source.get("type", "")).strip()
    if source_type not in {"saved_panel_json", "saved_panel_zip", "inline"}:
        raise SimulationError(
            f"Unsupported panel_source.type '{source_type}'. Expected 'saved_panel_json', 'saved_panel_zip', or 'inline'."
        )

    if source_type in {"saved_panel_json", "saved_panel_zip"}:
        raw_path = str(panel_source.get("path", "")).strip()
        if not raw_path:
            raise SimulationError(f"panel_source.path is required for type '{source_type}'.")
        path = Path(raw_path)
        if not path.is_absolute() and base_dir is not None:
            candidate = base_dir / path
            if candidate.exists():
                path = candidate
        if not path.exists():
            raise SimulationError(f"Panel file not found: {path}")

        if source_type == "saved_panel_json":
            panel_bytes = path.read_bytes()
            panel_data = read_json(path)
            if not isinstance(panel_data, Mapping):
                raise SimulationError("Saved panel JSON must be a JSON object.")
            return _extract_from_saved_panel(panel_data, None, "saved_panel_json", panel_bytes)

        # saved_panel_zip (v2 or v3)
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                panel_member = None
                for candidate_name in ("saved-audience-panel.json", "saved-audience-panel-v3.json"):
                    if candidate_name in names:
                        panel_member = candidate_name
                        break
                if panel_member is None:
                    # Also check nested paths ending with saved-audience-panel*.json
                    for name in names:
                        if name.endswith("saved-audience-panel.json") or name.endswith("saved-audience-panel-v3.json"):
                            panel_member = name
                            break
                if panel_member is None:
                    raise SimulationError(
                        f"ZIP archive {path} does not contain saved-audience-panel.json or saved-audience-panel-v3.json."
                    )
                panel_bytes = zf.read(panel_member)
                panel_data = json.loads(panel_bytes.decode("utf-8"))

                composition_data = None
                for comp_name in ("panel-composition-plan.json",):
                    if comp_name in names:
                        composition_data = json.loads(zf.read(comp_name).decode("utf-8"))
                        break
                    for name in names:
                        if name.endswith("/panel-composition-plan.json"):
                            composition_data = json.loads(zf.read(name).decode("utf-8"))
                            break
        except zipfile.BadZipFile as exc:
            raise SimulationError(f"Invalid ZIP archive: {path}") from exc
        except json.JSONDecodeError as exc:
            raise SimulationError(f"Invalid JSON inside panel ZIP {path}: {exc}") from exc

        return _extract_from_saved_panel(panel_data, composition_data, "saved_panel_zip", path.read_bytes())

    # Inline audience spec
    panel_name = str(panel_source.get("panel_name", "Inline Audience Panel")).strip() or "Inline Audience Panel"
    panel_id = str(panel_source.get("panel_id", "inline-audience")).strip() or "inline-audience"
    description = str(panel_source.get("description", "")).strip()
    raw_segments = panel_source.get("segments")
    raw_profiles = panel_source.get("profiles")

    segments: list[dict[str, Any]] = []
    profiles: list[dict[str, Any]] = []

    if isinstance(raw_segments, list) and raw_segments:
        for s_idx, seg in enumerate(raw_segments):
            if not isinstance(seg, Mapping):
                raise SimulationError(f"inline panel_source.segments[{s_idx}] must be an object.")
            sid = str(seg.get("segment_id", f"segment-{s_idx + 1}")).strip()
            sname = str(seg.get("name", sid)).strip() or sid
            sweight = _positive_weight(seg.get("weight", 1.0))
            sdesc = str(seg.get("description", description)).strip()
            segments.append(
                {
                    "segment_id": sid,
                    "name": sname,
                    "weight": sweight,
                    "description": sdesc,
                    "primary_needs": _normalize_str_list(seg.get("primary_needs")),
                    "primary_objections": _normalize_str_list(seg.get("primary_objections")),
                }
            )
            seg_profiles = seg.get("profiles")
            if isinstance(seg_profiles, list) and seg_profiles:
                for p_idx, prof in enumerate(seg_profiles):
                    if not isinstance(prof, Mapping):
                        raise SimulationError(f"Segment '{sid}' profile {p_idx} must be an object.")
                    pid = str(prof.get("profile_id") or prof.get("grounded_profile_id") or f"{sid}-profile-{p_idx + 1}").strip()
                    pweight = _positive_weight(prof.get("weight", sweight / len(seg_profiles)))
                    profiles.append(
                        {
                            "grounded_profile_id": pid,
                            "segment_id": sid,
                            "segment_name": sname,
                            "persona_archetype_id": pid,
                            "context_stratum_id": "inline",
                            "display_name": str(prof.get("display_name", pid)).strip(),
                            "role_context": str(prof.get("role_context", sdesc or sname)).strip(),
                            "decision_context": str(prof.get("decision_context", "")).strip(),
                            "motivations": _normalize_str_list(prof.get("motivations") or seg.get("primary_needs")),
                            "anxieties": _normalize_str_list(prof.get("anxieties") or seg.get("primary_objections")),
                            "objections": _normalize_str_list(prof.get("objections") or seg.get("primary_objections")),
                            "proof_needs": _normalize_str_list(prof.get("proof_needs")),
                            "context_attributes": dict(prof.get("context_attributes") or {}),
                            "weight": pweight,
                            **profile_reaction_fields(prof),
                        }
                    )
            else:
                profiles.append(
                    {
                        "grounded_profile_id": f"{sid}-core",
                        "segment_id": sid,
                        "segment_name": sname,
                        "persona_archetype_id": f"{sid}-core",
                        "context_stratum_id": "inline",
                        "display_name": sname,
                        "role_context": sdesc or sname,
                        "decision_context": str(seg.get("decision_context", "")).strip(),
                        "motivations": _normalize_str_list(seg.get("primary_needs")),
                        "anxieties": _normalize_str_list(seg.get("primary_objections")),
                        "objections": _normalize_str_list(seg.get("primary_objections")),
                        "proof_needs": _normalize_str_list(seg.get("proof_needs")),
                        "context_attributes": {},
                        "weight": sweight,
                        **profile_reaction_fields(seg),
                    }
                )
    elif isinstance(raw_profiles, list) and raw_profiles:
        seg_map: dict[str, dict[str, Any]] = {}
        for p_idx, prof in enumerate(raw_profiles):
            if not isinstance(prof, Mapping):
                raise SimulationError(f"inline panel_source.profiles[{p_idx}] must be an object.")
            sid = str(prof.get("segment_id", "primary-audience")).strip() or "primary-audience"
            sname = str(prof.get("segment_name", sid.replace("-", " ").title())).strip()
            if sid not in seg_map:
                seg_map[sid] = {
                    "segment_id": sid,
                    "name": sname,
                    "weight": 0.0,
                    "description": description,
                    "primary_needs": [],
                    "primary_objections": [],
                }
            pweight = _positive_weight(prof.get("weight", 1.0))
            seg_map[sid]["weight"] += pweight
            pid = str(prof.get("profile_id") or prof.get("grounded_profile_id") or f"profile-{p_idx + 1}").strip()
            profiles.append(
                {
                    "grounded_profile_id": pid,
                    "segment_id": sid,
                    "segment_name": sname,
                    "persona_archetype_id": pid,
                    "context_stratum_id": "inline",
                    "display_name": str(prof.get("display_name", pid)).strip(),
                    "role_context": str(prof.get("role_context", description or sname)).strip(),
                    "decision_context": str(prof.get("decision_context", "")).strip(),
                    "motivations": _normalize_str_list(prof.get("motivations")),
                    "anxieties": _normalize_str_list(prof.get("anxieties")),
                    "objections": _normalize_str_list(prof.get("objections")),
                    "proof_needs": _normalize_str_list(prof.get("proof_needs")),
                    "context_attributes": dict(prof.get("context_attributes") or {}),
                    "weight": pweight,
                    **profile_reaction_fields(prof),
                }
            )
        segments = list(seg_map.values())
    else:
        if not description:
            raise SimulationError("Inline panel_source requires 'description', 'segments', or 'profiles'.")
        segments = [
            {
                "segment_id": "target-audience",
                "name": panel_name,
                "weight": 1.0,
                "description": description,
                "primary_needs": [],
                "primary_objections": [],
            }
        ]
        profiles = [
            {
                "grounded_profile_id": "target-audience-core",
                "segment_id": "target-audience",
                "segment_name": panel_name,
                "persona_archetype_id": "target-audience-core",
                "context_stratum_id": "inline",
                "display_name": panel_name,
                "role_context": description,
                "decision_context": "Evaluating whether this content merits taking action.",
                "motivations": [],
                "anxieties": [],
                "objections": [],
                "proof_needs": [],
                "context_attributes": {},
                "weight": 1.0,
                **profile_reaction_fields(panel_source),
            }
        ]

    _normalize_weights(profiles)
    _normalize_weights(segments)

    return {
        "source_type": "inline",
        "panel_id": panel_id,
        "panel_name": panel_name,
        "panel_version": "inline-v1",
        "panel_sha256": sha256_json(panel_source),
        "segments": segments,
        "profiles": profiles,
    }


def resolve_panel_size(preset: str, custom_size: int | None, profile_count: int) -> int:
    """Resolve panel_size from preset ('pulse', 'quick', 'standard', 'large', 'custom')."""
    if preset not in VALID_PRESETS:
        raise SimulationError(f"Unsupported panel_preset '{preset}'. Allowed: {sorted(VALID_PRESETS)}.")
    if profile_count < 1:
        raise SimulationError("Audience panel must contain at least 1 grounded profile.")

    if preset == "pulse":
        return profile_count
    if preset == "custom":
        if not isinstance(custom_size, int) or isinstance(custom_size, bool) or custom_size < 1:
            raise SimulationError("panel_size must be a positive integer when panel_preset is 'custom'.")
        return custom_size

    # If custom_size is explicitly provided alongside quick/standard/large, honor it if valid
    if custom_size is not None:
        if not isinstance(custom_size, int) or isinstance(custom_size, bool) or custom_size < 1:
            raise SimulationError("panel_size must be a positive integer when provided.")
        return custom_size

    return max(PRESET_DEFAULT_SIZES[preset], profile_count)


def allocate_profile_slots(profiles: Sequence[Mapping[str, Any]], total_slots: int) -> list[int]:
    """Deterministic Hamilton largest-remainder allocation across grounded profiles.

    Guarantees at least 1 slot per profile whenever total_slots >= len(profiles).
    """
    n = len(profiles)
    if total_slots < 1:
        raise SimulationError("total_slots must be at least 1.")
    weights = [max(float(p.get("weight", 1.0)), 0.0001) for p in profiles]
    total_weight = sum(weights)
    norm = [w / total_weight for w in weights]

    if total_slots >= n:
        counts = [1] * n
        remaining = total_slots - n
        if remaining == 0:
            return counts
        # Target total counts using largest remainder on full total_slots, clamped >= 1
        ideals = [w * total_slots for w in norm]
        floors = [max(1, int(math.floor(x))) for x in ideals]
        diff = total_slots - sum(floors)
        if diff > 0:
            remainders = sorted(
                range(n),
                key=lambda i: (-(ideals[i] - floors[i]), -norm[i], i),
            )
            for idx in remainders[:diff]:
                floors[idx] += 1
        elif diff < 0:
            # Trim excess slots from profiles with >1 slots and smallest fractional remainder
            while diff < 0:
                candidates = [i for i in range(n) if floors[i] > 1]
                candidates.sort(key=lambda i: ((ideals[i] - floors[i]), norm[i], -i))
                floors[candidates[0]] -= 1
                diff += 1
        return floors

    # Fewer slots than profiles: assign 1 to the highest-weighted profiles
    order = sorted(range(n), key=lambda i: (-norm[i], i))
    counts = [0] * n
    for idx in order[:total_slots]:
        counts[idx] = 1
    return counts


def build_situational_modifiers(profile_index: int, replicate_index: int, seed: int) -> dict[str, str]:
    """Deterministic stratified situational modifiers so large panels yield rich, non-repetitive variance."""
    modifiers: dict[str, str] = {}
    for axis_idx, (axis_name, options) in enumerate(SITUATIONAL_MODIFIER_AXES):
        # Coprime stride across replicate_index, profile_index, axis_idx, and seed
        pos = (replicate_index + (profile_index * (axis_idx + 1)) + (axis_idx * 5) + seed) % len(options)
        modifiers[axis_name] = options[pos]
    return modifiers


def wilson_interval_95(successes: int, total: int) -> tuple[float, float]:
    """Deterministic 95% Wilson score interval for directional simulation spread."""
    if total <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))
