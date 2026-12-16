"""Shared contracts for planning, moderating, and reading a bounded session."""

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

# Use the same saved-panel reader, governance checks, and JSON I/O as Ask the Panel.
SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / "ask-the-panel" / "scripts"))
from panel_io import array, by_id, mapping, read_json, string, write_json, write_text
from plan_roundtable import fingerprint, load_saved_panel, saved_roster

STANCES = ("critical", "mixed", "supportive")
DISSONANCE = ("none", "mild", "strong")
DISPOSITIONS = ("calibrated_skeptic", "measured_contributor", "quiet_observer", "dominant_driver")
MODES = ("focus_group", "moderated_interview")
PLAN_VERSION = "focus-group-plan-v1"
BASELINE_VERSION = "focus-group-baselines-v1"
SUMMARY_VERSION = "focus-group-summary-v1"
WORDS = re.compile(r"[^\W_]+(?:[’'-][^\W_]+)*", re.UNICODE)
SENTENCES = re.compile(r"""[.!?]+["”’')\]]*(?=\s|$)""")


def choice(value, options, field):
    if value not in options:
        raise ValueError(f"{field} must be one of {', '.join(options)}")
    return value


def integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be an integer from {low} to {high}")
    return value


def words(value):
    return WORDS.findall(value.casefold())


def stance_split_count(turns):
    return sum(row["stance_now"] is not None and row["stance_now"] != row["private_stance_now"]
               for row in turns)


def sentences(value):
    # Preserve periods inside decimals and common titles/initialisms.
    prose = re.sub(r"\b(?:Mr|Mrs|Ms|Dr|St|vs|etc)\.", lambda m: m[0][:-1], value)
    prose = re.sub(r"\b(?:[A-Z]\.){2,}", lambda m: m[0].replace(".", ""), prose)
    return [part.strip() for part in SENTENCES.split(prose) if part.strip()]


def speech(value, low, high, max_words, field, min_words=1):
    value = string(value, field)
    if not low <= len(sentences(value)) <= high or not min_words <= len(words(value)) <= max_words:
        raise ValueError(f"{field} needs {low}–{high} sentences and {min_words}–{max_words} words")
    return value


def normalized_timestamp(value):
    value = string(value, "timestamp")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamp needs a time zone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def optional_timestamp(row):
    return {"timestamp": normalized_timestamp(row["timestamp"])} if "timestamp" in row else {}


def normalize_baselines(plan, rows):
    participants = [participant["participant_id"] for participant in plan["participants"]]
    indexed = by_id(rows, "participant_id", "baselines")
    if set(indexed) != set(participants):
        raise ValueError("Round 0 requires exactly one independent baseline per planned participant")
    return [{
        "participant_id": identifier,
        "stance": choice(indexed[identifier].get("stance"), STANCES, "baseline stance"),
        "confidence": integer(indexed[identifier].get("confidence"), 0, 100, "baseline confidence"),
        "top_objection": string(indexed[identifier].get("top_objection"), "top_objection"),
        "private_baseline_note": string(indexed[identifier].get("private_baseline_note"), "private_baseline_note"),
        **optional_timestamp(indexed[identifier]),
    } for identifier in participants]


def make_baseline_lock(plan, rows):
    baselines = normalize_baselines(plan, rows)
    return {
        "schema_version": BASELINE_VERSION,
        "plan_sha256": fingerprint(plan),
        "baselines_sha256": fingerprint(baselines),
        "baselines": baselines,
    }


def unlocked_baselines(plan, lock):
    lock = mapping(lock, "baseline lock")
    if lock != make_baseline_lock(plan, lock.get("baselines")):
        raise ValueError("Round 0 lock does not match its baseline rows and plan")
    return lock["baselines"]


def moderator_probe(value):
    moderator = speech(value, 1, 2, 55, "moderator probe")
    if re.search(r"\b(?:reach|agree on|come to|arrive at)\s+(?:a\s+)?consensus\b", moderator, re.I):
        raise ValueError("moderator probes cannot ask for consensus")
    return moderator


def normalized_response(row, prior, prior_same_topic, stimulus):
    speak = choice(row.get("willingness_to_speak"), ("speak", "pass"), "willingness_to_speak")
    utterance = row.get("public_utterance")
    stance = row.get("stance_now")
    target = row.get("responding_to")
    interaction = row.get("interaction")
    evidence = row.get("evidence")
    social_pressure = row.get("social_pressure")
    if social_pressure is not None:
        string(social_pressure, "social_pressure")
    private_stance = choice(row.get("private_stance_now"), STANCES, "private_stance_now")
    dissonance = choice(row.get("dissonance"), DISSONANCE, "dissonance")
    if speak == "speak":
        utterance = speech(utterance, 2, 4, 85, "public_utterance", min_words=35)
        choice(stance, STANCES, "stance_now")
        if stance != private_stance and dissonance == "none":
            raise ValueError("a public/private stance mismatch needs mild or strong dissonance")
    elif any(value is not None for value in (utterance, stance, target, interaction, evidence)):
        raise ValueError("a pass has no public words, stance, reply target, interaction, or evidence")
    if target is not None:
        identifier = string(target, "responding_to")
        target = prior_same_topic.get(identifier, target)
        if target == row["participant_id"] or target not in prior_same_topic.values():
            raise ValueError("responding_to must reference another participant who already spoke on this topic")
        choice(interaction, ("challenge", "build_on"), "interaction")
    elif interaction is not None:
        raise ValueError("interaction requires a peer reply target")
    if evidence is not None:
        evidence = mapping(evidence, "evidence")
        source = string(evidence.get("source_turn_id"), "evidence source")
        quote = string(evidence.get("quote"), "evidence quote")
        reasoning = string(evidence.get("reasoning"), "evidence reasoning")
        if source == "stimulus":
            source_text = stimulus
        else:
            source_row = prior.get(source)
            if source_row is None or source_row.get("participant_id") == row["participant_id"]:
                raise ValueError("evidence must reference an earlier moderator or peer turn, or the stimulus")
            source_text = source_row["text"]
        if len(words(quote)) < 3 or len(words(reasoning)) < 6 or quote not in source_text:
            raise ValueError("evidence needs a verbatim source phrase and a concrete explanation")
        evidence = {"source_turn_id": source, "quote": quote, "reasoning": reasoning}
    return {
        "private_thought": string(row.get("private_thought"), "private_thought"),
        "dissonance": dissonance,
        "willingness_to_speak": speak,
        "public_utterance": utterance,
        "responding_to": target,
        "interaction": interaction,
        "stance_now": stance,
        "private_stance_now": private_stance,
        "evidence": evidence,
        "social_pressure": social_pressure,
    }


def validate_rounds(plan, rounds, *, baselines=None, complete=False):
    """Validate an ordered discussion or an in-progress prefix."""
    topics = plan["discussion_guide"]
    ids = {person["participant_id"] for person in plan["participants"]}
    budget = plan["max_rounds_per_topic"]
    rounds = array(rounds, "rounds")
    if len(rounds) > len(topics) * budget:
        raise ValueError("discussion exceeds the round budget")
    result, public, spoken_here = [], {}, {}
    topic_index, last_round = 0, 0
    for index, item in enumerate(rounds):
        item = mapping(item, "round")
        topic_id = item.get("topic_id")
        round_number = integer(item.get("round"), 1, budget, "round")
        if result and topic_id != topics[topic_index]["topic_id"]:
            topic_index += 1
            last_round = 0
            spoken_here = {}
        if topic_index >= len(topics) or topic_id != topics[topic_index]["topic_id"] or round_number != last_round + 1:
            raise ValueError("rounds must follow guide order, starting at round 1 per topic")
        last_round = round_number
        lead = round_number == 1
        moderator = moderator_probe(item.get("moderator"))
        turns = by_id(item.get("turns"), "participant_id", "turns")
        if set(turns) - ids:
            raise ValueError("round contains a participant outside the roster")
        closed = complete or index < len(rounds) - 1
        if closed and (not turns or (lead and set(turns) != ids)):
            raise ValueError("invite everyone in the first round and at least one participant in follow-ups")
        if lead and turns and baselines is not None:
            guidance = next_turn_guidance(plan, baselines, result, topic_id=topic_id, round_number=round_number)
            if next(iter(turns)) != guidance["recommended_participant_id"]:
                raise ValueError("the first round of a topic must start with its planned opening voice")
        moderator_id = f"{topic_id}-r{round_number}-moderator"
        public[moderator_id] = {"text": moderator}
        entries = []
        for position, (identifier, row) in enumerate(turns.items(), 1):
            turn_id = f"{topic_id}-r{round_number}-t{position}"
            values = normalized_response(row, public, spoken_here, plan["stimulus"])
            entry = {"participant_id": identifier, "turn_id": turn_id, **values, **optional_timestamp(row)}
            entries.append(entry)
            if entry["public_utterance"]:
                public[turn_id] = {"text": entry["public_utterance"], "participant_id": identifier}
                spoken_here[turn_id] = identifier
        result.append({
            "topic_id": topic_id, "round": round_number, "moderator": moderator,
            "moderator_id": moderator_id, "turns": entries, **optional_timestamp(item),
        })
    if complete and (not result or topic_index != len(topics) - 1):
        raise ValueError("finish at least one round on every guide topic")
    return result


def floor_ledger(participants, rounds):
    turns, passes, word_counts = Counter(), Counter(), Counter()
    for round_ in rounds:
        for row in round_["turns"]:
            person = row["participant_id"]
            if row["willingness_to_speak"] == "speak":
                turns[person] += 1
                word_counts[person] += len(words(row["public_utterance"]))
            else:
                passes[person] += 1
    return {
        p["participant_id"]: {
            "spoken_turns": turns[p["participant_id"]], "passes": passes[p["participant_id"]],
            "words": word_counts[p["participant_id"]],
        }
        for p in participants
    }


def next_turn_guidance(plan, baselines, rounds, *, topic_id, round_number):
    """Recommend an eligible voice; private baseline information stays with the controller."""
    topics = [topic["topic_id"] for topic in plan["discussion_guide"]]
    if topic_id not in topics:
        raise ValueError("unknown guide topic")
    integer(round_number, 1, plan["max_rounds_per_topic"], "round")
    target = (topics.index(topic_id), round_number)
    if rounds:
        last = rounds[-1]
        position = (topics.index(last["topic_id"]), last["round"])
        following = {(position[0], position[1] + 1), (position[0] + 1, 1)}
        if target != position:
            if target not in following:
                raise ValueError("guidance is available only for the current or immediately following round")
            minimum = len(plan["participants"]) if last["round"] == 1 else 1
            if len(last["turns"]) < minimum:
                raise ValueError("record the remaining invitations before moving on")
    elif target != (0, 1):
        raise ValueError("start with the first guide topic and round 1")
    current = next((item for item in rounds if (item["topic_id"], item["round"]) ==
                    (topic_id, round_number)), None)
    ledger = floor_ledger(plan["participants"], rounds)
    invited = {row["participant_id"] for row in current["turns"]} if current else set()
    participants = {p["participant_id"]: p for p in plan["participants"]}
    stance = {row["participant_id"]: row["stance"] for row in baselines}
    if not invited and round_number == 1:
        preferred = plan["opening_speakers"][topic_id]
        rotation = list(participants)
        start = rotation.index(preferred)
        eligible_openers = rotation[start:] + rotation[:start]
        previous_openers = Counter(row["turns"][0]["participant_id"] for row in rounds if row["round"] == 1 and row["turns"])
        opener = min(eligible_openers, key=lambda identifier: (
            stance[identifier] == "supportive",
            participants[identifier]["disposition"] == "dominant_driver",
            previous_openers[identifier],
        ))
        return {"recommended_participant_id": opener, "cue": "Invite the opening voice for an independent reaction.", "ledger": ledger}
    eligible = [identifier for identifier in participants if identifier not in invited]
    if not eligible:
        return {"recommended_participant_id": None, "cue": "Close this round.", "ledger": ledger}
    def priority(identifier):
        counts = ledger[identifier]
        return (counts["spoken_turns"], stance[identifier] == "supportive",
                participants[identifier]["disposition"] != "quiet_observer", counts["words"])

    pick = min(eligible, key=priority)
    cue = "Invite this participant to add a different view or pass. Use a neutral, specific probe."
    return {"recommended_participant_id": pick, "cue": cue, "ledger": ledger}


def public_history(rounds):
    """Project the only room history a participant is allowed to receive."""
    history = []
    for round_ in rounds:
        context = {"topic_id": round_["topic_id"], "round": round_["round"]}
        history.append({**context, "turn_id": round_["moderator_id"], "text": round_["moderator"]})
        history.extend({
            **context, "turn_id": turn["turn_id"], "participant_id": turn["participant_id"],
            "text": turn["public_utterance"],
        } for turn in round_["turns"] if turn["public_utterance"] is not None)
    return history
