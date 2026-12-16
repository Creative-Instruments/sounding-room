---
name: soundingroom-mode
version: 2.0.0
license: Apache-2.0
description: "Run an active SoundingRoom workflow from input to verified output. Use for /soundingroom-mode, end-to-end panel tests, content experiments, moderated focus groups, crisis rehearsals, paid creative screening, or resuming a saved run. Route read-only guidance to soundingroom-help."
---

# SoundingRoom Mode

**Read-only boundary.** Route “how do I,” “which skill,” and questions about
presets or contracts to [SoundingRoom Help](../soundingroom-help/SKILL.md).
Start a run when the user asks you to execute or resume one.

## Step 1: Load or build a saved panel

For playbooks A, B, D, E, and G, check for an existing saved panel before planning a test.
Use the user's supplied path or run `sr doctor --search-dir "$WORKSPACE"` with the helper below.
If an approved panel matches the audience, pass it with `--panel` at session init and use the same panel in the sibling test.
If none matches, run [`audience-panel-builder`](../audience-panel-builder/SKILL.md) first and finish its review and save steps before planning the test.
Only use an inline or provisional audience when the user explicitly asks to skip research for a rough gut check.
Label it a **provisional, ungrounded scratchpad audience** at the plan approval gate. A quick size preset alone never selects that route.
Follow each playbook for panel construction, including the direct Ad Testing Lab route for provisional ad screening.

## Pick one playbook

| User goal | Playbook |
| --- | --- |
| Pressure-test a message and interview a skeptic | [A. Messaging sprint](playbooks/messaging-sprint.md) |
| Test one asset, compare alternatives, change context, or simulate Public Ripple | [B. Content experiment](playbooks/content-experiment.md) |
| Build a panel from approved first-party evidence and test with it | [C. CRM to panel](playbooks/crm-to-panel.md) |
| Rehearse an incident and compare crisis responses | [D. Crisis war room](playbooks/crisis-war-room.md) |
| Screen finished paid ads and prepare a real-world outcome study | [E. Paid ad screening](playbooks/paid-ad-screening.md) |
| Revise from objections and retest with the same frozen roster | [F. Rewrite and retest](playbooks/rewrite-retest.md) |
| Run a guided focus group or a moderator-led interview | [G. Moderated focus group](playbooks/moderated-focus-group.md) |
| Continue from an existing session-state.json | [Session pickup](playbooks/session-pickup.md) |

## Own the checklist

1. Read the selected playbook. Copy its steps into the host checklist. The
   parent owns the checklist, approvals, stage handoffs, and final delivery.
2. Bind `ROOT` to the absolute installed plugin root, `RUN` to the absolute
   output directory, and `GOAL` to the user's goal using sanitized wording.
   Use a fresh run directory unless picking up an established run.
3. Run the session [CLI](scripts/soundingroom_session.py) with Python 3.11 or later
   before starting the sibling skills. Use Python 3.12+ for Concordia.

   ```sh
   sr() { python3 "$ROOT/skills/soundingroom-mode/scripts/soundingroom_session.py" "$@"; }
   sr doctor --repo "$ROOT" --search-dir "$WORKSPACE" --json
   ```

   Set `WORKSPACE` to the user's input and prior-run directory. Consult doctor
   for ten skill entrypoints, optional providers, and saved inputs. Check
   `--sum-repo` or `SUM_REPO` for required imagery. Run `init` from the
   selected playbook. Choose `pulse`, `quick`, `standard`, `large`, or
   `custom`. Use the actual counts from each sibling planner.
4. Present the stages, outputs, tools, expected calls and human gates. Show
   exact approval targets when their artifacts are ready. Run `gate --approve`
   only after the person approves that target. Record a rejection via
   `gate --reject`. Keep the blocked stage closed until fresh approval.
   Record any sibling-native, hash-bound approval in its required format too.
5. Read the sibling skill's `SKILL.md` and run its own planner, worker
   protocol, aggregator, renderer, and validators. Use `handoff` for every
   finished stage. A failed command leaves the checklist item open. Run
   `status --json` for the exact next stage, required artifact keys, and gate.
6. Run `verify --run-dir "$RUN"` before reporting completion. Return the
   decision-relevant findings, verified canonical JSON and offline HTML readout
   paths, and any remaining blocker. The CLI scans HTML statically for
   external resources. Open the HTML offline when a browser is
   available. Keep generated outputs and approval records on disk.

## Delegate deliberately

Use the plugin's [soundingroom-agent](../../agents/soundingroom-agent.md) for
direct stage and panelist delegates. Start a fresh worker for each distinct
job. Reuse a conversation only for a designated 1-on-1 follow-up that needs
the prior turn. On a host without custom agent selection, give a fresh
isolated worker the same contract. If isolation is unavailable, follow the
sibling skill's supported fallback and report its limitation.

Start every host-spawned worker or panelist kickoff with this exact first line:

`Read <path>/worker.md before anything else.`

Replace `<path>` with the absolute directory of [worker.md](worker.md). Then
give the worker its single assignment, the absolute path to this skill, its
authorized packet or inputs, and its output or response contract. Keep
reaction workers on their own blind packet. The selected sibling engine
owns any calls it makes internally through its provider or frozen workflow.
The stage delegate owns verification of its output.

## Preserve the evidence

- Keep raw CRM and person-level data inside Audience Data Lab. Put only
  approved aggregate inputs and non-sensitive notes into downstream handoffs.
- Keep real variant labels, intended attention targets, and heatmaps away
  from reaction workers. Approve and generate saliency evidence only at
  the point allowed by the relevant skill.
- Use sibling Python aggregators for every result, ranking or delta. Render
  against the exact aggregates. Create a new file for any revised artifact
  whose digest has already been recorded.
- Run available semantic validators before handoff or pass one trusted local
  command with `--validator-cmd`. Handoff checks file structure and SHA-256.
  Use absolute paths in validator commands. Use run-relative or absolute
  paths for `--artifact`. Keep secrets out of paths, commands, and notes.
- Use the following line once in each client-facing summary and readout.

Reminder: this is a simulated audience panel.
