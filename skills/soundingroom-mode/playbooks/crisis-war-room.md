---
name: crisis-war-room
description: "Rehearse a crisis with a Native Game Master or Concordia 2.4."
---

# D. Crisis war room

- [ ] **Step 1: Check for an existing saved panel.** Use the user's panel path
  or run `sr doctor --search-dir "$WORKSPACE"` with the helper in
  [SoundingRoom Mode](../SKILL.md). If an approved panel fits the audience,
  set `PANEL` to that export and reuse it. If none fits, run
  [`audience-panel-builder`](../../audience-panel-builder/SKILL.md) first as a separate workflow, save
  the approved panel, and set `PANEL` before initializing this session.
  Only use a provisional audience if the user explicitly asks to skip research
  for a rough gut check. Label it a **provisional, ungrounded scratchpad audience** at
  the crisis plan approval gate.
- [ ] Read [Crisis Simulator](../../crisis-simulator/SKILL.md). Write
  `$RUN/brief.json` with scenario, visible observations, and 1–3 exact responses.
  Pass `--panel-group-map` and `--size` as needed. For the explicit shortcut,
  omit `--panel "$PANEL"` at session init and replace it with
  `--roster "$RUN/roster.json"` in the crisis commands. Use the same preset and
  inputs in planning and execution.
  `sr` runs [soundingroom_session.py](../scripts/soundingroom_session.py).

  ```sh
  sr init --playbook crisis-war-room --run-dir "$RUN" --goal "$GOAL" --preset quick --panel "$PANEL"
  CRISIS="$ROOT/skills/crisis-simulator"
  ```

- [ ] For Native Game Master, freeze a copy of the initial world for the
  handoff. The Game Master updates `world.json` during rehearsal.

  ```sh
  python3 "$CRISIS/scripts/crisis_game_master.py" init --brief "$RUN/brief.json" --panel "$PANEL" --preset quick --state "$RUN/world.json"
  cp "$RUN/world.json" "$RUN/crisis-plan.json"
  ```

- [ ] For Concordia 2.4, see the
  [provider setup](../../crisis-simulator/references/concordia-engine.md).
  Choose `codex-subscription` or `claude-subscription` with a configured
  sign-in, `gemini`, `openai`, or `anthropic` with configured API access,
  or local `ollama`. Set `PROVIDER` and use the same flags for both calls.
  The planner emits the budget to stderr without making provider calls.

  ```sh
  python3 "$CRISIS/scripts/run_concordia_crisis.py" --brief "$RUN/brief.json" --panel "$PANEL" --preset quick --provider "$PROVIDER" --output "$RUN/crisis-run.json" --plan-only 2>"$RUN/crisis-plan.json"
  ```

- [ ] Verify the plan and present stakeholder groups, omitted profiles, total
  reaction calls, and any provider text/embedding attempt caps. Get explicit
  approval before dispatch.

  ```sh
  sr handoff --run-dir "$RUN" --stage crisis-plan --artifact plan=crisis-plan.json
  sr gate --run-dir "$RUN" --gate-id crisis-plan --approve --note "$APPROVAL"
  ```

- [ ] Native route, for `N=1`, `N=2`, then `N=3`: create packets, dispatch
  isolated workers with the
  [stakeholder role](../../crisis-simulator/agents/stakeholder-stage-prompt.md),
  and collect `stage-$N-reactions.json` before ingesting. Apply the
  [Game Master protocol](../../crisis-simulator/agents/game-master-prompt.md).
  Aggregate after all three stages are complete.

  ```sh
  python3 "$CRISIS/scripts/crisis_game_master.py" stage-packets --state "$RUN/world.json" --output "$RUN/stage-$N-packets.json"
  python3 "$CRISIS/scripts/crisis_game_master.py" ingest --state "$RUN/world.json" --reactions "$RUN/stage-$N-reactions.json"
  python3 "$CRISIS/scripts/crisis_game_master.py" aggregate --state "$RUN/world.json" --output "$RUN/crisis-run.json"
  ```

- [ ] Concordia route: call the runner with the exact approved settings.
  Use its native `--resume` for an interrupted provider checkpoint. Use
  `--dry-run` only for a clearly labeled fixture rehearsal.

  ```sh
  python3 "$CRISIS/scripts/run_concordia_crisis.py" --brief "$RUN/brief.json" --panel "$PANEL" --preset quick --provider "$PROVIDER" --output "$RUN/crisis-run.json"
  ```

- [ ] Render, verify and deliver draft-by-draft escalation shifts, exact
  lines that drew pushback, and priority press and stakeholder questions.

  ```sh
  python3 "$CRISIS/scripts/render_crisis_report.py" --input "$RUN/crisis-run.json" --output "$RUN/crisis-report.html"
  sr handoff --run-dir "$RUN" --stage crisis --artifact results=crisis-run.json --artifact readout=crisis-report.html
  sr verify --run-dir "$RUN"
  ```
