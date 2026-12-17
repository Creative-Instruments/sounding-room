# Development and release

This page is for maintainers of SoundingRoom in `Creative-Instruments/sounding-room`. Product users should start at the [documentation home](../README.md).

## Checkout discipline

Develop on an isolated branch and worktree. The installed live checkout is a runtime source, not a scratch directory. Preserve unrelated dirty work in every repository.

All ten SoundingRoom skills share one verified portable runtime even though users invoke them as separate skills. Use the plugin manager's installed copy or one deliberate local checkout. The runtime guard rejects stale, modified, or incomplete release bytes before Real-World Outcome Validation handoffs or other protected operations.

## Dependencies

Use a virtual environment and install only the declared dependency sets needed for the selected tests:

```bash
python3 -m pip install \
  -r skills/audience-ad-testing-lab/requirements-screening.txt \
  -r skills/audience-data-lab/requirements-private-data.txt \
  -r skills/real-world-outcome-data-prep/requirements-outcome-data-prep.txt
```

## Change-specific validation

### Documentation and package surfaces

```bash
python3 -m unittest \
  conformance.test_public_documentation \
  conformance.test_package -v
```

### Audience panel construction

```bash
python3 -m unittest conformance.test_audience_panel_builder -v
```

### Dashboard

```bash
python3 -m unittest conformance.test_dashboard -v
python3 skills/audience-ad-testing-lab/scripts/validate-dashboard.py \
  skills/audience-ad-testing-lab/assets/dashboard-template.html \
  --allow-placeholders
```

### Complete suite

```bash
python3 -m unittest discover -s conformance -p 'test_*.py' -v
```

## Release manifest

The runtime release manifest binds the shipped operational tree. Public-documentation checks cover the root `README.md`. Gemini's local `.gemini-extension-install.json` records how the client installed the extension and is excluded from the release identity. Regenerate the manifest after all intended operational changes are complete:

```bash
PYTHONPATH=skills/real-world-outcome-data-prep/scripts \
  python3 skills/real-world-outcome-data-prep/scripts/generate-runtime-release-manifest.py \
  --plugin-root . \
  --output skills/real-world-outcome-data-prep/references/runtime-release-manifest.json
```

Never hand-edit the manifest. After regeneration, run the runtime-guard and package tests that authenticate it.

## Downloadable plugin archive

Build the same deterministic ZIP that the tag workflow publishes to GitHub Releases:

```bash
python3 .github/scripts/build_release_package.py
```

The builder writes `dist/sounding-room-plugin.zip`. Use `--output-dir` to build elsewhere. The ZIP includes all ten skills, the SoundingRoom agent, the Claude, Codex, and Gemini manifests, the co-shipped runtime manifest, attribution files, and the public README. The builder checks file hashes and the 50 MB upload limit.

## CI

Fast validation on pull requests and `main` runs `workflow-contracts`, `smoke`, `sounding-room-skills`, `documentation-and-methods`, `task9-runtime`, `tier4-review`, `tier4-library`, and `outcome-release`, plus the release package and CLI install checks. The version-tag workflow checks that manifests already match the tagged commit, then runs `outcome-release`, `calibration-contracts-and-lifecycle`, `calibration-engine-and-evaluation`, and `sounding-room-skills` before building the release. Calibration modules need the sealed Linux sandbox from the private-stage setup action. The full-conformance workflow discovers all test modules, including the modules listed as full-conformance-only in `conformance/ci_fast_validation.py`.

List the closed partitions and run any one locally:

```bash
python3 conformance/ci_fast_validation.py --list-partitions
python3 conformance/ci_fast_validation.py verify-inventory
python3 conformance/ci_fast_validation.py verify-release-identity
python3 conformance/ci_fast_validation.py run sounding-room-skills
python3 conformance/ci_fast_validation.py run documentation-and-methods
python3 conformance/run_plugin_install_smoke.py --clients claude codex gemini
```

Release identity checks require the SoundingRoom Git origin or an extracted release package. The sealed private-stage setup action provides the Linux sandbox dependencies for the release gates.

## Documentation maintenance

Each public fact has one canonical owner:

- user steps: `docs/guides/`;
- meaning and boundaries: `docs/concepts/`;
- volatile methods, outputs, and privacy rules: `docs/reference/`;
- technical runtime authority: `skills/*/SKILL.md` and bundled contracts.

Root and per-skill READMEs remain navigational. When runtime behavior changes, update the canonical public owner and link summaries rather than copying exact thresholds into multiple files.

## Merge and deployment

1. Rebase or merge current `origin/main` before final validation.
2. Regenerate the release manifest from the final tree.
3. Push and open a ready PR with validation evidence.
4. Wait for every required check.
5. Merge only when GitHub reports the PR clean and conflict-free.
6. Fast-forward the canonical live runtime checkout.
