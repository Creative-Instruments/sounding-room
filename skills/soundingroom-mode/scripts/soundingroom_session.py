#!/usr/bin/env python3
"""Track SoundingRoom stages, human gates, and verified file handoffs."""

from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from html.parser import HTMLParser
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile


STATE_NAME = "session-state.json"
SCHEMA = "soundingroom-session-v1"
PRESETS = ("pulse", "quick", "standard", "large", "custom")
SKILLS = (
    "ask-the-panel", "audience-ad-testing-lab", "audience-data-lab",
    "audience-panel-builder", "content-simulator", "crisis-simulator",
    "focus-group-moderator", "real-world-outcome-data-prep",
    "soundingroom-help", "soundingroom-mode",
)
RUNBOOKS = {
    "messaging-sprint": (
        ("plan", None, {"plan": ".json"}),
        ("roundtable", "roundtable-plan", {"responses": ".jsonl", "summary": ".json"}),
        ("follow-up", None, {"transcripts": ".json", "summary": ".json", "readout": ".html"}),
    ),
    "content-experiment": (
        ("simulation-plan", None, {"plan": ".json"}),
        ("simulation", "simulation-plan", {"results": ".json", "synthesis": ".json", "readout": ".html"}),
    ),
    "crm-to-panel": (
        ("data-review", "data-intake", {"review": ".json"}),
        ("aggregate-handoff", "aggregate-release", {"handoff": ".json"}),
    ),
    "crisis-war-room": (
        ("crisis-plan", None, {"plan": ".json"}),
        ("crisis", "crisis-plan", {"results": ".json", "readout": ".html"}),
    ),
    "paid-ad-screening": (
        ("study-draft", None, {"draft": ".json", "summary": ".md"}),
        ("study-seal", "outcome-seal", {
            "registration": ".json", "delivery": ".json", "creatives": ".json", "receipt": ".json",
        }),
    ),
    "moderated-focus-group": (
        ("focus-group-plan", None, {"plan": ".json"}),
        ("blind-baselines", "focus-group-plan", {"baselines": ".json"}),
        ("focus-group", None, {"discussion": ".json", "summary": ".json", "readout": ".html"}),
    ),
    "rewrite-retest": (
        ("baseline-plan", None, {"plan": ".json", "roster": ".json|.zip"}),
        ("baseline", "baseline-plan", {"results": ".json", "readout": ".html"}),
        ("rewrite", None, {"revision": ".json|.md"}),
        ("retest-plan", None, {"plan": ".json", "roster": ".json|.zip"}),
        ("retest", "retest-plan", {"results": ".json", "readout": ".html"}),
    ),
}
PANEL_BUILD = (
    ("research-plan", None, {"plan": ".json"}),
    ("evidence-brief", "research-collection", {"brief": ".json", "review": ".md|.html"}),
    ("panel-review", "evidence-synthesis", {
        "audit": ".json", "manifest": ".json", "review": ".html", "research_report": ".html",
    }),
    ("package-proposal", "panel-construction", {"proposal": ".json"}),
    ("panel", "package-registration", {"panel": ".json|.zip"}),
)
AD_TEST = (
    ("ad-plan", None, {"plan": ".json"}),
    ("screening", "ad-plan", {"results": ".json", "finalists": ".json"}),
    ("finalists", "finalist-approval", {"results": ".json", "readout": ".html"}),
)
ARTIFACT_TYPES = {
    ".json", ".jsonl", ".zip", ".html", ".htm", ".md", ".txt",
    ".png", ".webp", ".jpeg", ".jpg",
}
PLAYBOOK_VERSION = 1
EXTRA_ARTIFACTS = {
    "interview_summary": ".json", "interview_readout": ".html",
    "saliency_index": ".json", "concordia_plan": ".json",
}
PANEL_V2_KEYS = {
    "schema_version", "panel_id", "panel_name", "version", "created_at", "updated_at",
    "audience_scope", "persona_research", "segments", "persona_archetypes",
    "context_strata", "grounded_context_profiles", "replicate_strategy",
    "calibration_history", "refresh_conditions", "governance",
}
PANEL_V3_KEYS = PANEL_V2_KEYS | {
    "panel_tier", "evidence_basis", "brief_id", "population_frame_result_sha256",
    "population_frame_sha256", "composition_plan_sha256", "validity_profile_sha256",
    "authorized_handoff_sha256", "audit_binding", "claim_boundary", "package_status",
}
PANEL_V2_MEMBERS = {
    "persona-research-brief.json", "saved-audience-panel.json", "research-sources.csv",
    "audience-research-report.html", "README.txt", "package-manifest.json",
}
PANEL_V3_MEMBERS = (PANEL_V2_MEMBERS - {"persona-research-brief.json", "research-sources.csv"}) | {
    "audience-research-brief.json", "audience-population-frame.json",
    "panel-composition-plan.json", "panel-validity-profile.json", "panel-workflow-state.json",
    "research-report-inputs.json", "audience-research-report-manifest.json",
    "source-inventory.json", "verbatim-inventory.json", "panel-construction-audit.json",
    "panel-review-manifest.json", "authorized-audience-runtime-authority.json",
    "migration-provenance.json", "source-v2-package.zip",
}
ROSTER_PROFILE_KEYS = {
    "id", "group", "name", "profile", "profile_id", "grounded_profile_id", "display_name",
    "role_context", "decision_context", "segment_id", "segment_name", "weight", "motivations",
    "anxieties", "objections", "proof_needs", "context_attributes", "role", "traits", "segment",
}
ROSTER_KEYS = {"schema_version", "type", "panel_id", "panel_name", "name", "description", "segments", "profiles"}
ROSTER_SEGMENT_KEYS = {"segment_id", "name", "weight", "description", "profiles",
                       "primary_needs", "primary_objections", "decision_context"}
ROSTER_TRAIT_KEYS = {"role_context", "decision_context", "motivations", "anxieties",
                     "triggers", "objections", "proof_needs"}
STATE_COMMANDS = ("init", "gate", "handoff", "status", "verify")


class SessionError(ValueError):
    pass


def stages_for(playbook, build_panel, test):
    stages = RUNBOOKS[playbook]
    if playbook in {"content-experiment", "moderated-focus-group"} and build_panel:
        stages = PANEL_BUILD + stages
    elif playbook == "crm-to-panel":
        stages += PANEL_BUILD + (AD_TEST if test == "ads" else RUNBOOKS["content-experiment"])
    elif playbook == "paid-ad-screening":
        stages = (PANEL_BUILD if build_panel else ()) + AD_TEST + stages
    return [{"id": stage, "gate": gate, "expected_artifacts": artifacts}
            for stage, gate, artifacts in stages]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def nonblank(value, label):
    if not isinstance(value, str) or not value.strip():
        raise SessionError(f"{label} must contain text")
    return value.strip()


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SessionError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def invalid_constant(value):
    raise SessionError(f"{value} is not valid JSON")


def parse_json(data):
    return json.loads(data, parse_constant=invalid_constant, object_pairs_hook=unique_keys)


def read_json(path):
    return parse_json(path.read_text(encoding="utf-8-sig"))


def digest(path):
    if not path.is_file() or not path.stat().st_size:
        raise SessionError(f"missing or empty artifact: {path}")
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class OfflineReadout(HTMLParser):
    """Statically inspect common resource-loading surfaces and document structure."""

    RESOURCES = {
        "script": {"src"}, "link": {"href"}, "img": {"src", "srcset"},
        "source": {"src", "srcset"}, "video": {"src", "poster"}, "track": {"src"},
        "audio": {"src"}, "iframe": {"src"}, "embed": {"src"}, "object": {"data"},
        "image": {"href", "xlink:href"}, "use": {"href", "xlink:href"},
        "feimage": {"href", "xlink:href"}, "input": {"src"}, "base": {"href"},
    }
    FETCHING_LINKS = {
        "stylesheet", "preload", "prefetch", "icon", "modulepreload", "manifest",
        "dns-prefetch", "preconnect", "prerender", "apple-touch-icon", "mask-icon",
    }
    NETWORK = re.compile(r"(?:^|[\s,])(?:https?:/*|//|file:)", re.IGNORECASE)
    CSS_URL = re.compile(r"""url\s*\(\s*(['"]?)(.*?)\1\s*\)""", re.IGNORECASE | re.DOTALL)
    SCRIPT_NETWORK = re.compile(r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\s*\(", re.I)
    JS_TYPES = {"", "module", "text/javascript", "application/javascript"}

    def __init__(self):
        super().__init__()
        self.tags = set()
        self.raw_tag = None

    @classmethod
    def check_url(cls, value, source, *, srcset=False):
        normalized = re.sub(r"[\t\n\r]", "", value).replace("\\", "/").strip()
        if srcset:
            normalized = re.sub(r"data:[^\s]+", "", normalized, flags=re.I)
        elif normalized.lower().startswith("data:"):
            if source.startswith(("<script>", "<iframe>", "<embed>", "<object>", "<frame>")):
                raise SessionError(f"offline HTML contains an external {source}")
            return
        if cls.NETWORK.search(normalized):
            raise SessionError(f"offline HTML contains an external {source}")

    @classmethod
    def check_css(cls, css, source):
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
        css = re.sub(r"\\([0-9a-fA-F]{1,6})(?:\s|(?=[^0-9a-fA-F]|$))",
                     lambda match: chr(int(match[1], 16)) if int(match[1], 16) <= 0x10FFFF else "\ufffd", css)
        if re.search(r"@import\b", css, re.I):
            raise SessionError(f"offline HTML contains an external CSS import in {source}")
        for _, url in cls.CSS_URL.findall(css):
            cls.check_url(url, source)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        script_types = {(value or "").lower() for name, value in attrs if name == "type"}
        link_rels = {rel for name, value in attrs if name == "rel" for rel in (value or "").lower().split()}
        if tag == "style" or tag == "script" and (not script_types or script_types & self.JS_TYPES):
            self.raw_tag = tag
        for name, value in attrs:
            if not value:
                continue
            if name == "style":
                self.check_css(value, "style attribute")
            if (name.startswith("on") or value.lower().startswith("javascript:")) and self.SCRIPT_NETWORK.search(value):
                raise SessionError("offline HTML contains an external network API in inline JavaScript")
            if tag == "meta" and name == "http-equiv" and value.strip().lower() == "refresh":
                raise SessionError("offline HTML contains an external navigation surface in meta refresh")
            if tag == "iframe" and name == "srcdoc":
                nested = OfflineReadout()
                nested.feed(value)
                nested.close()
            if name in self.RESOURCES.get(tag, ()) and (tag != "link" or self.FETCHING_LINKS & link_rels):
                self.check_url(value, f"<{tag}> {name}", srcset=name == "srcset")

    def handle_endtag(self, tag):
        if tag == self.raw_tag:
            self.raw_tag = None

    def handle_data(self, data):
        if self.raw_tag == "style":
            self.check_css(data, "<style>")
        elif self.raw_tag == "script" and self.SCRIPT_NETWORK.search(data):
            raise SessionError("offline HTML contains an external network API in inline JavaScript")


def validate_panel_members(archive, allowed, *, nested=False):
    entries = archive.infolist()
    names = [entry.filename for entry in entries]
    if not entries or len(names) != len(set(names)) or set(names) - allowed:
        raise SessionError("panel ZIP contains an unsupported payload. Keep raw data in audience-data-lab.")
    if any(entry.is_dir() or entry.file_size > (80 if entry.filename == "source-v2-package.zip" else 25) * 1024**2
           for entry in entries):
        raise SessionError("panel ZIP contains an invalid or oversized member")
    if sum(entry.file_size for entry in entries) > (75 if nested else 155) * 1024**2:
        raise SessionError("panel ZIP exceeds the expanded package size limit")
    if "source-v2-package.zip" in names:
        with ZipFile(BytesIO(archive.read("source-v2-package.zip"))) as source:
            validate_panel_members(source, PANEL_V2_MEMBERS, nested=True)
            validate_panel_document(read_panel_member(source), expected_version="saved-audience-panel-v2")
            if corrupt := source.testzip():
                raise SessionError(f"source panel ZIP member failed CRC: {corrupt}")


def read_panel_member(archive):
    members = [entry for entry in archive.infolist()
               if entry.filename == "saved-audience-panel.json"]
    if len(members) != 1 or not 0 < members[0].file_size <= 16 * 1024**2:
        raise SessionError("panel ZIP requires one root saved-audience-panel.json under 16 MiB")
    return parse_json(archive.read(members[0]).decode("utf-8-sig"))


def validate_panel_document(panel, expected_version=None):
    schema = panel.get("schema_version") if isinstance(panel, dict) else None
    allowed = {"saved-audience-panel-v2": PANEL_V2_KEYS, "saved-audience-panel-v3": PANEL_V3_KEYS}
    if not isinstance(schema, str) or schema not in allowed or expected_version and schema != expected_version:
        raise SessionError("expected saved-audience-panel-v2 or v3. Send person-level data to audience-data-lab.")
    if panel.keys() - allowed[schema]:
        raise SessionError("saved panel contains unknown top-level keys. Keep raw data in audience-data-lab.")
    governance = panel.get("governance")
    privacy = governance.get("privacy_confirmation") if isinstance(governance, dict) else None
    if not isinstance(privacy, dict) or privacy.get("confirmed") is not True:
        raise SessionError("saved panel requires its governance privacy confirmation")
    return schema


def inspect_artifact(path, allowed):
    suffix = path.suffix.lower()
    if suffix not in allowed:
        raise SessionError(f"expected {', '.join(sorted(allowed))}, got {path}")
    sha256 = digest(path)
    try:
        if suffix == ".json":
            read_json(path)
        elif suffix == ".jsonl":
            with path.open(encoding="utf-8-sig") as stream:
                count = 0
                for line in stream:
                    if line.strip():
                        if not isinstance(parse_json(line), dict):
                            raise SessionError("JSONL records must be objects")
                        count += 1
                if not count:
                    raise SessionError("JSONL must contain at least one record")
        elif suffix == ".zip":
            with ZipFile(path) as archive:
                validate_panel_members(archive, PANEL_V3_MEMBERS | PANEL_V2_MEMBERS)
                if not any(not entry.is_dir() and entry.file_size for entry in archive.infolist()):
                    raise SessionError("ZIP has no nonempty files")
                if corrupt := archive.testzip():
                    raise SessionError(f"ZIP member failed CRC: {corrupt}")
        elif suffix in {".html", ".htm"}:
            parser = OfflineReadout()
            parser.feed(path.read_text(encoding="utf-8-sig"))
            parser.close()
            if not {"html", "body"} <= parser.tags:
                raise SessionError("expected an HTML document with html and body elements")
        elif suffix in {".md", ".txt"}:
            nonblank(path.read_text(encoding="utf-8-sig"), "text artifact")
    except (ValueError, RuntimeError, NotImplementedError, BadZipFile) as exc:
        raise SessionError(f"invalid {suffix} artifact {path}: {exc}") from exc
    if digest(path) != sha256:
        raise SessionError(f"artifact changed during inspection: {path}")
    record = {"path": str(path), "sha256": sha256}
    if suffix in {".html", ".htm"}:
        record["html_check"] = "static offline resource scan"
    return record


def inspect_saved_panel(path):
    if path.suffix.lower() not in {".json", ".zip"}:
        raise SessionError("--panel accepts saved audience JSON or ZIP. Send raw data to audience-data-lab.")
    sha256 = digest(path)
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            panel = read_panel_member(archive)
            schema = validate_panel_document(panel)
            allowed = PANEL_V2_MEMBERS if schema == "saved-audience-panel-v2" else PANEL_V3_MEMBERS
            validate_panel_members(archive, allowed)
    else:
        validate_panel_document(read_json(path))
    record = inspect_artifact(path, {".json", ".zip"})
    if record["sha256"] != sha256:
        raise SessionError(f"saved panel changed during inspection: {path}")
    return record


def inspect_roster(path):
    if path.suffix.lower() == ".zip":
        return inspect_saved_panel(path)
    record = inspect_artifact(path, {".json"})
    roster = read_json(path)
    if isinstance(roster, dict) and roster.get("schema_version") in (
        "saved-audience-panel-v2", "saved-audience-panel-v3",
    ):
        return inspect_saved_panel(path)
    if not isinstance(roster, dict) or roster.keys() - ROSTER_KEYS or (
        roster.get("schema_version") not in (None, "soundingroom-roster-v1")
        or roster.get("type") not in (None, "inline")
    ):
        raise SessionError("roster must be a saved panel or a SoundingRoom synthetic profile roster")

    def validate_profiles(profiles):
        if not isinstance(profiles, list) or not profiles:
            raise SessionError("roster requires at least one synthetic profile")
        for profile in profiles:
            if not isinstance(profile, dict) or profile.keys() - ROSTER_PROFILE_KEYS:
                raise SessionError("roster contains an invalid synthetic profile")
            traits = profile.get("traits")
            if "traits" in profile and (
                not isinstance(traits, dict) or traits.keys() - ROSTER_TRAIT_KEYS
            ):
                raise SessionError("roster contains invalid synthetic profile traits")
            identity = any(isinstance(profile.get(key), str) and profile[key].strip()
                           for key in ("id", "profile_id", "grounded_profile_id", "name", "display_name"))
            context = any(isinstance(profile.get(key), str) and profile[key].strip()
                          for key in ("profile", "role_context", "role"))
            if not identity or not (context or traits):
                raise SessionError("roster contains an invalid synthetic profile")

    if "segments" in roster:
        segments = roster["segments"]
        if not isinstance(segments, list) or not segments or "profiles" in roster:
            raise SessionError("roster requires a nonempty list of segments or profiles")
        for segment in segments:
            if not isinstance(segment, dict) or segment.keys() - ROSTER_SEGMENT_KEYS:
                raise SessionError("roster contains an invalid synthetic segment")
            if not (segment.get("segment_id") or segment.get("name") or segment.get("description")):
                raise SessionError("roster segment requires a name, ID, or description")
            if "profiles" in segment:
                validate_profiles(segment["profiles"])
    elif "profiles" in roster:
        validate_profiles(roster["profiles"])
    else:
        nonblank(roster.get("description"), "synthetic audience description")
    assert_record(record)
    return record


@contextmanager
def mutation_lock(run):
    # Keep the lock inode in place across atomic state replacements.
    with (run / ".session-state.lock").open("a+b") as stream:
        if os.name == "nt":
            from msvcrt import LK_LOCK, locking
            stream.seek(0)
            locking(stream.fileno(), LK_LOCK, 1)
        else:
            from fcntl import LOCK_EX, flock
            flock(stream.fileno(), LOCK_EX)
        yield


def write_state(run, state):
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=run, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, run / STATE_NAME)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def init(args, run):
    if os.path.lexists(run / STATE_NAME):
        raise SessionError(f"run already exists: {run / STATE_NAME}. Use status to pick it up.")
    if args.build_panel and (
        args.playbook not in {"content-experiment", "moderated-focus-group"} or args.panel
    ):
        raise SessionError(
            "--build-panel is for content-experiment or moderated-focus-group without a saved --panel"
        )
    if args.test and args.playbook != "crm-to-panel":
        raise SessionError("--test is for crm-to-panel")
    if args.panel and args.playbook == "crm-to-panel":
        raise SessionError("crm-to-panel builds a new panel from the approved Data Lab handoff")
    panel = inspect_saved_panel(args.panel.expanduser().resolve()) if args.panel else None
    build_panel = args.build_panel or args.playbook == "paid-ad-screening" and panel is None
    state = {
        "schema_version": SCHEMA,
        "created_at": now(),
        "playbook": args.playbook,
        "playbook_version": PLAYBOOK_VERSION,
        "goal": nonblank(args.goal, "goal"),
        "preset": args.preset,
        "panel": panel,
        "build_panel": build_panel,
        "test": args.test,
        "stages": stages_for(args.playbook, build_panel, args.test),
        "gates": {},
        "completed": {},
    }
    write_state(run, state)
    return summary(run, state)


def assert_record(record):
    path = Path(record["path"])
    if not path.is_absolute():
        raise SessionError(f"recorded artifact path is not absolute: {path}")
    if digest(path) != record["sha256"]:
        raise SessionError(f"SHA-256 changed: {path}")


def load_state(run, *, read_only=False):
    state_file = run / STATE_NAME
    if not state_file.is_file():
        raise SessionError(f"no run state at {state_file}")
    state = read_json(state_file)
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA:
        raise SessionError(f"unsupported session state: {state_file}")
    current = stages_for(state["playbook"], state["build_panel"], state["test"])
    stages = state["stages"]
    if state.get("playbook_version") == PLAYBOOK_VERSION and stages != current:
        raise SessionError("stored stage plan does not match the playbook")
    if not read_only and stages != current:
        raise SessionError("playbook has changed since this session started. Use status to inspect the saved stages.")
    completed = state["completed"]
    if list(completed) != [stage["id"] for stage in stages[:len(completed)]]:
        raise SessionError("completed stages are not in playbook order")
    gates = state["gates"]
    reachable = {stage["gate"] for stage in stages[:len(completed) + 1] if stage["gate"]}
    if gates.keys() - reachable:
        raise SessionError("session has a gate decision ahead of the current stage")
    for history in gates.values():
        if not history:
            raise SessionError("gate has an empty decision history")
        for decision in history:
            if type(decision["approved"]) is not bool:
                raise SessionError("invalid gate decision")
            value = decision["at"]
            timestamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
            if timestamp.utcoffset() != timezone.utc.utcoffset(None):
                raise SessionError("gate timestamp is not UTC")
            nonblank(decision["note"], "gate note")
    if state["panel"]:
        assert_record(state["panel"])
    for stage in stages[:len(completed)]:
        require_gate(state, stage)
        record = completed[stage["id"]]
        artifacts = record["artifacts"]
        require_artifacts(stage, {key: Path(value["path"]) for key, value in artifacts.items()},
                          legacy=state.get("playbook_version") != PLAYBOOK_VERSION)
        for artifact in artifacts.values():
            assert_record(artifact)
    return state


def next_stage(state):
    remaining = state["stages"][len(state["completed"]):]
    return remaining[0] if remaining else None


def last_decision(state, gate):
    history = state["gates"].get(gate)
    return history[-1]["approved"] if history else None


def require_gate(state, stage):
    gate_id = stage["gate"]
    if gate_id and last_decision(state, gate_id) is not True:
        raise SessionError(f"stage {stage['id']} requires approved gate {gate_id}")


def summary(run, state):
    step = next_stage(state)
    blocked = step and step["gate"] and last_decision(state, step["gate"]) is not True
    return {
        "run_dir": str(run),
        "playbook": state["playbook"],
        "playbook_version": state.get("playbook_version"),
        "warnings": [] if state.get("playbook_version") == PLAYBOOK_VERSION else [
            "This session uses an earlier or unfamiliar playbook version. Showing its saved stages."
        ],
        "goal": state["goal"],
        "preset": state["preset"],
        "stages": state["stages"],
        "panel": state["panel"],
        "completed_stages": list(state["completed"]),
        "verified_artifacts": {stage: item["artifacts"] for stage, item in state["completed"].items()},
        "gates": state["gates"],
        "pending_gates": [stage["gate"] for stage in state["stages"]
                          if stage["gate"] and last_decision(state, stage["gate"]) is not True],
        "next_stage": step["id"] if step else None,
        "next_gate": step["gate"] if blocked else None,
    }


def gate(args, run, state):
    step = next_stage(state)
    if not step or step["gate"] != args.gate_id:
        raise SessionError(f"gate {args.gate_id} is unknown, already used, or ahead of the current stage")
    event = {"approved": args.approve, "note": nonblank(args.note, "gate note"), "at": now()}
    state["gates"].setdefault(args.gate_id, []).append(event)
    write_state(run, state)
    return summary(run, state)


def require_artifacts(stage, paths, *, legacy=False):
    expected = stage["expected_artifacts"]
    if missing := expected.keys() - paths.keys():
        raise SessionError(f"stage {stage['id']} is missing artifact keys: {', '.join(sorted(missing))}")
    for key, path in paths.items():
        if key not in expected and key not in EXTRA_ARTIFACTS and not legacy:
            raise SessionError(f"unsupported extra artifact key: {key}")
        artifact_type = expected.get(key, EXTRA_ARTIFACTS.get(key))
        allowed = artifact_type.split("|") if artifact_type else ARTIFACT_TYPES
        if path.suffix.lower() not in allowed:
            raise SessionError(f"artifact {key} has the wrong file type: {path}")


def planned_roster(record):
    plan = read_json(Path(record["path"]))
    if plan.get("schema_version") == "content-simulation-plan-v1":
        panel = plan["panel"]
        return (plan["schema_version"], plan["seed"], panel["preset"], panel["panelists"])
    if plan.get("schema_version") == "crisis-world-v1":
        return (plan["schema_version"], plan["preset"], plan["members"])
    raise SessionError("rewrite-retest requires a Content Simulator plan or a native crisis world snapshot")


def handoff(args, run, state):
    step = next_stage(state)
    if not step or step["id"] != args.stage:
        expected = step["id"] if step else "none (run already complete)"
        raise SessionError(f"expected next stage {expected}; cannot complete {args.stage}")
    require_gate(state, step)
    paths = {}
    for spec in args.artifact:
        key, delimiter, value = spec.partition("=")
        if not delimiter or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", key) or key in paths:
            raise SessionError(f"expected a unique artifact key=path: {spec}")
        location = Path(nonblank(value, f"artifact {key} path")).expanduser()
        target = (run / location).resolve()
        if target == run / STATE_NAME:
            raise SessionError("session state cannot be a handoff artifact")
        paths[key] = target
    require_artifacts(step, paths)
    artifacts = {}
    for key, location in paths.items():
        if step["id"] == "panel" and key == "panel":
            artifacts[key] = inspect_saved_panel(location)
        elif key == "roster":
            artifacts[key] = inspect_roster(location)
        else:
            artifacts[key] = inspect_artifact(location, ARTIFACT_TYPES)
    if step["id"] == "baseline-plan":
        planned_roster(artifacts["plan"])
    if step["id"] == "retest-plan":
        frozen = state["completed"]["baseline-plan"]["artifacts"]
        if artifacts["roster"]["sha256"] != frozen["roster"]["sha256"]:
            raise SessionError("retest roster does not match the frozen baseline roster SHA-256")
        if planned_roster(artifacts["plan"]) != planned_roster(frozen["plan"]):
            raise SessionError("retest plan changed the expanded roster, preset, or seed")
    if args.validator_cmd is not None:
        command = shlex.split(args.validator_cmd)
        if not command:
            raise SessionError("validator command is empty")
        result = subprocess.run(
            command, cwd=run, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=300, check=False,
        )
        if result.returncode:
            raise SessionError(f"validator exited {result.returncode}; run it directly for diagnostics")
        for artifact in artifacts.values():
            assert_record(artifact)
        # A validator must not alter any earlier proof or run state.
        if load_state(run) != state:
            raise SessionError("session state changed during validation")
    state["completed"][step["id"]] = {
        "completed_at": now(),
        "artifacts": artifacts,
        "validator_passed": args.validator_cmd is not None,
    }
    write_state(run, state)
    return summary(run, state)


def verify(run, state):
    step = next_stage(state)
    if step:
        require_gate(state, step)
        raise SessionError(f"run is incomplete; next stage: {step['id']}")
    result = summary(run, state)
    readouts = [
        artifact for stage in result["verified_artifacts"].values() for artifact in stage.values()
        if Path(artifact["path"]).suffix.lower() in {".html", ".htm"}
    ]
    if not readouts:
        raise SessionError("run does not have an HTML readout")
    for artifact in readouts:
        inspected = inspect_artifact(Path(artifact["path"]), {".html", ".htm"})
        if inspected["sha256"] != artifact["sha256"]:
            raise SessionError(f"SHA-256 changed: {artifact['path']}")
    return {**result, "verified": True, "html_check": "static offline resource scan"}


def doctor(args):
    root = (args.repo or Path(__file__).resolve().parents[3]).expanduser().resolve()
    directory = args.search_dir.expanduser().resolve()
    if not directory.is_dir():
        raise SessionError(f"search directory does not exist: {directory}")
    skills = {name: (root / "skills" / name / "SKILL.md").is_file() for name in SKILLS}
    clis = {name: shutil.which(name) for name in ("claude", "codex", "gemini")}
    browsers = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    clis["chrome"] = next((found for name in browsers if (found := shutil.which(name))), None)
    if clis["chrome"] is None:
        for app, executable in (("Google Chrome", "Google Chrome"), ("Chromium", "Chromium")):
            for base in (Path("/Applications"), Path.home() / "Applications"):
                candidate = base / f"{app}.app" / "Contents" / "MacOS" / executable
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    clis["chrome"] = str(candidate)
                    break
            if clis["chrome"]:
                break
    try:
        concordia = version("gdm-concordia")
    except PackageNotFoundError:
        concordia = None
    sum_repo = args.sum_repo or os.environ.get("SOUNDINGROOM_SUM_REPO") or os.environ.get("SUM_REPO")
    sum_root = Path(sum_repo).expanduser().resolve() if sum_repo else None
    panels = []
    states = []
    warnings = []

    def warn_walk_error(error):
        warnings.append(f"Could not scan {error.filename or directory}: {error.strerror or error}")

    for current, dirs, files in os.walk(directory, onerror=warn_walk_error):
        dirs[:] = sorted(name for name in dirs if not name.startswith(".")
                         and name not in {"node_modules", "__pycache__", "venv"})
        for filename in sorted(files):
            location = str(Path(current) / filename)
            if filename == STATE_NAME:
                states.append(location)
            elif filename == "saved-audience-panel.json" or (
                filename.startswith("audience-panel-package") and filename.endswith(".zip")
            ):
                panels.append(location)
    errors = []
    if not all(skills.values()):
        errors.append("missing skills: " + ", ".join(name for name in SKILLS if not skills[name]))
    if sys.version_info < (3, 11):
        errors.append("Python 3.11 or later is required to run the SoundingRoom suite")
    return {
        "ready": not errors, "errors": errors, "warnings": warnings, "python": sys.version.split()[0],
        "plugin_root": str(root), "skills": skills, "clis": clis,
        "gdm-concordia": concordia, "sum_repo": str(sum_root) if sum_root else None,
        "sum_ready": bool(sum_root and (sum_root / "inference.py").is_file()),
        "search_dir": str(directory), "saved_panels": panels, "run_states": states,
    }


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise SessionError(message)


def parser():
    root = ArgumentParser(description=__doc__)
    root.add_argument("--json", action="store_true", help="emit machine-readable output")
    commands = root.add_subparsers(dest="command", required=True)
    environment = commands.add_parser("doctor", help="inspect skills, tools, panels and runs")
    environment.add_argument("--repo", type=Path)
    environment.add_argument("--search-dir", type=Path, default=Path.cwd())
    environment.add_argument("--sum-repo", type=Path)
    for name in ("doctor", *STATE_COMMANDS):
        command = environment if name == "doctor" else commands.add_parser(name)
        command.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name != "doctor":
            command.add_argument("--run-dir", type=Path, required=True)
        if name == "init":
            command.add_argument("--playbook", choices=RUNBOOKS, required=True)
            command.add_argument("--goal", required=True)
            command.add_argument("--preset", choices=PRESETS, default="standard")
            command.add_argument("--panel", type=Path)
            command.add_argument("--build-panel", action="store_true")
            command.add_argument("--test", choices=("content", "ads"))
        elif name == "gate":
            command.add_argument("--gate-id", required=True)
            decision = command.add_mutually_exclusive_group(required=True)
            decision.add_argument("--approve", action="store_true")
            decision.add_argument("--reject", action="store_true")
            command.add_argument("--note", required=True)
        elif name == "handoff":
            command.add_argument("--stage", required=True)
            command.add_argument("--artifact", action="append", required=True)
            command.add_argument("--validator-cmd", help="trusted validator argv, run without a shell")
    return root


def show(result, as_json):
    if not as_json:
        for warning in result.get("warnings", []):
            print(warning, file=sys.stderr)
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if "error" in result:
        print(f"SoundingRoom: {result['error']}", file=sys.stderr)
    elif "plugin_root" in result:
        print(f"Python {result['python']} | {result['plugin_root']}")
        print(f"Skills: {sum(result['skills'].values())}/{len(SKILLS)}")
        print("CLIs: " + ", ".join(f"{name}={path or 'unavailable'}" for name, path in result["clis"].items()))
        print(f"Concordia: {result['gdm-concordia'] or 'unavailable'} | SUM: {result['sum_repo'] if result['sum_ready'] else 'unavailable'}")
        for label, key in (("Saved panels", "saved_panels"), ("Run states", "run_states")):
            print(f"{label}: " + (", ".join(result[key]) or "none"))
        for error in result["errors"]:
            print(error, file=sys.stderr)
    else:
        print(f"{result['playbook']} | {result['run_dir']}")
        print("Completed: " + (", ".join(result["completed_stages"]) or "none"))
        print("Pending gates: " + (", ".join(result["pending_gates"]) or "none"))
        print("Next stage: " + (result["next_stage"] or "none"))
        if result["next_gate"]:
            print(f"Approval needed: {result['next_gate']}")
        if result["panel"]:
            print(f"panel: {result['panel']['path']} SHA-256 {result['panel']['sha256']}")
        for stage, artifacts in result["verified_artifacts"].items():
            for key, item in artifacts.items():
                print(f"{stage}/{key}: {item['path']} SHA-256 {item['sha256']}")
        if result.get("verified"):
            print("Run artifacts verified. HTML passed a static offline resource scan.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = parser().parse_args(argv)
        if args.command == "doctor":
            result = doctor(args)
        else:
            run = args.run_dir.expanduser().resolve()
            if args.command == "init":
                run.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock = mutation_lock(run) if args.command in {"init", "gate", "handoff"} else nullcontext()
            with lock:
                if args.command == "init":
                    result = init(args, run)
                else:
                    state = load_state(run, read_only=args.command in {"status", "verify"})
                    if args.command == "gate":
                        result = gate(args, run, state)
                    elif args.command == "handoff":
                        result = handoff(args, run, state)
                    elif args.command == "verify":
                        result = verify(run, state)
                    else:
                        result = summary(run, state)
        show(result, args.json)
        return 0 if result.get("ready", True) else 1
    except (OSError, ValueError, BadZipFile, RuntimeError, KeyError, TypeError,
            AttributeError, NotImplementedError, subprocess.SubprocessError) as exc:
        show({"error": str(exc)}, "--json" in argv)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
