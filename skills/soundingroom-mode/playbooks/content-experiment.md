---
name: content-experiment
description: "Test content, offers, What-If scenarios, and Public Ripple on an audience panel."
---

# B. Content experiment

- [ ] **Step 1: Check for an existing saved panel.** Use the user's panel path
  or run `sr doctor --search-dir "$WORKSPACE"` with the helper in
  [SoundingRoom Mode](../SKILL.md). If an approved panel fits the audience,
  set `PANEL` to that export and reuse it. If none fits, run
  [`audience-panel-builder`](../../audience-panel-builder/SKILL.md) first using `--build-panel` in
  place of `--panel "$PANEL"` at init. Complete the
  [panel construction stages](crm-to-panel.md#panel-construction) and set
  `PANEL` to the approved export before planning the simulation.
  Only use a provisional audience if the user explicitly asks to skip research
  for a rough gut check. Label it a **provisional, ungrounded scratchpad audience** at
  the simulation plan approval gate.
- [ ] Read [Content Simulator](../../content-simulator/SKILL.md). Pick a
  single diagnostic (one asset), blind A/B comparison (2–100 variants), or
  What-If (controlled scenario shift). Select the channel and goal action.
  Enable Round-2 Public Ripple only where the skill supports it. Use the
  request contract for `$RUN/simulation-request.json`.
- [ ] Point the request's `panel_source` at `PANEL` for a reused or newly built
  panel. For the explicit shortcut, use inline audience input in the request
  and omit both panel flags at init.

  ```sh
  sr init --playbook content-experiment --run-dir "$RUN" --goal "$GOAL" --preset quick --panel "$PANEL"
  ```

## Simulation stages

- [ ] Plan before dispatch. `sr` runs
  [soundingroom_session.py](../scripts/soundingroom_session.py). For an ad hoc
  audience, use the same preset in the content request and session metadata.

  ```sh
  CONTENT="$ROOT/skills/content-simulator"
  SIM="$RUN/simulation"
  python3 "$CONTENT/scripts/plan_simulation.py" --request "$RUN/simulation-request.json" --output-dir "$SIM"
  sr handoff --run-dir "$RUN" --stage simulation-plan --artifact plan=simulation/simulation-plan.json
  ```

- [ ] Present mode, goal, roster and planned calls, including approved Ripple
  and any optional follow-up. Record human approval.

  ```sh
  sr gate --run-dir "$RUN" --gate-id simulation-plan --approve --note "$APPROVAL"
  ```

- [ ] Dispatch only each blind Round-1 job. Validate records into
  `round1-responses.jsonl`. When Ripple was approved, use the following
  command, dispatch the resulting packets, and validate
  `round2-responses.jsonl`.

  ```sh
  python3 "$CONTENT/scripts/plan_simulation.py" --ripple-from "$SIM" --output-dir "$SIM"
  ```

- [ ] After collecting reactions, run the optional heatmap step below, then aggregate. Follow
  [Content Simulator synthesis](../../content-simulator/agents/synthesis-prompt.md)
  to write `synthesis.json`, then render. For optional imagery attention
  evidence, use [run_content_saliency.py](../../content-simulator/scripts/run_content_saliency.py) with the configured SUM checkout or the imported overlay route. Keep overlays
  out of all reaction and follow-up contexts. For an optional interview, use
  [Ask the Panel](../../ask-the-panel/SKILL.md),
  [plan_roundtable.py](../../ask-the-panel/scripts/plan_roundtable.py),
  [aggregate_roundtable.py](../../ask-the-panel/scripts/aggregate_roundtable.py),
  and [render_roundtable_html.py](../../ask-the-panel/scripts/render_roundtable_html.py)
  on the approved isolated panelist's context in a separate subdirectory.
  Register an interview as `interview_summary` and `interview_readout`, and the heatmap index as `saliency_index`.

  ```sh
  # For a run with approved attention evidence:
  python3 "$CONTENT/scripts/run_content_saliency.py" --plan "$SIM/simulation-plan.json" \
    --responses "$SIM/round1-responses.jsonl" --provider sum --sum-repo "$SUM_REPO"
  python3 "$CONTENT/scripts/aggregate_simulation.py" --run-dir "$SIM" --saliency-index "$SIM/saliency-index.json"
  # For a run without attention evidence, omit --saliency-index.
  # Write synthesis.json using the aggregation results before rendering.
  python3 "$CONTENT/scripts/render_simulation_html.py" --run-dir "$SIM" --output "$SIM/simulation-readout.html"
  sr handoff --run-dir "$RUN" --stage simulation --artifact results=simulation/simulation-results.json --artifact synthesis=simulation/synthesis.json --artifact readout=simulation/simulation-readout.html
  sr verify --run-dir "$RUN"
  ```
