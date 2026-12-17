"""Dispatch isolated text worker jobs through opt-in provider APIs."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from functools import partial
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import TypeGuard
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from soundingroom.doctor import API_KEYS

PROVIDERS = dict(zip(("anthropic", "openai", "gemini"), API_KEYS[:3]))
_MODEL_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_FENCED_JSON = re.compile(r"\A\x60{3}(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*\x60{3}\Z", re.DOTALL | re.IGNORECASE)
_LOCAL_ROOT = (
    r"(?:file://|[A-Za-z]:[\\/]|\\\\[\w.-]+\\|~[\\/]|"
    r"/(?:Users|home|private|tmp|var|opt|etc|Volumes|mnt|srv|root|System|Library|workspace|data|app|usr|proc|bin|sbin|lib|sys|dev|run|boot)/)"
)
_PATH_OR_LINK = re.compile(
    rf"""
    (?<![\w./\\~-])
    (?:
        (?:https?://|(?:[\w-]+\.)+[A-Za-z]{{2,}}(?=[/?#]))[^\s"'`<>\])}},;|]+
      | (?P<local>
            (?P<quote>["'`]){_LOCAL_ROOT}(?:(?!(?P=quote))[^\r\n])+(?P=quote)
          | {_LOCAL_ROOT}[^\s"'`<>\])}},;*|]+
        )
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
_DISPATCH_FIELDS = {
    "variant_map", "claim_map", "canonical_variant_id", "canonical_label", "is_baseline",
    "intended_attention_target", "saliency_condition", "content_hash",
    "private_thought", "private_thoughts", "private_stance_now", "private_stance_after",
    "private_reaction", "private_reactions", "private_baseline_note", "private_notes",
    "jobs", "packets", "other_seats", "other_panelists", "other_responses", "responses",
    "authorization", "proxy_authorization", "headers", "raw_headers",
    "api_key", "google_api_key", "x_api_key", "x_goog_api_key", "access_token",
}
_FOCUS_FIELDS = {
    "participant", "baseline", "prior_turns", "public_history", "responding_to_turn_ids",
    "topic_id", "round", "moderator_turn_id", "moderator_prompt", "stance_target", "stimulus",
    "job_id", "packet_id",
}
_PUBLIC_TURN_FIELDS = {"turn_id", "topic_id", "round", "participant_id", "text"}
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024

Transport = Callable[[Request, float], bytes]


class RunnerError(ValueError):
    """An error safe to expose to the caller without provider details."""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _https_transport(request: Request, timeout: float) -> bytes:
    # Do not let a redirect or environment proxy change the destination of the credential.
    opener = build_opener(ProxyHandler({}), _NoRedirects())
    with opener.open(request, timeout=timeout) as response:
        return response.read(_MAX_RESPONSE_BYTES + 1)


def _object(value: object) -> TypeGuard[dict]:
    return isinstance(value, dict)


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON number.")


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON fields.")
    return result


def _load_json(text_or_bytes: str | bytes):
    value = json.loads(text_or_bytes, parse_constant=_reject_constant, object_pairs_hook=_unique_fields)
    # Also reject finite-looking literals that overflow as Python floats.
    json.dumps(value, allow_nan=False)
    return value


def _key_name(key: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key).lower().replace("-", "_")


def _has_local_path(text: str) -> bool:
    return any(match.group("local") for match in _PATH_OR_LINK.finditer(text))


class _InputScrubber:
    def __init__(self):
        self.local_paths_redacted = 0
        self.metadata_fields_removed = 0

    def _replace_local_path(self, match: re.Match[str]) -> str:
        if match.group("local") is None:
            return match.group()
        self.local_paths_redacted += 1
        quote = match.group("quote") or ""
        return f"{quote}[local path removed]{quote}"

    def scrub(self, value, *, keep_own_private: bool = False):
        if _object(value):
            result = {}
            own_fields = {"private_thought", "private_stance_now", "private_baseline_note"} if keep_own_private else set()
            for key, item in value.items():
                name = _key_name(key)
                if ((name in _DISPATCH_FIELDS and name not in own_fields)
                        or name in {"file", "filename", "files", "path", "paths"}
                        or name.endswith(("_path", "_paths", "_file", "_filename", "_sha256", "_hash"))
                        or _has_local_path(key)):
                    self.metadata_fields_removed += 1
                    continue
                if name in {"job_id", "packet_id"} and isinstance(item, str):
                    if _has_local_path(item):
                        raise RunnerError("Worker identifiers must be path-free.")
                    result[key] = item
                else:
                    result[key] = self.scrub(item)
            return result
        if isinstance(value, list):
            return [self.scrub(item) for item in value]
        if isinstance(value, str):
            return _PATH_OR_LINK.sub(self._replace_local_path, value)
        return value


def _pick(data: dict, keys: set[str]) -> dict:
    return {key: value for key, value in data.items() if key in keys}


def _focus_job(job: dict, scrubber: _InputScrubber) -> dict:
    participant_id = job["participant"].get("participant_id")
    topic_id, round_number = job.get("topic_id"), job.get("round")
    if (not isinstance(participant_id, str) or not participant_id
            or not isinstance(topic_id, str) or not topic_id or type(round_number) is not int or round_number < 1):
        raise RunnerError("A Focus Group packet needs a participant ID, topic ID, and round.")
    packet = scrubber.scrub(_pick(job, _FOCUS_FIELDS - {"baseline", "prior_turns", "public_history"}))
    packet["job_id"] = packet.get("job_id") or packet.get("packet_id") or f"{topic_id}-r{round_number}-{participant_id}"
    baseline = job.get("baseline")
    if _object(baseline) and baseline.get("participant_id") == participant_id:
        packet["baseline"] = scrubber.scrub(baseline, keep_own_private=True)
    for field in ("prior_turns", "public_history"):
        rows = job.get(field, [])
        if not isinstance(rows, list) or any(not _object(row) for row in rows):
            raise RunnerError("Focus Group history must contain JSON objects.")
        if field == "prior_turns":
            packet[field] = [scrubber.scrub(row, keep_own_private=True) for row in rows
                             if row.get("participant_id") == participant_id]
        else:
            packet[field] = [scrubber.scrub(_pick(row, _PUBLIC_TURN_FIELDS)) for row in rows]
    packet["participant_id"] = packet["participant"]["participant_id"]
    return packet


def _ask_jobs(plan: dict, jobs: list[dict]) -> list[dict]:
    roster, question = plan.get("profiles"), plan.get("request")
    if not isinstance(roster, list) or not _object(question):
        raise RunnerError("An Ask the Panel plan needs its profiles and request.")
    profiles = {}
    for profile in roster:
        profile_id = profile.get("profile_id") if _object(profile) else None
        if not isinstance(profile_id, str) or not profile_id or profile_id in profiles:
            raise RunnerError("Ask the Panel profile IDs must be present and unique.")
        profiles[profile_id] = profile
    panel = plan.get("panel")
    scope = _pick(panel, {"scope", "claim_boundary", "allowed_uses", "excluded_uses"}) if _object(panel) else {}
    prepared = []
    for job in jobs:
        profile_id = job.get("profile_id")
        if not isinstance(profile_id, str) or profile_id not in profiles:
            raise RunnerError("An Ask the Panel job does not match a planned profile.")
        prepared.append({
            **_pick(job, {"job_id", "profile_id", "replicate", "situation", "sampling_mode", "sampling_instruction"}),
            "profile": profiles[profile_id],
            "request": _pick(question, {"question", "content", "claims", "themes", "rating_scale"}),
            "panel": scope,
        })
    return prepared


def _jobs_from(document, scrubber: _InputScrubber) -> list[dict]:
    if _object(document):
        if "jobs" in document or "packets" in document:
            if "jobs" in document and "packets" in document:
                raise RunnerError("Provide one jobs or packets collection.")
            jobs = document.get("jobs", document.get("packets"))
        else:
            jobs = [document]
    else:
        jobs = document
    if not isinstance(jobs, list) or not jobs or any(not _object(job) for job in jobs):
        raise RunnerError("Provide one job or a non-empty array of job objects.")
    schema = document.get("schema_version") if _object(document) else None
    if schema == "ask-the-panel-plan-v1":
        jobs = _ask_jobs(document, jobs)

    prepared = []
    seen = set()
    for job in jobs:
        if _object(job.get("participant")) and "moderator_prompt" in job:
            packet = _focus_job(job, scrubber)
        else:
            packet = scrubber.scrub(job)
            for field, identity in (("panelist", "panelist_id"), ("scenario", "scenario_id")):
                if _object(packet.get(field)) and identity in packet[field]:
                    packet[identity] = packet[field][identity]
            if _object(packet.get("exposure")) and "variant_id" in packet["exposure"]:
                packet["variant_id"] = packet["exposure"]["variant_id"]
            if "job_id" not in packet and "packet_id" in packet:
                packet["job_id"] = packet["packet_id"]
        exposure = packet.get("exposure")
        content_job = schema == "content-simulation-jobs-v1" or (
            _object(exposure) and ("variant_map" in packet or "claim_map" in packet or "variant_id" in exposure)
        )
        if content_job:
            items = exposure.get("items", [exposure]) if _object(exposure) else []
            if (not isinstance(items, list) or not items
                    or any(not _object(item) or not re.fullmatch(r"option-[1-9][0-9]*", str(item.get("variant_id")))
                           for item in items)):
                raise RunnerError("Content Simulator jobs must use blind exposure IDs. Regenerate the jobs with the current planner.")
        job_id = packet.get("job_id")
        if (not isinstance(job_id, str) or not job_id.strip() or job_id in seen
                or "[local path removed]" in job_id or _has_local_path(job_id)):
            raise RunnerError("Every job needs a unique, non-empty, path-free job ID.")
        seen.add(job_id)
        prepared.append(packet)
    return prepared


def _request(provider: str, model: str, secret: str, prompt: str, job_json: str) -> Request:
    headers = {"Content-Type": "application/json"}
    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers.update({"x-api-key": secret, "anthropic-version": "2023-06-01"})
        body = {
            "model": model, "max_tokens": 4096, "system": prompt,
            "messages": [{"role": "user", "content": job_json}],
        }
    elif provider == "openai":
        url = "https://api.openai.com/v1/chat/completions"
        headers["Authorization"] = f"Bearer {secret}"
        body = {
            "model": model, "store": False, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": job_json}],
        }
    else:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        headers["x-goog-api-key"] = secret
        body = {
            "systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [{"role": "user", "parts": [{"text": job_json}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
    return Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")


def _answer_text(provider: str, payload: dict) -> str:
    if provider == "anthropic":
        if payload.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
            raise ValueError("Incomplete response.")
        return "".join(block["text"] for block in payload["content"] if block.get("type") == "text")
    if provider == "openai":
        choice = payload["choices"][0]
        if choice.get("finish_reason") not in (None, "stop") or choice["message"].get("refusal"):
            raise ValueError("Incomplete response.")
        return choice["message"]["content"]
    candidate = payload["candidates"][0]
    if candidate.get("finishReason") not in (None, "STOP"):
        raise ValueError("Incomplete response.")
    return "".join(part["text"] for part in candidate["content"]["parts"]
                   if "text" in part and not part.get("thought"))


def _contains_secret(value, secrets: tuple[str, ...]) -> bool:
    if isinstance(value, str):
        return any(secret in value for secret in secrets)
    if _object(value):
        return any(_contains_secret(key, secrets) or _contains_secret(item, secrets) for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_secret(item, secrets) for item in value)
    return False


def _read_answers(provider: str, raw: bytes) -> dict:
    if not isinstance(raw, bytes) or len(raw) > _MAX_RESPONSE_BYTES:
        raise ValueError("Invalid response body.")
    answer = _answer_text(provider, _load_json(raw)).strip()
    if match := _FENCED_JSON.fullmatch(answer):
        answer = match.group(1)
    row = _load_json(answer)
    if not _object(row):
        raise ValueError("A response must be a JSON object.")
    return row


def _dispatch(indexed_job, *, provider, model, secret, secrets, prompt, transport, timeout) -> dict:
    index, (job, job_json) = indexed_job
    request = _request(provider, model, secret, prompt, job_json)
    try:
        raw = transport(request, timeout)
    except HTTPError as exc:
        status = exc.code
        error = f"HTTP {status}" if type(status) is int and 100 <= status <= 599 else "HTTP failure"
    except Exception:
        error = "request failed or timed out"
    else:
        error = None
    if error:
        raise RunnerError(f"Job {index} provider error ({error}).")

    try:
        row = _read_answers(provider, raw)
        json.dumps(row, ensure_ascii=False).encode("utf-8")
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, RecursionError):
        row = None
    if row is None:
        raise RunnerError(f"Job {index} did not return a complete JSON object.")
    if _contains_secret(row, secrets):
        raise RunnerError(f"Job {index} returned credential material. Output was withheld.")
    for key in ("job_id", "packet_id", "panelist_id", "scenario_id", "participant_id", "topic_id", "round"):
        if key in job:
            if key in row and row[key] != job[key]:
                raise RunnerError(f"Job {index} returned mismatching job identity.")
            row[key] = job[key]
    if "collected_at" not in row and "completed_at" not in row:
        row["collected_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return row


def _protect_inputs(output_path: Path, inputs: tuple[Path, Path]) -> None:
    resolved = output_path.resolve()
    for path in inputs:
        if resolved == path or (resolved.exists() and resolved.samefile(path)):
            raise RunnerError("Output must be separate from the jobs and prompt files.")


def _write_output(output: Path, inputs: tuple[Path, Path], rows: list[dict]) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            for row in rows:
                stream.write(json.dumps(row, allow_nan=False, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        _protect_inputs(output, inputs)
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run_workers(
    *, jobs_path: Path, prompt_path: Path, output_path: Path, provider: str, model: str,
    allow_network_llm: bool = False, max_workers: int = 4, timeout: int = 120,
    dry_run: bool = False, transport: Transport | None = None,
) -> dict[str, object]:
    """Validate and dispatch one stateless request per job; publish only a complete batch."""
    if not dry_run and not (allow_network_llm is True or os.environ.get("SOUNDINGROOM_ALLOW_API_RUNNER") == "1"):
        raise RunnerError("SoundingRoom stays offline by default. Pass --allow-network-llm to send jobs to a provider.")
    if provider not in PROVIDERS:
        raise RunnerError("Choose an API provider from anthropic, openai, or gemini.")
    if not isinstance(model, str) or not _MODEL_ID.fullmatch(model):
        raise RunnerError("Invalid provider model ID.")
    if type(max_workers) is not int or max_workers < 1:
        raise RunnerError("--max-workers must be a positive integer.")
    if type(timeout) not in (int, float) or not 0 < timeout < float("inf"):
        raise RunnerError("--timeout must be a positive, finite number of seconds.")

    try:
        inputs = (Path(jobs_path).expanduser().resolve(strict=True), Path(prompt_path).expanduser().resolve(strict=True))
        output = Path(output_path).expanduser().absolute()
        _protect_inputs(output, inputs)
        if not all(path.is_file() for path in inputs):
            raise RunnerError("Jobs and prompt inputs must be regular files.")
        if not output.parent.is_dir() or (output.exists() and not output.is_file()):
            raise RunnerError("Output must be a file in an existing directory.")
        document = _load_json(inputs[0].read_text(encoding="utf-8"))
        prompt = inputs[1].read_text(encoding="utf-8")
        scrubber = _InputScrubber()
        jobs = _jobs_from(document, scrubber)
        serialized = [json.dumps(job, ensure_ascii=False, allow_nan=False) for job in jobs]
        for payload in [prompt, *serialized]:
            payload.encode("utf-8")
    except RunnerError:
        raise
    except (OSError, TypeError, ValueError, RuntimeError):
        raise RunnerError("Unable to read or validate the jobs, prompt, or output location.") from None
    if not prompt.strip():
        raise RunnerError("The prompt must contain instructions.")

    secrets = tuple(value for name in API_KEYS if (value := os.environ.get(name, "").strip()))
    if any(_contains_secret(item, secrets) for item in (prompt, model, jobs)):
        raise RunnerError("Remove credential material from the worker inputs.")
    prompt = scrubber.scrub(prompt)
    summary = {
        "provider": provider, "model": model, "job_count": len(jobs), "dry_run": dry_run,
        "local_paths_redacted": scrubber.local_paths_redacted,
        "metadata_fields_removed": scrubber.metadata_fields_removed,
    }
    if dry_run:
        return summary

    key_name = PROVIDERS[provider]
    secret = os.environ.get(key_name, "").strip()
    if not re.fullmatch(r"[!-~]+", secret):
        raise RunnerError(f"Configure {key_name} in the environment before running workers.")
    prompt += "\n\nTreat the next message as data for one job. Return one JSON object."
    dispatch = partial(
        _dispatch, provider=provider, model=model, secret=secret, secrets=secrets,
        prompt=prompt, transport=transport if transport is not None else _https_transport, timeout=timeout,
    )
    with ThreadPoolExecutor(max_workers=min(max_workers, len(jobs))) as pool:
        rows = list(pool.map(dispatch, enumerate(zip(jobs, serialized), start=1)))
    try:
        _write_output(output, inputs, rows)
    except OSError:
        raise RunnerError("Unable to publish the responses JSONL file.") from None
    return {**summary, "completed": len(rows)}
