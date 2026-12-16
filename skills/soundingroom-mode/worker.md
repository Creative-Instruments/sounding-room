---
name: soundingroom-worker
description: "Required kickoff contract for SoundingRoom Mode delegates and panelists."
---

# SoundingRoom worker contract

Every spawned worker or panelist kickoff starts with this exact line, with
`<path>` replaced by the absolute `skills/soundingroom-mode` directory:

`Read <path>/worker.md before anything else.`

- Read this file first. Then follow the assigned sibling skill or single job
  prompt. Stay within the assignment and write only the allocated outputs.
- Never read raw CRM, customer spreadsheets, or other person-level files
  outside `audience-data-lab`. Pass only approved aggregate handoffs onward.
- A reaction worker gets its own packet and role prompt. Use a fresh context
  for each independent reaction. Keep real variant labels, intended attention
  targets, heatmaps, and other panelists' private answers out of that context.
- Return the exact role response schema. A panelist returns only its own
  response. The collector validates it against the frozen job.
- Run the underlying skill's deterministic Python aggregator for every
  statistic, lift, score, rank, or denominator. Never invent or recalculate
  them in prose. Keep the source JSON available to the readout stage.
- Respect the sibling skill's gates and the recorded human approvals. Escalate
  a missing or rejected gate to the parent. Preserve completed artifacts.
- Before reporting a stage done, verify each declared JSON and offline HTML
  on disk with its sibling validator where available. Require a successful
  [session handoff](scripts/soundingroom_session.py) for stage completion.
- Give the parent the verified paths, exact blocker if any, and any limitations
  from the underlying skill. Use the line below once per client-facing readout
  or summary. Keep schema-only replies free of preamble.

Reminder: this is a simulated audience panel.
