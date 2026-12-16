# SoundingRoom Mode

**SoundingRoom · Creative Instruments**

Use `/soundingroom-mode` to run a test from audience setup through the final offline HTML readout. Bring a draft pitch, a pricing experiment, a crisis brief, or a batch of finished ads.

**Step 1 is to load or build a saved audience panel.** Mode first looks for a saved panel that matches the audience. If you need a new one, it runs [Audience Panel Builder](../audience-panel-builder/README.md) and saves the approved panel before testing. For a rough gut check, explicitly ask to skip research. Mode will identify the provisional audience in the plan you approve.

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

1. **Playbook A — Messaging & Positioning Sprint.** Load or build a panel, run a roundtable, then interview a skeptic.
2. **Playbook B — Content, Pitch & Pricing Experiment.** Load or build a panel, then get feedback on one draft, compare up to 100 versions, or run a what-if test.
3. **Playbook C — CRM-Grounded Research & Testing Pipeline.** Prepare approved summaries in Audience Data Lab, build a reusable panel, then test content or ads.
4. **Playbook D — Crisis War Room.** Load or build a panel, then compare holding statements and rehearse tough press questions.
5. **Playbook E — Paid Creative Launch & Calibration Loop.** Load or build a panel, test 2–100 finished ads, and prepare a study to check against live results.
6. **Playbook F — Test, Rewrite & Retest.** Revise your work based on the reactions and retest with the same panel.
7. **Playbook G — Moderated Focus Group.** Load or build a panel, then record private first reactions and lead a guided discussion.

Mode assigns individual stages or panelist jobs to the `soundingroom-agent` delegate when supported by the host. The [worker instructions](worker.md) define what the delegate can access and return. The standard-library `scripts/soundingroom_session.py` records approvals, validates stage handoffs, and verifies the completed run. Use [session pickup](playbooks/session-pickup.md) to resume a paused workflow.

## Operating discipline

- **Upfront plan before dispatch:** Shows the skill chain, panel preset (`pulse`, `quick`, `standard`, `large` 100, or `custom`), planned call counts, and approval gates before running.
- **Strict skill boundaries:** Raw CRM rows stay inside `audience-data-lab`, math stays inside deterministic Python aggregators, and every HTML readout is verified on disk before handoff.
- **One calm reminder:** Executive summaries and readouts carry a single clean note: *"Reminder: this is a simulated audience panel."*

## Reference

- [Skill instructions](SKILL.md)
- [Stage-by-stage playbooks](references/playbooks.md)
