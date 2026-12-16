#!/usr/bin/env python3
"""Rake synthetic US consumer profiles to supplied Census or ACS margins."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

SCOPE = (
    "Broad US consumer reference only. NVIDIA excludes personas geared to enterprise "
    "clients such as finance and healthcare from Nemotron-Personas-USA. For niche B2B "
    "buying committees, use Audience Panel Builder research and prepare_transcript_voicebank.py."
)
LIMITATION = (
    "Marginal balance alone cannot establish the joint distribution, real audience "
    "behavior, or predictive validity. Effective sample size describes weight concentration "
    "in this synthetic pool."
)
DATASET = "https://huggingface.co/datasets/nvidia/Nemotron-Personas-USA"
REGIONS = {
    "Northeast": "CT:Connecticut|ME:Maine|MA:Massachusetts|NH:New Hampshire|RI:Rhode Island|"
                 "VT:Vermont|NJ:New Jersey|NY:New York|PA:Pennsylvania",
    "Midwest": "IL:Illinois|IN:Indiana|MI:Michigan|OH:Ohio|WI:Wisconsin|IA:Iowa|KS:Kansas|"
               "MN:Minnesota|MO:Missouri|NE:Nebraska|ND:North Dakota|SD:South Dakota",
    "South": "DE:Delaware|DC:District of Columbia|FL:Florida|GA:Georgia|MD:Maryland|"
             "NC:North Carolina|SC:South Carolina|VA:Virginia|WV:West Virginia|AL:Alabama|"
             "KY:Kentucky|MS:Mississippi|TN:Tennessee|AR:Arkansas|LA:Louisiana|"
             "OK:Oklahoma|TX:Texas",
    "West": "AZ:Arizona|CO:Colorado|ID:Idaho|MT:Montana|NV:Nevada|NM:New Mexico|"
            "UT:Utah|WY:Wyoming|AK:Alaska|CA:California|HI:Hawaii|OR:Oregon|WA:Washington",
}
STATES = {}
for region, states in REGIONS.items():
    for state in states.split("|"):
        abbrev, name = state.split(":")
        STATES[abbrev.lower()] = STATES[name.lower()] = (abbrev, name.lower(), region)

NEMOTRON_DIMENSIONS = {"age", "age_band", "region", "state", "occupation", "education", "sex"}


class RakingError(ValueError):
    """Input or data source cannot be raked."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def invalid(message):
    return RakingError("invalid_input", message)


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def normalize_marginals(document):
    if not isinstance(document, dict) or not document:
        raise invalid("Targets need a nonempty marginals object.")
    targets = {}
    for dimension, cells in document.items():
        if not isinstance(dimension, str) or not dimension.strip() or not isinstance(cells, dict) or not cells:
            raise invalid("Each marginal needs a dimension name and at least one target cell.")
        if any(
            not isinstance(label, str) or not label.strip()
            or not finite_number(value) or value < 0 for label, value in cells.items()
        ):
            raise invalid("Target cell names must be nonempty and values must be finite and nonnegative.")
        largest = max(cells.values())
        if largest <= 0:
            raise invalid("Every marginal needs positive target mass.")
        scaled = {label: value / largest for label, value in cells.items()}
        total = math.fsum(scaled.values())
        normalized = {label: value / total for label, value in scaled.items()}
        if any(cells[label] > 0 and value == 0 for label, value in normalized.items()):
            raise invalid("Target cell sizes exceed the supported numeric range.")
        targets[dimension] = normalized
    return targets


def validate_pool(document, targets):
    if isinstance(document, dict) and len(document) == 1 and document.keys() & {"profiles", "segments"}:
        document = next(iter(document.values()))
    if not isinstance(document, list) or not document:
        raise invalid("Supply a nonempty profiles or segments array.")
    ids = set()
    for row in document:
        if not isinstance(row, dict):
            raise invalid("Every sample must be a profile or segment object.")
        profile_id = row.get("id")
        if not isinstance(profile_id, str) or not profile_id.strip() or profile_id in ids:
            raise invalid("Every profile or segment must have a unique nonempty string id.")
        ids.add(profile_id)
        attributes = row.get("attributes")
        if not isinstance(attributes, dict) or any(
            not isinstance(attributes.get(dimension), str) or attributes[dimension] not in cells
            for dimension, cells in targets.items()
        ):
            raise invalid("Each profile or segment needs a target cell label for every marginal.")
        count = row.get("member_count", 1)
        base = row.get("base_weight", count)
        if type(count) is not int or not finite_number(count) or count < 1:
            raise invalid("member_count must be a positive integer.")
        if not finite_number(base) or base <= 0:
            raise invalid("base_weight must be finite and positive.")
    return document


def fit_ipf(pool_document, marginal_document, *, tolerance=1e-8, max_iterations=500,
            min_cell_count=5):
    if not finite_number(tolerance) or not 0 < tolerance < 1:
        raise invalid("Tolerance must be finite and between zero and one.")
    if type(max_iterations) is not int or max_iterations < 1:
        raise invalid("max_iterations must be a positive integer.")
    if type(min_cell_count) is not int or min_cell_count < 1:
        raise invalid("min_cell_count must be a positive integer.")
    targets = normalize_marginals(marginal_document)
    pool = validate_pool(pool_document, targets)
    members = [row.get("member_count", 1) for row in pool]
    base = [row.get("base_weight", count) for row, count in zip(pool, members)]

    eligible = [
        all(cells[row["attributes"][dimension]] > 0 for dimension, cells in targets.items())
        for row in pool
    ]
    buckets = {dimension: {label: [] for label in cells} for dimension, cells in targets.items()}
    for index, row in enumerate(pool):
        if eligible[index]:
            for dimension in targets:
                buckets[dimension][row["attributes"][dimension]].append(index)

    diagnostics = []
    empty = False
    for dimension, cells in targets.items():
        for label, share in cells.items():
            if share == 0:
                continue
            count = sum(members[index] for index in buckets[dimension][label])
            if count < min_cell_count:
                empty |= count == 0
                diagnostics.append({
                    "code": "empty_target_cell" if count == 0 else "under_covered_target_cell",
                    "dimension": dimension, "cell": label, "candidate_members": count,
                    "target_share": share,
                })
    result = {
        "schema_version": "consumer-panel-raking-v1",
        "metadata": {"scope": SCOPE, "limitation": LIMITATION},
        "status": "infeasible" if empty else "not_converged",
        "converged": False,
        "iterations": 0,
        "tolerance": tolerance,
        "max_marginal_error": None,
        "effective_sample_size": None,
        "pool_member_count": sum(members),
        "pool_row_count": len(pool),
        "targets": targets,
        "achieved_marginals": None,
        "weights": None,
        "warnings": diagnostics,
    }
    if empty:
        return result

    largest_base = max(weight for weight, keep in zip(base, eligible) if keep)
    weights = [weight / largest_base if keep else 0.0 for weight, keep in zip(base, eligible)]
    if any(keep and weight == 0 for keep, weight in zip(eligible, weights)):
        raise invalid("Base weights exceed the supported numeric range.")
    total = math.fsum(weights)
    weights = [weight / total for weight in weights]

    def measure():
        achieved = {
            dimension: {
                label: math.fsum(weights[index] for index in indexes)
                for label, indexes in cells.items()
            }
            for dimension, cells in buckets.items()
        }
        error = max(
            abs(share - achieved[dimension][label])
            for dimension, cells in targets.items() for label, share in cells.items()
        )
        result.update(achieved_marginals=achieved, max_marginal_error=error)
        return error

    error = measure()
    for iteration in range(1, max_iterations + 1):
        if error < tolerance:
            break
        for dimension, cells in targets.items():
            for label, desired in cells.items():
                if desired == 0:
                    continue
                indexes = buckets[dimension][label]
                current = math.fsum(weights[index] for index in indexes)
                if current == 0:
                    diagnostics.append({"code": "numeric_cell_collapse", "dimension": dimension, "cell": label})
                    return result
                for index in indexes:
                    weights[index] = (weights[index] / current) * desired
        result["iterations"] = iteration
        error = measure()

    if error >= tolerance:
        diagnostics.append({"code": "ipf_iteration_limit", "message": "Check for incompatible target margins or sparse joint support."})
        return result

    # Each member of a summarized segment receives an equal share of its weight.
    total_weight = math.fsum(weights)
    squared_member_weights = math.fsum(weight * (weight / count) for weight, count in zip(weights, members))
    ess = total_weight ** 2 / squared_member_weights
    if ess < 0.5 * sum(members):
        diagnostics.append({"code": "low_effective_sample_size"})
    result.update(
        status="converged", converged=True, effective_sample_size=ess,
        weights=[
            {"id": row["id"], "member_count": count, "weight": weight,
             "attributes": {dimension: row["attributes"][dimension] for dimension in targets}}
            for row, weight, count in zip(pool, weights, members)
        ],
    )
    return result


def age_intervals(labels):
    intervals = {}
    for label in labels:
        match = re.fullmatch(r"([0-9]{1,3})(?:-([0-9]{1,3})|(\+))", label)
        if not match:
            raise invalid("Parquet age_band labels need inclusive ranges such as 25-34 or 65+.")
        low = int(match[1])
        high = int(match[2]) if match[2] else math.inf
        if high < low or any(low <= end and start <= high for start, end in intervals.values()):
            raise invalid("Parquet age_band labels must be nonoverlapping inclusive ranges.")
        intervals[label] = (low, high)
    return intervals


def load_nemotron(args, targets):
    try:
        import duckdb
    except ImportError as exc:
        raise RakingError(
            "duckdb_required",
            "Install the optional dependency with python3 -m pip install duckdb, "
            "or supply a local JSON pool with --pool.",
        ) from exc

    parquet = args.nemotron_parquet
    if parquet.suffix.lower() != ".parquet" or not parquet.is_file():
        raise invalid("--nemotron-parquet requires an existing local .parquet file.")
    if set(targets) - NEMOTRON_DIMENSIONS:
        raise invalid(
            "Parquet supports age, age_band, region, state, occupation, education, and sex. "
            "Nemotron has no income field. Use --pool for other dimensions."
        )
    if args.sample_size < 1 or not -(2**63) <= args.seed < 2**63:
        raise invalid("Parquet sampling needs a positive sample size and a signed 64-bit seed.")
    if any(age is not None and age < 0 for age in (args.min_age, args.max_age)) or (
        args.min_age is not None and args.max_age is not None and args.min_age > args.max_age
    ):
        raise invalid("Age bounds must be nonnegative and ordered.")

    clauses = []
    parameters = [str(parquet.resolve())]
    state_keys = set()
    for state in args.state:
        found = STATES.get(state.strip().casefold())
        if found is None:
            raise invalid("State filters need a US state or District of Columbia name or abbreviation.")
        state_keys.update((found[0].lower(), found[1]))
    if state_keys:
        clauses.append("lower(trim(state)) IN (" + ", ".join("?" for _ in state_keys) + ")")
        parameters.extend(sorted(state_keys))
    for bound, operator in ((args.min_age, ">="), (args.max_age, "<=")):
        if bound is not None:
            clauses.append(f"age {operator} ?")
            parameters.append(bound)
    if args.occupation:
        clauses.append("contains(lower(occupation), ?)")
        parameters.append(args.occupation.strip().lower())

    intervals = age_intervals(targets.get("age_band", {}))
    query = "SELECT uuid, persona, age, state, occupation, education_level, sex FROM read_parquet(?)"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY hash(uuid, ?), uuid LIMIT ?"
    parameters.extend((args.seed, args.sample_size))
    try:
        with duckdb.connect(config={"autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as db:
            rows = db.execute(query, parameters).fetchall()
    except duckdb.Error as exc:
        raise RakingError(
            "parquet_read_error", "Could not read the local Parquet file with the Nemotron-Personas-USA schema."
        ) from exc
    if not rows:
        raise RakingError("empty_pool", "No Nemotron rows matched the requested filters.")

    pool = []
    unmapped = {"age": 0, "state": 0}
    dropped = 0
    for uid, persona, age, state, occupation, education, sex in rows:
        abbrev, _, region = STATES.get(str(state).strip().casefold(), (None, None, None))
        age_band = next((label for label, (lo, hi) in intervals.items()
                         if age is not None and lo <= age <= hi), None)
        values = {
            "age": str(age), "age_band": age_band, "region": region, "state": abbrev,
            "occupation": occupation, "education": education, "sex": sex,
        }
        invalid_age = ("age" in targets and values["age"] not in targets["age"]
                       or "age_band" in targets and age_band is None)
        invalid_state = ("state" in targets and abbrev not in targets["state"]
                         or "region" in targets and region not in targets["region"])
        if invalid_age or invalid_state:
            unmapped["age"] += int(invalid_age)
            unmapped["state"] += int(invalid_state)
            dropped += 1
            continue
        pool.append({
            "id": uid,
            "attributes": {dimension: values[dimension] for dimension in targets},
            "synthetic_seed": persona,
        })
    if not pool:
        raise RakingError("empty_pool", f"All {dropped} sampled Nemotron rows fell outside the age or geography targets.")
    return pool, {"sampled_rows": len(rows), "dropped_rows": dropped, "unmapped_rows": unmapped}


def read_json(input_path):
    try:
        return json.loads(input_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise invalid("Could not read the requested UTF-8 JSON input.") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    pool_group = parser.add_mutually_exclusive_group(required=True)
    pool_group.add_argument("--pool", type=Path, help="Candidate profiles or segments as JSON")
    pool_group.add_argument("--nemotron-parquet", type=Path, help="Local NVIDIA Nemotron-Personas-USA file")
    parser.add_argument("--targets", type=Path, required=True, help="JSON file with Census or ACS marginals")
    parser.add_argument("--output", type=Path, help="New JSON output file. Defaults to stdout.")
    parser.add_argument("--tolerance", type=float, default=1e-8)
    parser.add_argument("--max-iterations", type=int, default=500)
    parser.add_argument("--min-cell-count", type=int, default=5)
    sample = parser.add_argument_group("Optional local Nemotron sampling")
    sample.add_argument("--state", action="append", default=[], help="US state filter; repeat to include more")
    sample.add_argument("--min-age", type=int)
    sample.add_argument("--max-age", type=int)
    sample.add_argument("--occupation", help="Case-insensitive substring of occupation")
    sample.add_argument("--sample-size", type=int, default=1000)
    sample.add_argument("--seed", type=int, default=17)
    args = parser.parse_args(argv)

    try:
        document = read_json(args.targets)
        if not isinstance(document, dict) or document.keys() - {"marginals", "target_reference"}:
            raise invalid("Targets need a marginals object and may include a target_reference string.")
        targets = normalize_marginals(document.get("marginals"))
        reference = document.get("target_reference")
        if reference is not None and (not isinstance(reference, str) or not reference.strip()):
            raise invalid("target_reference must be a nonempty string when supplied.")
        if args.nemotron_parquet:
            pool, sampling_diagnostics = load_nemotron(args, targets)
        else:
            if args.state or any(x is not None for x in (args.min_age, args.max_age, args.occupation)):
                raise invalid("Geography, age, and occupation filters require --nemotron-parquet.")
            pool = read_json(args.pool)
        result = fit_ipf(
            pool, document["marginals"], tolerance=args.tolerance,
            max_iterations=args.max_iterations, min_cell_count=args.min_cell_count,
        )
        result["metadata"]["target_reference"] = reference
        if reference is None:
            result["warnings"].append({"code": "target_reference_missing"})
        if args.nemotron_parquet:
            result["metadata"]["seed_source"] = {
                "dataset": "NVIDIA Nemotron-Personas-USA", "url": DATASET, "license": "CC BY 4.0",
                "changes": "Filtered, sampled, grouped into requested target cells, and raked",
                "sample_size_requested": args.sample_size, "seed": args.seed,
                **sampling_diagnostics,
            }
            if result["converged"]:
                for weighted, row in zip(result["weights"], pool):
                    weighted["synthetic_seed"] = row["synthetic_seed"]

        payload = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
        if args.output:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=args.output.parent, prefix=".consumer-raking-",
            ) as handle:
                handle.write(payload + "\n")
                handle.flush()
                os.link(handle.name, args.output)
        else:
            print(payload)
        return 0 if result["converged"] else 2
    except RakingError as exc:
        error = {"code": exc.code, "message": str(exc)}
    except (OSError, ValueError, OverflowError):
        error = {"code": "raking_io_or_numeric_error", "message": "Could not complete raking or write a new output file."}
    print(json.dumps({"error": error, "metadata": {"scope": SCOPE, "limitation": LIMITATION}}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
