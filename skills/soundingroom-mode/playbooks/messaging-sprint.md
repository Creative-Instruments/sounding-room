---
name: messaging-sprint
description: "Pressure-test messaging with a roundtable and a skeptic interview."
---

# A. Messaging sprint

- [ ] **Step 1: Check for an existing saved panel.** Use the user's panel path
  or run `sr doctor --search-dir "$WORKSPACE"` with the helper in
  [SoundingRoom Mode](../SKILL.md). If an approved panel fits the audience,
  set `PANEL` to that export and reuse it. If none fits, run
  [`audience-panel-builder`](../../audience-panel-builder/SKILL.md) first as a separate workflow, save
  the approved panel, and set `PANEL` before initializing this session.
  Only use a provisional audience if the user explicitly asks to skip research
  for a rough gut check. Label it a **provisional, ungrounded scratchpad audience** at
  the roundtable plan approval gate.
- [ ] Read [Ask the Panel](../../ask-the-panel/SKILL.md). Capture the exact
  message and question in `$RUN/request.json`. Set the request's preset or custom
  count to the agreed choice. For the explicit shortcut, add an inline
  `audience` to the request and omit `--panel "$PANEL"` from both commands.
- [ ] Initialize and plan. In these steps, `sr` runs
  [soundingroom_session.py](../scripts/soundingroom_session.py) as defined in
  [SoundingRoom Mode](../SKILL.md).

  ```sh
  sr init --playbook messaging-sprint --run-dir "$RUN" --goal "$GOAL" --preset quick --panel "$PANEL"
  ASK="$ROOT/skills/ask-the-panel"
  python3 "$ASK/scripts/plan_roundtable.py" "$RUN/request.json" --panel "$PANEL" --out "$RUN/plan.json"
  sr handoff --run-dir "$RUN" --stage plan --artifact plan=plan.json
  ```

- [ ] Present the plan's call count, segment coverage and omitted profiles.
  Include the intended number of follow-up turns. Record explicit approval
  before dispatch.

  ```sh
  sr gate --run-dir "$RUN" --gate-id roundtable-plan --approve --note "$APPROVAL"
  ```

- [ ] Give each worker the required kickoff line, only its job and the
  [roundtable prompt](../../ask-the-panel/agents/panelist-roundtable-prompt.md).
  Validate accepted responses and aggregate to an immutable first summary.

  ```sh
  python3 "$ASK/scripts/aggregate_roundtable.py" "$RUN/plan.json" --responses "$RUN/responses.jsonl" --out "$RUN/roundtable-summary.json"
  sr handoff --run-dir "$RUN" --stage roundtable --artifact responses=responses.jsonl --artifact summary=roundtable-summary.json
  ```

- [ ] Choose the skeptic whose objection matters most to the decision. Bring
  that panelist's actual answer into the
  [interview prompt](../../ask-the-panel/agents/persona-interview-prompt.md).
  Record the turns in `transcripts.json` per Ask the Panel's contract.
  Re-aggregate into a new summary and render the offline readout.

  ```sh
  python3 "$ASK/scripts/aggregate_roundtable.py" "$RUN/plan.json" --responses "$RUN/responses.jsonl" --follow-ups "$RUN/transcripts.json" --out "$RUN/summary.json"
  python3 "$ASK/scripts/render_roundtable_html.py" "$RUN/summary.json" --out "$RUN/ask-the-panel.html"
  sr handoff --run-dir "$RUN" --stage follow-up --artifact transcripts=transcripts.json --artifact summary=summary.json --artifact readout=ask-the-panel.html
  sr verify --run-dir "$RUN"
  ```

- [ ] Deliver the panel's main point of agreement, the skeptic's objection
  and the exact wording or proof they would need to see.
