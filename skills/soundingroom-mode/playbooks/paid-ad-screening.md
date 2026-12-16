---
name: paid-ad-screening
description: "Screen finished paid ads, validate the dashboard, and seal an aggregate outcome study."
---

# E. Paid ad screening

- [ ] **Step 1: Check for an existing saved panel.** Use the user's panel path
  or run `sr doctor --search-dir "$WORKSPACE"` with the helper in
  [SoundingRoom Mode](../SKILL.md). If an approved panel fits the audience
  and permits the study and validation, set `PANEL` to the exact package
  and reuse it. If none fits, run
  [`audience-panel-builder`](../../audience-panel-builder/SKILL.md) first.
  Initialize without `--panel "$PANEL"` to include the
  [panel construction stages](crm-to-panel.md#panel-construction), then
  complete those stages before planning the ad test.
- [ ] Only use a provisional audience if the user explicitly asks to skip
  research for a rough gut check. Route that request directly to
  [Ad Testing Lab's run-local provisional workflow](../../audience-ad-testing-lab/SKILL.md)
  and label it a **provisional, ungrounded scratchpad audience** at the ad plan
  approval gate. The paid-ad session requires an approved reusable panel.
- [ ] Read [Ad Testing Lab](../../audience-ad-testing-lab/SKILL.md) and
  [Real-World Outcome Data Prep](../../real-world-outcome-data-prep/SKILL.md).
  Confirm 2–100 finished ads and inspectable imagery. Use
  [soundingroom_session.py](../scripts/soundingroom_session.py) via `sr`.
  If outcome prep requires a verified release, check the runtime before
  scheduling the study seal.

  ```sh
  sr init --playbook paid-ad-screening --run-dir "$RUN" --goal "$GOAL" --panel "$PANEL"
  ```

## Ad stages

- [ ] Resolve the audience into a run snapshot with a fresh ad-run directory.
  Build and validate the version-matched study plan. For 2–6 ads, follow
  complete exposure planning. For 7–100, use
  [plan-large-library.py](../../audience-ad-testing-lab/scripts/plan-large-library.py)
  after the burden pilot passes. Resolve or report a split requirement through
  the sibling skill.

  ```sh
  AD="$ROOT/skills/audience-ad-testing-lab"
  ADS="$RUN/ad-test"
  python3 "$AD/scripts/manage-audience-library.py" resolve "$RUN/audience-intake.json" "$RUN/study-scope.json" "$ADS"
  sr handoff --run-dir "$RUN" --stage ad-plan --artifact plan=ad-test/study-manifest.json
  ```

- [ ] Present the frozen plan and per-format intended attention targets to the
  human. Include grounded profiles, planned isolated jobs, minimum usable
  feedback and model-call range. Record native approval and this run gate.
  Preserve the approved plan bytes. If the native manifest needs an approval
  envelope, give that envelope a separate path.

  ```sh
  sr gate --run-dir "$RUN" --gate-id ad-plan --approve --note "$PLAN_APPROVAL"
  ```

- [ ] Produce jobs with
  [prepare-panel-jobs.py](../../audience-ad-testing-lab/scripts/prepare-panel-jobs.py)
  and run [validate-panel-run.py](../../audience-ad-testing-lab/scripts/validate-panel-run.py)
  with the exact resolution and dispatch authority. Dispatch validated blind
  jobs via the sibling's supported worker route. Run
  [aggregate-screening.py](../../audience-ad-testing-lab/scripts/aggregate-screening.py)
  `screening` with the recovery configuration for the exact method; run
  `boundary` when the approved partial-exposure plan requires it.
  Capture the deterministic roster presentation in `finalist-proposal.json`
  with its native `awaiting_approval` status. If the model leaves the cut
  unresolved, report it and use only an explicit, skill-supported override.

  ```sh
  sr handoff --run-dir "$RUN" --stage screening --artifact results=ad-test/screening-model-results.json --artifact finalists=ad-test/finalist-proposal.json
  sr gate --run-dir "$RUN" --gate-id finalist-approval --approve --note "$FINALIST_APPROVAL"
  ```

- [ ] Record the native approval in its required artifact. Collect the
  approved finalist reviews in fresh contexts and run `aggregate-screening.py
  finalists` with the exact approval, manifest, jobs, responses, and any
  boundary result. After approval, use
  [run-sum-saliency.py](../../audience-ad-testing-lab/scripts/run-sum-saliency.py)
  with `--img-path`, `--output-dir`, and `--condition` or import
  skill-validated SUM evidence for every inspectable representation. Bind
  original and overlay hashes in `saliency-index.json`. Copy-only studies
  omit saliency. Keep accepted lineage files and native approval available to
  the dashboard validator. Register any saliency index as `saliency_index`.
  Keep those materials outside worker prompts.

  ```sh
  python3 "$AD/scripts/render-dashboard.py" --run-dir "$ADS" --output "$ADS/dashboard.html"
  sr handoff --run-dir "$RUN" --stage finalists --artifact results=ad-test/finalist-results.json --artifact readout=ad-test/dashboard.html --validator-cmd "python3 \"$AD/scripts/validate-dashboard.py\" \"$ADS/dashboard.html\""
  ```

## Outcome study

- [ ] For full paid screening, prepare preregistration before launch from
  independently validated producer evidence and approved campaign facts.
  Write `study-setup-input.json` per the outcome skill. Set `DRAFT` and
  `STUDY` to fresh, user-visible absolute directories. Show the readable
  summary and wait for approval. If inherited from CRM and no outcome study
  was requested, return to the CRM playbook's final verification.

  ```sh
  OUTCOME="$ROOT/skills/real-world-outcome-data-prep"
  python3 "$OUTCOME/scripts/prepare-outcome-study.py" draft --setup-input "$RUN/study-setup-input.json" --output-dir "$DRAFT"
  sr handoff --run-dir "$RUN" --stage study-draft --artifact "draft=$DRAFT/registration-draft.json" --artifact "summary=$DRAFT/study-summary.md"
  sr gate --run-dir "$RUN" --gate-id outcome-seal --approve --note "$SEAL_APPROVAL"
  ```

- [ ] Seal with configured owner-authorized local authority. Bind the exact
  draft through native validation. Keep authority secrets in the configured
  file and out of session artifacts.

  ```sh
  python3 "$OUTCOME/scripts/prepare-outcome-study.py" seal --draft-dir "$DRAFT" --output-dir "$STUDY" --authority-root "$AUTHORITY_ROOT" --authority-index "$AUTHORITY_INDEX" --authority-registry "$AUTHORITY_REGISTRY" --authority-secret-file "$AUTHORITY_SECRET_FILE"
  python3 "$OUTCOME/scripts/validate-outcome-study.py" --study-root "$STUDY" --authority-registry "$AUTHORITY_REGISTRY" --authority-secret-file "$AUTHORITY_SECRET_FILE"
  sr handoff --run-dir "$RUN" --stage study-seal --artifact "registration=$STUDY/study-registration.json" --artifact "delivery=$STUDY/delivery-map.json" --artifact "creatives=$STUDY/creative-manifest.json" --artifact "receipt=$STUDY/registration-receipt.json"
  sr verify --run-dir "$RUN"
  ```

- [ ] Deliver the dashboard and sealed study. After the campaign, if the
  operator requests import, run
  [import-outcome-results.py](../../real-world-outcome-data-prep/scripts/import-outcome-results.py)
  on untouched aggregate platform exports under the outcome skill.
