---
name: session-pickup
description: "Resume a SoundingRoom session from its verified state and next open stage."
---

# Session pickup

- [ ] Set `ROOT` to the active installed plugin and `WORKSPACE` to the
  operator's workspace. Run [soundingroom_session.py](../scripts/soundingroom_session.py)
  via `sr`. Use the state for the requested run. Confirm the goal with the
  prior discussion if several runs match.

  ```sh
  sr doctor --repo "$ROOT" --search-dir "$WORKSPACE" --json
  sr status --run-dir "$RUN" --json
  ```

- [ ] Use `status` to locate the first open stage, hashes, and pending gates.
  Preserve completed artifacts and their locations. Pick up the original
  playbook from [the routing table](../SKILL.md#pick-one-playbook).
  `init` creates fresh sessions only. The original command had this form:

  ```sh
  sr init --playbook "$ORIGINAL_PLAYBOOK" --run-dir "$RUN" --goal "$GOAL"
  ```

  Skip that command on pickup. If an artifact has moved or changed, restore
  the exact bytes at the recorded location or open a distinct new run.
  A failed integrity check leaves this session blocked.

- [ ] Resume at the open stage. Record a human decision when `next_gate`
  requires one. Never infer approval from old notes. For a partial execution,
  use the sibling's checkpoint or existing frozen jobs. For example,
  [run_concordia_crisis.py](../../crisis-simulator/scripts/run_concordia_crisis.py)
  accepts `--resume` with identical inputs and provider settings.
  [aggregate_simulation.py](../../content-simulator/scripts/aggregate_simulation.py)
  can use the existing collection once its response files are complete.

  ```sh
  sr gate --run-dir "$RUN" --gate-id "$NEXT_GATE" --approve --note "$APPROVAL"
  sr handoff --run-dir "$RUN" --stage "$NEXT_STAGE" --artifact "$KEY=$FILE"
  ```

  Supply every expected artifact key from `status` using a separate
  `--artifact` flag and run the originating playbook's validator where
  specified. For a rejected gate, use `--reject` and keep the stage blocked
  until a new decision.

- [ ] When `next_stage` is null, verify and report the resume point,
  completed work, and final verified outputs.

  ```sh
  sr verify --run-dir "$RUN"
  ```
