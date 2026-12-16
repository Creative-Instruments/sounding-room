#!/usr/bin/env python3
"""Prepare permissioned verbatim excerpts for local review using only the stdlib."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

REDACTED = "[REDACTED]"
SUPPORTED_SUFFIXES = {".txt", ".md", ".jsonl", ".json"}
TABULAR_SUFFIXES = {".csv", ".tsv", ".xls", ".xlsx", ".xlsm", ".ods", ".parquet"}
VOICE_FIELDS = {"voice_samples", "contradictions", "private_constraints"}
TEXT_FIELDS = {"text", "quote", "verbatim", "utterance", "transcript"}
CONTAINERS = {"turns", "segments", "utterances", "quotes", "verbatims", "transcript"}
SPEAKER_FIELDS = {"speaker", "speaker_name"}
VERBATIM_FIDELITIES = {"verbatim_public_text", "platform_caption", "transcript"}
INTERVIEWER_ROLES = {"interviewer", "moderator", "facilitator", "researcher", "host"}
RESPONDENT_ROLES = {"customer", "participant", "respondent", "interviewee", "buyer", "guest"}
ANONYMOUS_LABEL = re.compile(
    r"\[?(?:speaker|participant|respondent|customer|interviewee|buyer|guest|agent)"
    r"(?:[ _-]+[a-z0-9]{1,4})?\]?",
    re.I,
)
TIMESTAMP = r"(?:\[?(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?\]?[ \t]+)?"
SPEAKER_HEADER = rf"^\s*(?:[-*>]+ +)?{TIMESTAMP}\*{{0,2}}(?P<label>\[?[^\W\d_][^:\n]{{0,63}}?)\s*:\*{{0,2}}"
SPEAKER_LINE = re.compile(SPEAKER_HEADER + r"\s+(?P<text>\S.*)$")
EMPTY_SPEAKER_HEADER = re.compile(SPEAKER_HEADER + r"$")
SPEAKER_NAME = re.compile(
    r"[^\W\d_][\w.'’\-]*(?: +[^\W\d_][\w.'’\-]*){0,4}",
)
ROLE_TAG = re.compile(r"\s+(?:\(([^()]+)\)|\[([^\[\]]+)\])$")
WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)
FILLER = set(
    "a an and are as at be been but by do for have i in is it just like me my of oh "
    "okay on or really right so that the then there they this to uh um was we well "
    "were with yeah yes you know mm hmm quite guess mean actually basically sure "
    "thanks thank welcome hello hi very much got absolutely totally definitely "
    "yep cool great good exactly simply indeed could would should nice true agree "
    "absolutely perfectly wonderful fantastic awesome fine all think know".split()
)
LABEL_STOPWORDS = FILLER | {"bottom", "line", "take", "one", "thing", "note", "notes", "summary", "question", "answer"}
HEADER_TERMS = {"email", "phone", "name", "contact", "account", "customer", "id"}
HEADER_CELL = re.compile(r"[a-z][a-z0-9]*(?:[ _-]+[a-z0-9]+){0,3}", re.I)


def is_tabular(lines):
    if not lines:
        return False
    if len(lines) > 1 and "|" in lines[0] and re.fullmatch(r"[-| :]+", lines[1]):
        return True
    for delimiter in (",", ";", "\t", "|"):
        rows = csv.reader(lines, delimiter=delimiter)
        header = next(rows)
        if len(header) < 2:
            continue
        header_hits = sum(
            bool(HEADER_TERMS.intersection(re.split(r"[ _-]+", field.casefold())))
            for field in map(str.strip, header)
            if HEADER_CELL.fullmatch(field)
        )
        if header_hits >= 2:
            return True
        if delimiter != "|" and (len(header) >= 3 or header_hits == 1):
            if len(next(rows, [])) == len(header) and not SPEAKER_LINE.fullmatch(lines[0]):
                return True
    return False


def speaker_role(label, role=None):
    if not label:
        return label, role
    if trailing := ROLE_TAG.search(label):
        tag = (trailing[1] or trailing[2]).strip().casefold()
        if tag in INTERVIEWER_ROLES or tag in RESPONDENT_ROLES:
            label = label[:trailing.start()].rstrip()
            role = tag
    if label.casefold() == "q":
        return "Interviewer", "interviewer"
    if label.casefold() == "a":
        return "Respondent", "respondent"
    return label, role


def is_speaker_name(label):
    return SPEAKER_NAME.fullmatch(label) and all(
        len(part) >= 2 and part[0].isupper() and part.casefold() not in LABEL_STOPWORDS
        for part in label.split()
    )


# Match whole identifiers before shorter patterns that could consume part of them.
PII_PATTERNS = (
    ("url", re.compile(
        r"(?i)(?<![\w@.])(?:https?://|www\.)[^\s<>\]\)]+|"
        r"(?<![\w@.])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>?\]\)]*)?\?[^\s<>\]\)]+"
    )),
    ("email", re.compile(r"(?i)[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")),
    ("ssn_or_tax_id", re.compile(
        r"\b(?:\d{3}[- .–]\d{2}[- .–]\d{4}|\d{2}[-–]\d{7}|\d{9})\b"
    )),
    ("card_like_number", re.compile(r"(?<![\w+])\d(?:[ -]?\d){12,18}(?!\d)")),
    ("phone", re.compile(
        r"(?<!\w)(?:(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-]?)"
        r"\d{3}[ .-]?\d{4}|\+\d{1,3}(?:[ .-]?\(?\d\)?){7,12})"
        r"(?:\s*(?:ext\.?|x|#)\s*\d{1,6})?(?!\w)", re.I
    )),
    ("street_address", re.compile(
        r"(?i)\b(?:P\.?\s*O\.?\s+Box\s+\d+|\d+[A-Z]?\s+"
        r"(?:[\w.'’-]+\s+){1,6}"
        r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|lane|ln|court|ct|"
        r"way|place|pl|terrace|ter|circle|cir|parkway|pkwy|highway|hwy|trail|trl)\b\.?)"
        r"(?:[ \t,]+(?:(?:apt\.?|suite|ste\.?|unit)\s*#?\s*|#\s*)[\w-]+)?"
        r"(?:,\s*[A-Z][A-Z .'-]+,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?)?"
    )),
    ("handle", re.compile(r"(?<![\w@])@[\w.-]+")),
)


class VoicebankError(ValueError):
    """Input fails the companion contract."""


def read_record(value):
    if isinstance(value, str):
        return None, value, None
    if isinstance(value, dict):
        allowed = TEXT_FIELDS | SPEAKER_FIELDS | {"role", "start", "end", "timestamp"}
        text_keys = value.keys() & TEXT_FIELDS
        speaker_keys = value.keys() & SPEAKER_FIELDS
        if not value.keys() - allowed and len(text_keys) == 1 and len(speaker_keys) <= 1:
            speaker = value[next(iter(speaker_keys))] if speaker_keys else None
            body = value[next(iter(text_keys))]
            role = value.get("role")
            if isinstance(body, str) and all(x is None or isinstance(x, str) for x in (speaker, role)):
                return speaker, body, role
    raise VoicebankError("Expected a transcript turn or verbatim record. Send CRM rows to Audience Data Lab.")


def text_records(source):
    lines = [line for line in source.splitlines() if line.strip()]
    if is_tabular(lines):
        raise VoicebankError("Tabular inputs belong in Audience Data Lab. Supply transcript text or verbatims here.")

    records = []
    speaker = role = None
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if line.startswith(("# ", "## ", "```", "---")):
            continue
        match = SPEAKER_LINE.fullmatch(line)
        header = match or EMPTY_SPEAKER_HEADER.fullmatch(line)
        if header:
            label = header["label"].strip("* ")
            if label.startswith("[") and label.endswith("]"):
                label = label[1:-1]
            name, candidate_role = speaker_role(label)
            if (tag := ROLE_TAG.search(label)) and is_speaker_name(label[:tag.start()]):
                if name == label or match is None:
                    raise VoicebankError(f"Invalid role-tagged speaker header on nonblank line {number}. "
                                         "Use a clear name, Speaker 1, Q:/A:, or structured turns.")
            if match and (name.casefold() in INTERVIEWER_ROLES | RESPONDENT_ROLES
                          or ANONYMOUS_LABEL.fullmatch(name) or is_speaker_name(name)):
                speaker, role, line = name, candidate_role, match["text"]
        records.append((speaker, line, role))
    return records


def structured_records(values):
    records = []
    for value in values:
        speaker, body, role = read_record(value)
        if speaker is None and role is None:
            records.extend(text_records(body))
        else:
            records.append((speaker, body, role))
    return records


def read_records(input_path):
    suffix = input_path.suffix.lower()
    if suffix in TABULAR_SUFFIXES:
        raise VoicebankError("Tabular CRM exports belong in Audience Data Lab. Supply transcripts or verbatims here.")
    if suffix not in SUPPORTED_SUFFIXES:
        raise VoicebankError("Supply a .txt, .md, .jsonl, or .json input.")

    source = input_path.read_text(encoding="utf-8-sig")
    if suffix in {".txt", ".md"}:
        return text_records(source)
    if suffix == ".jsonl":
        return structured_records(json.loads(line) for line in source.splitlines() if line.strip())

    value = json.loads(source)
    if isinstance(value, dict) and value.get("schema_version") == "audience-verbatim-inventory-v1":
        excerpts = value.get("excerpts")
        if not isinstance(excerpts, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("excerpt"), str) for row in excerpts
        ):
            raise VoicebankError("The verbatim inventory needs an excerpts array with excerpt text.")
        return [
            (None, row["excerpt"], None)
            for row in excerpts
            if row.get("text_fidelity") in VERBATIM_FIDELITIES
        ]
    if isinstance(value, dict) and len(value) == 1 and value.keys() & CONTAINERS:
        rows = next(iter(value.values()))
        if isinstance(rows, list):
            return structured_records(rows)
        if isinstance(rows, str) and "transcript" in value:
            return text_records(rows)
    if isinstance(value, list):
        return structured_records(value)
    return structured_records([value])


def speaker_alias(index):
    label = ""
    while index:
        index, letter = divmod(index - 1, 26)
        label = chr(ord("A") + letter) + label
    return f"[Speaker {label}]"


def scrub_patterns(value, counts):
    for category, pattern in PII_PATTERNS:
        value, count = pattern.subn(REDACTED, value)
        counts[category] += count
    return value


def scrub_records(records, *, redact_names, scrub_pii):
    records = [(name, body, inferred_role) for label, body, role in records
               for name, inferred_role in [speaker_role(label, role)]]
    counters = Counter({category: 0 for category, _ in PII_PATTERNS})
    counters.update({"speaker_label": 0, "speaker_name_in_text": 0})
    labels = {}
    aliases = set()
    for label, _, _ in records:
        if label and redact_names:
            key = " ".join(label.split()).casefold()
            if key not in labels:
                labels[key] = speaker_alias(len(labels) + 1)
            if key not in INTERVIEWER_ROLES and not ANONYMOUS_LABEL.fullmatch(label):
                aliases.add(label)
                aliases.update(token for token in WORD.findall(label)
                               if len(token) >= 2 and token.casefold() not in LABEL_STOPWORDS)
    names_pattern = None
    if aliases:
        names = "|".join(re.escape(alias) for alias in sorted(aliases, key=lambda s: (-len(s), s)))
        names_pattern = re.compile(rf"(?<!\w)(?:{names})(?!\w)", re.I)

    scrubbed = []
    for label, body, role in records:
        interviewer = (role or "").strip().casefold() in INTERVIEWER_ROLES or (
            (label or "").strip().casefold() in INTERVIEWER_ROLES
        )
        if scrub_pii:
            body = scrub_patterns(body, counters)
        if names_pattern:
            # Keep replacement markers out of name matching.
            fragments = body.split(REDACTED)
            for index, fragment in enumerate(fragments):
                fragments[index], count = names_pattern.subn(REDACTED, fragment)
                counters["speaker_name_in_text"] += count
            body = REDACTED.join(fragments)
        if label and redact_names:
            label = labels[" ".join(label.split()).casefold()]
            counters["speaker_label"] += 1
        elif label and scrub_pii:
            label = scrub_patterns(label, counters)
        scrubbed.append({"speaker": label, "text": body, "interviewer": interviewer})
    return scrubbed, dict(counters)


def quote_tokens(quote):
    return [word.casefold() for word in WORD.findall(quote.replace(REDACTED, ""))]


def substantive(tokens):
    return 8 <= len(tokens) <= 45 and len(set(tokens) - FILLER) >= 4


def extract_quotes(records):
    quotes = {}
    duplicates = 0
    for record in records:
        if record["interviewer"]:
            continue
        for chunk in re.split(r"(?<=[.!?])\s+|\n+", record["text"]):
            quote = " ".join(chunk.split()).strip(" >\"“”")
            tokens = quote_tokens(quote)
            if not substantive(tokens) or quote.endswith("?"):
                continue
            key = tuple(tokens)
            if key in quotes:
                duplicates += 1
            else:
                quotes[key] = quote
    warnings = []
    if len(quotes) < 3:
        warnings.append("thin_quote_pool")
    if duplicates:
        warnings.append("repetitive_quote_pool")
    return list(quotes.values()), duplicates, warnings


def prepare_bundle(input_path, *, redact_names=True, scrub_pii=True, already_anonymized=False):
    records, counts = scrub_records(
        read_records(input_path), redact_names=redact_names, scrub_pii=scrub_pii
    )
    canonical_transcript = json.dumps(
        records, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    quotes, duplicates, warnings = extract_quotes(records)
    return {
        "schema_version": "voicebank-bundle-v1",
        "review_required": True,
        "provenance": {
            "source_format": input_path.suffix.lower().lstrip("."),
            "scrubbed_artifact_sha256": hashlib.sha256(canonical_transcript).hexdigest(),
            "input_already_anonymized": already_anonymized,
            "pii_scrub_applied": scrub_pii,
            "speaker_labels_redacted": redact_names,
        },
        "redaction_counts": counts,
        "candidate_count": len(quotes),
        "duplicate_quote_count": duplicates,
        "warnings": warnings,
        "voice_samples": quotes,
    }


def validate_profile_snapshot(snapshot):
    if not isinstance(snapshot, dict) or snapshot.keys() - VOICE_FIELDS:
        raise VoicebankError("Companion snapshots allow only voice_samples, contradictions, and private_constraints.")
    for field, entries in snapshot.items():
        if not isinstance(entries, list) or any(
            not isinstance(entry, str) or not entry.strip() or len(entry) > 500
            or any(ord(char) < 32 for char in entry) for entry in entries
        ):
            raise VoicebankError(f"{field} must contain short, nonempty single-line strings.")
        if any(scrub_patterns(entry, Counter()) != entry for entry in entries):
            raise VoicebankError(f"{field} contains a suspected direct identifier.")
        if field == "voice_samples" and (
            not 3 <= len(entries) <= 5 or any(not substantive(quote_tokens(entry)) for entry in entries)
        ):
            raise VoicebankError("voice_samples needs 3–5 substantive excerpts of 8–45 words each.")
        keys = [tuple(quote_tokens(entry)) for entry in entries]
        if len(set(keys)) != len(keys):
            raise VoicebankError(f"{field} contains duplicate entries.")


def validate_pack(pack, panel_bytes):
    if (
        not isinstance(pack, dict)
        or pack.keys() != {"schema_version", "panel_sha256", "profiles"}
        or pack["schema_version"] != "voicebank-pack-v1"
        or not isinstance(pack["profiles"], list)
    ):
        raise VoicebankError("Expected a voicebank-pack-v1 with panel_sha256 and profiles.")
    if pack["panel_sha256"] != hashlib.sha256(panel_bytes).hexdigest():
        raise VoicebankError("The voicebank pack does not match the exact saved-panel bytes.")
    panel = json.loads(panel_bytes)
    if not isinstance(panel, dict) or panel.get("schema_version") not in {
        "saved-audience-panel-v2", "saved-audience-panel-v3",
    }:
        raise VoicebankError("Supply a saved v2 or v3 panel.")
    roster = panel.get("grounded_context_profiles")
    if not isinstance(roster, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("grounded_profile_id"), str)
        for row in roster
    ):
        raise VoicebankError("The saved panel needs a grounded profile roster.")
    available = {row["grounded_profile_id"] for row in roster}
    seen = set()
    for profile in pack["profiles"]:
        if not isinstance(profile, dict) or profile.keys() != {"grounded_profile_id", "profile_snapshot"}:
            raise VoicebankError("Each pack entry needs a grounded_profile_id and companion profile_snapshot.")
        profile_id = profile["grounded_profile_id"]
        if not isinstance(profile_id, str) or profile_id not in available or profile_id in seen:
            raise VoicebankError("Each pack profile ID must be unique and present in the saved panel.")
        validate_profile_snapshot(profile["profile_snapshot"])
        seen.add(profile_id)
    return {"status": "valid", "profile_count": len(seen)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--input", type=Path, help="Permissioned transcript or verbatim file")
    modes.add_argument("--validate-pack", type=Path, help="Check a curated companion voicebank pack")
    parser.add_argument("--panel", type=Path, help="Exact saved-panel JSON for --validate-pack")
    parser.add_argument("--output", type=Path, default=Path("voicebank-bundle.json"))
    parser.add_argument("--permissioned", action="store_true", help="Confirm reuse is authorized")
    parser.add_argument("--already-anonymized", action="store_true",
                        help="Confirm pre-scrubbed synthetic or reusable public text; the scrub stays on")
    parser.add_argument("--redact-speaker-names", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--disable-pii-scrub", action="store_true")
    parser.add_argument("--confirm-non-pii", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.validate_pack:
            if args.panel is None:
                raise VoicebankError("--validate-pack requires --panel.")
            result = validate_pack(json.loads(args.validate_pack.read_bytes()), args.panel.read_bytes())
            print(json.dumps(result))
            return 0
        if args.input.suffix.lower() in TABULAR_SUFFIXES:
            raise VoicebankError("Tabular CRM exports belong in Audience Data Lab. Supply transcripts or verbatims here.")
        if not (args.permissioned or args.already_anonymized):
            raise VoicebankError("Confirm authorized reuse with --permissioned or --already-anonymized.")
        if args.disable_pii_scrub != args.confirm_non_pii:
            raise VoicebankError("Disabling the PII scrub requires --disable-pii-scrub and --confirm-non-pii.")
        if args.panel is not None:
            raise VoicebankError("--panel is for --validate-pack.")
        bundle = prepare_bundle(
            args.input, redact_names=args.redact_speaker_names,
            scrub_pii=not args.disable_pii_scrub, already_anonymized=args.already_anonymized,
        )
        # Publish a complete owner-only artifact without replacing an existing file.
        output = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=args.output.parent, prefix=".voicebank-",
        ) as handle:
            handle.write(output)
            handle.flush()
            os.link(handle.name, args.output)
        print(json.dumps({
            "status": "prepared", "candidate_count": bundle["candidate_count"],
            "redaction_counts": bundle["redaction_counts"], "warnings": bundle["warnings"],
        }))
        return 0
    except VoicebankError as exc:
        message = str(exc)
    except FileExistsError:
        message = "Choose a new output file. Existing files are preserved."
    except (ValueError, OSError, UnicodeError):
        message = "Could not read the UTF-8 transcript/JSON or write the requested output."
    print(json.dumps({"error": "voicebank_input_error", "message": message}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
