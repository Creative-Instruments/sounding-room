# Examples and screenshots

Every SoundingRoom readout opens offline in any browser so teams can inspect the layout, reasoning, and data depth before running a live test. Screenshots demonstrate layout and information depth; they are not proof of audience validity or campaign performance.

Explore the [ten-skill catalog](../../README.md#choose-a-skill). [SoundingRoom Mode](../../skills/soundingroom-mode/README.md) uses the [`soundingroom-agent` delegate](../../agents/soundingroom-agent.md) to run the playbooks.

## Content Simulator — Pricing page & offer comparison

![Content Simulator readout showing HarborOps Pricing Page and Offer Test](../screenshots/soundingroom-content-simulator.png)

This fictional HarborOps example compares a transparent `$49/mo` Starter tier with a 14-day sandbox against a contact-sales gate across 40 mid-market operations leads. The executive summary leads with the headline primary-goal shift (`+35.0 pts` on `Convert Now`), four KPI cards, and side-by-side action outcome bars, with dedicated tabs for Action Outcomes & Shifts, Segment Breakdown, Individual Reactions, and offline JSON/CSV Downloads.

For a pricing What-If, hold other offer and audience conditions fixed (*ceteris paribus*). Optional dense Semantic Similarity Rating (SSR), inspired by PyMC Labs, scores intent from free-text reactions locally.

Read [Content Simulator](../../skills/content-simulator/README.md)

## Crisis Simulator — Statement showdown & screenshot-dunk flags

![Crisis Simulator Statement Showdown and Screenshot-Dunk Flags](../screenshots/soundingroom-crisis-simulator.png)

This fictional outage rehearsal compares a Generic holding statement against a Specific statement across affected customers, employees, and skeptical journalists from initial break through the second-wave ripple. It flags exact **"screenshot-dunk" lines** (such as `"We are aware"`) along with which stakeholder groups called them out and why.

Read: [Crisis Simulator](../../skills/crisis-simulator/README.md)

## Ask the Panel — Consensus & segment fault lines

![Ask the Panel Consensus and Fault Lines](../screenshots/soundingroom-ask-the-panel.png)

This pricing roundtable asks billing buyers what would make them trust a flat `$99/workspace` price. The Consensus & Fault Lines view separates points the whole panel flagged (`Risk`, `Clarity`) from segment splits (Finance 100% supportive vs. Operations split mixed and critical), alongside claim-check scores and 1-on-1 follow-up transcripts.

Optional Verbalized Sampling draws one response from a weighted pool of plausible answers per panelist job.

Read [Ask the Panel](../../skills/ask-the-panel/README.md)

## Focus Group Moderator

![Focus Group Moderator executive debrief for the HarborOps shift-handoff pilot](../screenshots/soundingroom-focus-group.png)

Four fictional HarborOps crew members discuss a shift-handoff board. The debrief traces changes from blind Round 0 to the end of the discussion. The report also includes the full transcript, private reactions, and downloadable evidence.

Read [Focus Group Moderator](../../skills/focus-group-moderator/README.md) and [Playbook G](../../skills/soundingroom-mode/playbooks/moderated-focus-group.md).

## Reusable audience panel

![Audience Panel Builder review showing evidence coverage and boundaries](../screenshots/audience-panel-segments.png)

This Operations Leaders example shows research approval status, evidence coverage across seven buying-decision areas, and explicit research gaps ("What the research could not establish") before presenting segments and grounded profiles. It demonstrates what the human-readable panel review contains without treating profiles as human respondents or claiming population weights.

The transcript fast lane prepares permissioned excerpts for Verbatim Voicebanks. Consumer IPF raking fits US consumer profile weights to supplied margins.

- [Build a reusable audience panel](../guides/build-an-audience-panel.md)
- [Research and grounding](../concepts/research-and-grounding.md)
- [Profiles, replicates, and people](../concepts/profiles-replicates-and-people.md)

## Ad Testing Lab overview

![Dashboard overview](../screenshots/dashboard-summary.png)

The Overview tab presents the recommended next step, trust and validity state, integrity checks, and evidence coverage before exposing technical detail.

## AI audience responses

![AI audience responses](../screenshots/dashboard-panelists.png)

The response view exposes complete accepted synthetic feedback records, segment/round filters, and an Excel CSV export. These are AI outputs, not customer quotes or survey responses.

## Attention evidence

![Attention heatmap](../screenshots/dashboard-visual-evidence.png)

Post-approval attention overlays compare each original ad image beside a predicted visual attention map to show whether emphasis aligns with a declared target. They are not eye tracking and cannot change the creative ranking.

## Example policy

- Use fictional examples or material Creative Instruments is authorized to publish.
- Do not invent creative rosters from strategy fragments.
- Do not publish private source data or person-level evidence.
- Label missing and omitted evidence honestly.
- Bind every screenshot to the current shipped renderer before release.

For every generated file, see [Outputs and files](../reference/outputs-and-files.md).
