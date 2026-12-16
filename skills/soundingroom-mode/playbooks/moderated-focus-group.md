---
name: moderated-focus-group
description: "Run a blind baseline and guided discussion, then verify an offline focus group or interview readout."
---

# G. Moderated focus group

- [ ] **Step 1: Check for an existing saved panel.** Use the user's panel path
  or run `sr doctor --search-dir "$WORKSPACE"` with the helper in
  [SoundingRoom Mode](../SKILL.md). If an approved panel fits the audience,
  set `PANEL` to that export and reuse it. If none fits, run
  [`audience-panel-builder`](../../audience-panel-builder/SKILL.md) first using `--build-panel` in
  place of `--panel "$PANEL"` at init. Complete the
  [panel construction stages](crm-to-panel.md#panel-construction) and set
  `PANEL` to the approved export before planning the focus group.
  Only use a provisional audience if the user explicitly asks to skip research
  for a rough gut check. Label it a **provisional, ungrounded scratchpad audience** at
  the focus group plan approval gate.
- [ ] Read [Focus Group Moderator](../../focus-group-moderator/SKILL.md) and
  its [file contracts](../../focus-group-moderator/references/contracts.md).
  Write `$RUN/focus-group-request.json` with the decision, stance target,
  optional verbatim stimulus, and 2–5 discussion topics. Use 4–8 seats or
  select `moderated_interview` for one seat. Use the planner's seat and turn
  budget for approval.
- [ ] For the explicit shortcut, describe an inline audience in the request
  and omit both `--panel "$PANEL"` arguments below. If using a voicebank,
  follow the [permission and review steps](../../audience-panel-builder/references/voicebank-and-consumer-raking.md)
  and keep the validated pack scoped to its matched profiles. Share only
  approved, profile-specific cues with that seat's worker. Keep raw
  transcripts and source excerpts out of session handoffs and the readout.
- [ ] Start the session and record the exact plan. The `sr` helper runs
  [soundingroom_session.py](../scripts/soundingroom_session.py).

  ```sh
  FOCUS="$ROOT/skills/focus-group-moderator"
  sr init --playbook moderated-focus-group --run-dir "$RUN" --goal "$GOAL" --preset custom --panel "$PANEL"
  python3 "$FOCUS/scripts/plan_focus_group.py" plan "$RUN/focus-group-request.json" --panel "$PANEL" --out "$RUN/focus-group-plan.json"
  sr handoff --run-dir "$RUN" --stage focus-group-plan --artifact plan=focus-group-plan.json
  ```

  Confirm the roster, stimulus, guide, and maximum participant turns before
  dispatch. If isolation is unavailable, pause and explain why.

  ```sh
  sr gate --run-dir "$RUN" --gate-id focus-group-plan --approve --note "$APPROVAL"
  ```

- [ ] Collect blind Round-0 baselines with the
  [precommitment prompt](../../focus-group-moderator/agents/round0-precommitment-prompt.md)
  in one isolated call per seat. Seal all baseline records before the room
  opens. Each worker receives only its own persona and approved context.

  ```sh
  python3 "$FOCUS/scripts/plan_focus_group.py" seal-baselines "$RUN/focus-group-plan.json" "$RUN/baselines.json" --out "$RUN/round-0.json"
  sr handoff --run-dir "$RUN" --stage blind-baselines --artifact baselines=round-0.json
  ```

- [ ] Follow the [moderator protocol](../../focus-group-moderator/references/moderator-protocol.md).
  Start `$RUN/discussion.json` as `[]`. Use the planner's
  [guide command](../../focus-group-moderator/scripts/plan_focus_group.py)
  with the current topic, round, and accepted discussion prefix to select
  each invitation. After choosing the moderator question, run the planner's
  [`packet` command](../../focus-group-moderator/references/contracts.md#participant-turn-packet)
  with that seat's ID and send only the emitted JSON to the participant.
  Record spoken turns and passes using the Think-Before-Speak protocol.
- [ ] Run the [aggregator](../../focus-group-moderator/scripts/aggregate_focus_group.py)
  for a draft summary, then use the
  [debrief prompt](../../focus-group-moderator/agents/debrief-prompt.md) to
  write `debrief.json` citing recorded turns. Re-run aggregation with the
  debrief and render using the
  [offline renderer](../../focus-group-moderator/scripts/render_focus_group_html.py).

  ```sh
  python3 "$FOCUS/scripts/aggregate_focus_group.py" "$RUN/focus-group-plan.json" "$RUN/round-0.json" "$RUN/discussion.json" --out "$RUN/draft-summary.json"
  # Write debrief.json from the draft summary before proceeding.
  python3 "$FOCUS/scripts/aggregate_focus_group.py" "$RUN/focus-group-plan.json" "$RUN/round-0.json" "$RUN/discussion.json" --debrief "$RUN/debrief.json" --out "$RUN/summary.json"
  python3 "$FOCUS/scripts/render_focus_group_html.py" "$RUN/summary.json" --out "$RUN/focus-group.html"
  sr handoff --run-dir "$RUN" --stage focus-group --artifact discussion=discussion.json --artifact summary=summary.json --artifact readout=focus-group.html
  sr verify --run-dir "$RUN"
  ```

- [ ] Open the readout offline. Check the Executive Debrief, Full Room
  Transcript, and “What They Thought But Wouldn't Say Out Loud” views and
  the CSV and JSON downloads. Share the verified HTML and summary with the
  intended audience.
