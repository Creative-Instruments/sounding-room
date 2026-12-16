# SoundingRoom Mode

**SoundingRoom · Creative Instruments**

`/soundingroom-mode` is the active end-to-end orchestrator for **SoundingRoom**. Hand it a real goal — a draft pitch, a pricing experiment, a CRM export, a crisis brief, or a batch of finished ads — and it chains the right skills together, pauses at every required approval gate, runs each skill's deterministic Python scripts, verifies every artifact on disk, and delivers the final offline HTML readout(s).

![SoundingRoom Content Simulator executive HTML readout](../../docs/screenshots/soundingroom-content-simulator.png)

## `/soundingroom-mode` vs. `/soundingroom-help`

| Need | Use | What Happens |
| --- | --- | --- |
| **Run an end-to-end workflow** (*"run SoundingRoom on this pitch"*, *"take this CRM file to an ad test"*, *"spin up a crisis war room"*) | **`soundingroom-mode`** | Selects a playbook, shows the live plan and call count upfront, runs the underlying skills in order, verifies JSON + HTML outputs on disk, and delivers the readout. |
| **Explore, ask questions, or troubleshoot** (*"how do I use SoundingRoom?"*, *"which skill fits?"*, *"how does Concordia work?"*) | [**`soundingroom-help`**](../soundingroom-help/README.md) | Read-only guidance, routing explanations, recipes, and setup answers — never dispatches runs or writes files. |

## Example prompts

- *"/soundingroom-mode — compare these two pricing page offers (contact-sales gate vs. transparent $49/mo starter tier) against mid-market operations leads, then interview the sharpest skeptic 1-on-1."*
- *"/soundingroom-mode — turn this permissioned CRM export into a reusable buyer panel and test our 8 launch ads."*
- *"/soundingroom-mode — rehearse a morning outage crisis across customers, employees, and press and compare our two holding statements."*

## Playbooks and session pickup

The seven workflow playbooks and session pickup guide each have a [dedicated file](references/playbooks.md). Each workflow defines its scripts, handoff files, and approval gates.

1. **Playbook A — Messaging & Positioning Sprint:** Quick or saved panel → `ask-the-panel` roundtable → 1-on-1 follow-up with the sharpest skeptic → offline HTML readout.
2. **Playbook B — Content, Pitch & Pricing Experiment:** Optional `audience-panel-builder` (or saved/quick panel) → `content-simulator` (`N = 1` diagnostic, blind A/B `N = 2–100`, What-If scenario shift, optional Round-2 Public Ripple) → optional `ask-the-panel` 1-on-1 with passers/stallers → offline HTML readout(s).
3. **Playbook C — CRM-Grounded Research & Testing Pipeline:** `audience-data-lab` (privacy-safe aggregate handoff) → `audience-panel-builder` (reusable v3 panel, optional live Apify MCP / Last30Days) → `content-simulator` or `audience-ad-testing-lab` → offline HTML readout.
4. **Playbook D — Crisis War Room:** Optional saved panel + stakeholder roster → `crisis-simulator` 3-stage escalation (Native zero-key Game Master or DeepMind Concordia 2.4 via `codex-subscription`, `claude-subscription`, API, or Ollama) → statement showdown, screenshot-dunk flags, and press Q&As → offline HTML readout.
5. **Playbook E — Paid Creative Launch & Calibration Loop:** `audience-panel-builder` → `audience-ad-testing-lab` (2–100 finished ads + post-approval SUM attention heatmaps) → `real-world-outcome-data-prep` (preregister before launch; import post-campaign exports later).
6. **Playbook F — Iterative "Test → Rewrite → Re-Test" Loop:** Run `content-simulator` or `crisis-simulator` → revise copy or holding statement from top objections or screenshot-dunk lines → re-run on the exact same frozen panel to measure deterministic lift.
7. **Playbook G — Moderated Focus Group:** Inline or saved panel → blind Round 0 → moderated discussion → executive debrief, transcript, and private reactions in an offline HTML readout.

Mode assigns individual stages or panelist jobs to the `soundingroom-agent` delegate when supported by the host. The [worker instructions](worker.md) define what the delegate can access and return. The standard-library `scripts/soundingroom_session.py` records approvals, validates stage handoffs, and verifies the completed run. Use [session pickup](playbooks/session-pickup.md) to resume a paused workflow.

## Operating discipline

- **Upfront plan before dispatch:** Shows the skill chain, panel preset (`pulse`, `quick`, `standard`, `large` 100, or `custom`), planned call counts, and approval gates before running.
- **Strict skill boundaries:** Raw CRM rows stay inside `audience-data-lab`, math stays inside deterministic Python aggregators, and every HTML readout is verified on disk before handoff.
- **One calm reminder:** Executive summaries and readouts carry a single clean note: *"Reminder: this is a simulated audience panel."*

## Reference

- [Skill instructions](SKILL.md)
- [Stage-by-stage playbooks](references/playbooks.md)
