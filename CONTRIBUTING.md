# Contributing

SoundingRoom is a ten-skill plugin maintained by Creative Instruments. Preserve each skill’s runtime contracts, immutable package formats, and the co-shipped release manifest.

## Development setup

- Python 3.11+
- NumPy and SciPy for screening
- OpenPyXL for private-data and outcome spreadsheet support
- An Agent Skills-compatible runtime for full workflow testing

Install the core validation dependencies from the repository root:

```bash
python3 -m pip install \
  -r skills/audience-ad-testing-lab/requirements-screening.txt \
  -r skills/audience-data-lab/requirements-private-data.txt \
  -r skills/real-world-outcome-data-prep/requirements-outcome-data-prep.txt
```

Use a virtual environment. Concordia power mode has a separate [optional dependency set](skills/crisis-simulator/references/concordia-engine.md).

## Repository boundaries

- Runtime instructions and code live under `skills/`.
- Public user documentation lives under `docs/`; private implementation history remains outside this repository.
- Conformance tests live under `conformance/`.
- Private input data, proprietary calibration data, optimizer history, and person-level evidence remain outside the repository.
- Do not add maintainer-specific absolute paths to public files.

## Public validation

Pull-request CI runs the closed partitions below. Run the same set locally before you open a pull request:

```bash
python3 conformance/ci_fast_validation.py verify-inventory
python3 conformance/ci_fast_validation.py run workflow-contracts
python3 conformance/ci_fast_validation.py run smoke
python3 conformance/ci_fast_validation.py run sounding-room-skills
python3 conformance/ci_fast_validation.py run documentation-and-methods
python3 conformance/ci_fast_validation.py run task9-runtime
python3 conformance/ci_fast_validation.py run tier4-review
python3 conformance/ci_fast_validation.py run tier4-library
python3 conformance/ci_fast_validation.py run outcome-release
```

The version-tag workflow runs the calibration partitions. Those partitions, plus the modules listed as full-conformance-only in `conformance/ci_fast_validation.py`, need the sealed Linux sandbox or stay outside pull-request CI. Run the complete discover for runtime changes:

```bash
python3 -m unittest discover -s conformance -p 'test_*.py' -v
```

Dashboard changes also require:

```bash
python3 skills/audience-ad-testing-lab/scripts/validate-dashboard.py \
  skills/audience-ad-testing-lab/assets/dashboard-template.html \
  --allow-placeholders
```

## Release identity

Any operational byte change requires regeneration of the co-shipped runtime release manifest before CI can pass. The root `README.md` is a public landing page rather than an operational runtime surface, so README-only edits use the public-documentation checks and do not require manifest regeneration. Use the repository generator rather than editing the manifest manually.

See [Development and release](docs/maintainers/development-and-release.md) for the current command and release checklist.

## Documentation changes

- Root and per-skill READMEs summarize and link; canonical detail belongs in one guide, concept page, or reference.
- Check all relative links and images.
- Audit volatile claims against current `SKILL.md` and runtime policies.
- Distinguish v3 behavior from frozen v2 compatibility.
- Never call synthetic executions people, customers, consumers, respondents, or a market sample.
- Never publish private or unsupported example material.

## Pull requests

Explain what changed, why, user impact, validation, and any release-manifest update. Required CI must pass before merge.
