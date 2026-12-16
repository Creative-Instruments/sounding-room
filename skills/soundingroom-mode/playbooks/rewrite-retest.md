---
name: rewrite-retest
description: "Use concrete objections to revise content and retest with a frozen roster."
---

# F. Rewrite and retest

- [ ] Select [Content Simulator](../../content-simulator/SKILL.md) for a
  content or offer revision, or [Crisis Simulator](../../crisis-simulator/SKILL.md)
  for a response statement. Set `BASE` and `RETEST` to separate subdirectories
  of the run. Freeze one saved panel or run-local synthetic roster. Set
  `ROSTER` to its exact JSON or ZIP path. Keep preset, seed, scenario,
  allocation and comparison conditions fixed as applicable. Add
  `--panel "$PANEL"` at init for a saved panel. `sr` runs
  [soundingroom_session.py](../scripts/soundingroom_session.py).

  ```sh
  sr init --playbook rewrite-retest --run-dir "$RUN" --goal "$GOAL"
  ```

- [ ] Plan the baseline only. For content use
  [plan_simulation.py](../../content-simulator/scripts/plan_simulation.py)
  with `--request "$BASE/simulation-request.json" --output-dir "$BASE"`.
  For crisis use
  [crisis_game_master.py](../../crisis-simulator/scripts/crisis_game_master.py)
  `init` with the baseline brief and frozen roster inputs. Set `PLAN` to the
  content plan or a read-only copy of the initialized crisis world. For a
  Concordia run, also save the sibling
  [run_concordia_crisis.py](../../crisis-simulator/scripts/run_concordia_crisis.py)
  `--plan-only` output and register it as the `concordia_plan` artifact. Native world
  initialization with the same inputs records the actual expanded roster.

  ```sh
  sr handoff --run-dir "$RUN" --stage baseline-plan --artifact "plan=$PLAN" --artifact "roster=$ROSTER"
  sr gate --run-dir "$RUN" --gate-id baseline-plan --approve --note "$BASE_APPROVAL"
  ```

- [ ] Run the approved baseline using
  [B's simulation procedure](content-experiment.md#simulation-stages) or
  [D's rehearsal](crisis-war-room.md). Use only their sibling execution
  commands here. Set `RESULTS` and `READOUT` to the baseline's aggregate
  and rendered HTML paths, then record them.

  ```sh
  sr handoff --run-dir "$RUN" --stage baseline --artifact "results=$RESULTS" --artifact "readout=$READOUT"
  ```

- [ ] Extract key objections, stalled proof points, or exact statements that
  drew pushback. Write `revision.json` with the revised wording and the
  source objection IDs or exact excerpts that justify each change.

  ```sh
  sr handoff --run-dir "$RUN" --stage rewrite --artifact revision=revision.json
  ```

- [ ] Plan the retest in the new directory with both original and revised
  text. For content, use blind `ab_comparison` and label the exact original
  as `is_baseline: true` in the private plan. Use side-by-side exposure for
  a matched panel comparison. For crisis, compare the two response drafts
  in the same exercise with stages 2 and 3, keeping their exposure scope
  identical. Set `PLAN` to the new plan (or fresh native world snapshot)
  and use the exact original `ROSTER`. Review calls before fresh approval.

  ```sh
  sr handoff --run-dir "$RUN" --stage retest-plan --artifact "plan=$PLAN" --artifact "roster=$ROSTER"
  sr gate --run-dir "$RUN" --gate-id retest-plan --approve --note "$RETEST_APPROVAL"
  ```

- [ ] Collect blind reactions and run the respective deterministic pipeline.
  Use [aggregate_simulation.py](../../content-simulator/scripts/aggregate_simulation.py)
  and [render_simulation_html.py](../../content-simulator/scripts/render_simulation_html.py)
  for content. For crisis, use the Game Master `aggregate` command or
  Concordia's canonical aggregate and
  [render_crisis_report.py](../../crisis-simulator/scripts/render_crisis_report.py).
  Set `RESULTS` and `READOUT` to the retest files. Report computed content
  action/driver deltas or each crisis draft's computed escalation shifts.
  Quote which prior objections resolved or persisted from the new records.

  ```sh
  sr handoff --run-dir "$RUN" --stage retest --artifact "results=$RESULTS" --artifact "readout=$READOUT"
  sr verify --run-dir "$RUN"
  ```
