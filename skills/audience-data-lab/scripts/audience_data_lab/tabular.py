"""Local-only CSV and JSONL loading without row persistence."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import io

from .common import ContractError, io_error_reason, sha256_bytes


def load_rows(path_value: str | Path) -> tuple[list[str], list[dict[str, Any]]]:
    columns, rows, _digest = load_rows_and_digest(path_value)
    return columns, rows


def load_rows_and_digest(path_value: str | Path) -> tuple[list[str], list[dict[str, Any]], str]:
    path = Path(path_value)
    suffix = path.suffix.casefold()
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ContractError(
            "could not read private tabular input as "
            f"{suffix or 'an unknown format'}: {io_error_reason(exc)}"
        ) from None
    return (*_parse_rows(data, suffix), sha256_bytes(data))


def _parse_rows(data: bytes, suffix: str) -> tuple[list[str], list[dict[str, Any]]]:
    try:
        if suffix == ".csv":
            reader = csv.DictReader(io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline=""))
            if reader.fieldnames is None:
                raise ContractError("input CSV must contain a header row")
            columns = [str(item) for item in reader.fieldnames]
            if len(columns) != len(set(columns)):
                raise ContractError("input CSV contains duplicate column names")
            rows = [dict(row) for row in reader]
        elif suffix in {".jsonl", ".ndjson"}:
            text = data.decode("utf-8")
            rows = []
            columns = []
            for line_number, line in enumerate(text.splitlines(), start=1):
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ContractError(
                        f"input JSONL line {line_number} is invalid JSON"
                    ) from exc
                if not isinstance(item, dict):
                    raise ContractError(
                        f"input JSONL line {line_number} must be an object"
                    )
                if not columns:
                    columns = [str(key) for key in item]
                elif set(item) != set(columns):
                    raise ContractError(
                        f"input JSONL line {line_number} has a different schema"
                    )
                rows.append(dict(item))
        else:
            raise ContractError("input must be .csv, .jsonl, or .ndjson")
    except ContractError:
        raise
    except UnicodeError as exc:
        raise ContractError(
            "could not read private tabular input as "
            f"{suffix or 'an unknown format'}: invalid UTF-8"
        ) from exc
    if not columns:
        raise ContractError("input must contain at least one column")
    if not rows:
        raise ContractError("input must contain at least one data row")
    return columns, rows


def is_missing(value: Any) -> bool:
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def as_float(value: Any) -> float | None:
    if is_missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
