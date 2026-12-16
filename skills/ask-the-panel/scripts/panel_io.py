"""Small JSON and validation helpers shared by the Ask the Panel CLIs."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def mapping(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a JSON object")
    return value


def array(value, field):
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a JSON array")
    return value


def string(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def by_id(rows, key, field):
    indexed = {}
    for index, row in enumerate(array(rows, field)):
        label = f"{field}[{index}]"
        row = mapping(row, label)
        identifier = string(row.get(key), f"{label}.{key}")
        if identifier in indexed:
            raise ValueError(f"{field} contains duplicate {key} {identifier!r}")
        indexed[identifier] = row
    return indexed


def reject_constant(value):
    raise ValueError(f"{value} is not a valid JSON number")


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def parse_json(data):
    return json.loads(
        data, parse_constant=reject_constant, object_pairs_hook=reject_duplicate_keys
    )


def read_json(source):
    return parse_json(Path(source).read_text(encoding="utf-8-sig"))


def write_text(destination, content):
    destination = Path(destination)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_json(destination, value):
    write_text(
        destination,
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
    )
