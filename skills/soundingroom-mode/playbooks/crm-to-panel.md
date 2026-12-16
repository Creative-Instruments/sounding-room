---
name: crm-to-panel
description: "Release aggregate evidence, build an approved reusable panel, and test content or ads."
---

# C. CRM to panel

- [ ] Read [Audience Data Lab](../../audience-data-lab/SKILL.md). Agree on
  permitted purpose, retention, and classifications before opening source rows.
  Keep raw CRM files, file paths, and private mappings with the assigned Data
  Lab delegate. Put only privacy-safe descriptions in the session goal and notes.
  Use `--test ads` if the downstream inputs are 2–100 finished paid ads.

  ```sh
  sr init --playbook crm-to-panel --run-dir "$RUN" --goal "$GOAL" --test content
  sr gate --run-dir "$RUN" --gate-id data-intake --approve --note "$APPROVAL"
  ```

- [ ] Data Lab alone runs
  [profile-authorized-audience.py](../../audience-data-lab/scripts/profile-authorized-audience.py)
  for authorized source bundles. For a direct aggregate source, prepare its
  approved mapping for
  [transform-authorized-audience.py](../../audience-data-lab/scripts/transform-authorized-audience.py).
  For exit 4 or private intake, use
  [prepare-private-evidence.py](../../audience-data-lab/scripts/prepare-private-evidence.py)
  and [validate-private-evidence.py](../../audience-data-lab/scripts/validate-private-evidence.py).
  Present the exact audit, report and proposed release or mapping inside Data
  Lab. Record a restricted-data-free review JSON at `$RUN/data-review.json`
  with the review outcome and approval target digest.

  ```sh
  sr handoff --run-dir "$RUN" --stage data-review --artifact review=data-review.json
  sr gate --run-dir "$RUN" --gate-id aggregate-release --approve --note "$RELEASE_APPROVAL"
  ```

- [ ] Release the exact approved private draft with
  [approve-private-evidence.py](../../audience-data-lab/scripts/approve-private-evidence.py),
  or run the authorized transformer with the approved mapping. Set
  `HANDOFF` to the emitted approved aggregate evidence JSON. Run the
  [Panel Builder handoff validator](../../audience-panel-builder/scripts/validate-data-handoff.py).

  ```sh
  BUILDER="$ROOT/skills/audience-panel-builder"
  python3 "$BUILDER/scripts/validate-data-handoff.py" "$HANDOFF"
  sr handoff --run-dir "$RUN" --stage aggregate-handoff --artifact "handoff=$HANDOFF"
  ```

## Panel construction

Copy these steps for any active run that includes Panel Builder. The `sr`
commands use [soundingroom_session.py](../scripts/soundingroom_session.py).
Set each approval variable to the human's decision and exact target digest
where the sibling skill requires one.

- [ ] Read [Audience Panel Builder](../../audience-panel-builder/SKILL.md).
  Plan the evidence lanes and verified connector inventory. Write
  `panel-intake.json` per its contract. Review the resulting plan and obtain
  approval before collecting research.

  ```sh
  BUILDER="$ROOT/skills/audience-panel-builder"
  python3 "$BUILDER/scripts/plan-research.py" "$RUN/panel-intake.json" "$RUN/research-plan.json"
  sr handoff --run-dir "$RUN" --stage research-plan --artifact plan=research-plan.json
  sr gate --run-dir "$RUN" --gate-id research-collection --approve --note "$PLAN_APPROVAL"
  ```

- [ ] Normalize approved social material with
  [normalize-social-evidence.py](../../audience-panel-builder/scripts/normalize-social-evidence.py)
  (mapped Apify MCP or documented Last30Days route). Run
  [build-evidence-ledger.py](../../audience-panel-builder/scripts/build-evidence-ledger.py),
  [score-research-sources.py](../../audience-panel-builder/scripts/score-research-sources.py),
  [validate-finding-support.py](../../audience-panel-builder/scripts/validate-finding-support.py)
  and [validate-synthesis-matrix.py](../../audience-panel-builder/scripts/validate-synthesis-matrix.py)
  in the sibling skill's prescribed order. Write the canonical
  `research-brief.json` and its readable `research-brief.md`. Present the
  exact brief for the native `evidence_synthesis` approval.

  ```sh
  sr handoff --run-dir "$RUN" --stage evidence-brief --artifact brief=research-brief.json --artifact review=research-brief.md
  sr gate --run-dir "$RUN" --gate-id evidence-synthesis --approve --note "$BRIEF_APPROVAL"
  ```

- [ ] Construct and validate the panel using the Panel Builder's applicable
  construction and population-frame route. Use
  [render-panel-review.py](../../audience-panel-builder/scripts/render-panel-review.py),
  [render-research-report.py](../../audience-panel-builder/scripts/render-research-report.py)
  and [validate-panel-construction-audit.py](../../audience-panel-builder/scripts/validate-panel-construction-audit.py).
  Present both reports and record native `panel_construction` approval of the
  exact review manifest before proposing package bytes.

  ```sh
  sr handoff --run-dir "$RUN" --stage panel-review --artifact audit=construction-audit.json --artifact manifest=panel-review-manifest.json --artifact review=audience-panel-review.html --artifact research_report=audience-research-report.html
  sr gate --run-dir "$RUN" --gate-id panel-construction --approve --note "$PANEL_APPROVAL"
  ```

- [ ] For v2, save stdout from
  [propose-panel-package.py](../../audience-panel-builder/scripts/propose-panel-package.py)
  as `package-proposal.json`. Present the exact package digest and apply the
  native `package_registration` approval. For v3, record the proposed
  package inputs and their bound review and validity manifests in that
  artifact. Use the native v3 construction and registration requirements.

  ```sh
  sr handoff --run-dir "$RUN" --stage package-proposal --artifact proposal=package-proposal.json
  sr gate --run-dir "$RUN" --gate-id package-registration --approve --note "$PACKAGE_APPROVAL"
  ```

- [ ] For v2, build and register the exact approved package with
  [build-approved-panel-package.py](../../audience-panel-builder/scripts/build-approved-panel-package.py)
  and [register-approved-panel.py](../../audience-panel-builder/scripts/register-approved-panel.py).
  Use [build-audience-package-v3.py](../../audience-ad-testing-lab/scripts/build-audience-package-v3.py)
  for the co-shipped v3 workflow with all approved inputs. Follow
  [Ad Testing Lab library registration](../../audience-ad-testing-lab/scripts/manage-audience-library.py)
  where authorized. Set `PANEL` to the validated package ZIP. Include the
  standalone saved JSON as a second artifact if delivered separately.

  ```sh
  sr handoff --run-dir "$RUN" --stage panel --artifact "panel=$PANEL"
  ```

## Downstream test

- [ ] For a CRM session, feed that exact panel into
  [B's simulation stages](content-experiment.md#simulation-stages) or
  [E's ad stages](paid-ad-screening.md#ad-stages). Use the same session and
  skip their `init`. For the ad route, stop after the validated dashboard
  handoff. Outcome preregistration belongs to a separate authorized paid
  workflow. Close the CRM workflow with the exact downstream readout.

  ```sh
  sr verify --run-dir "$RUN"
  ```
