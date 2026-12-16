---
name: ask-the-panel
description: Get feedback from a SoundingRoom audience panel on messaging, positioning, value propositions, pricing ideas, rough drafts, or open questions. Run a panel roundtable or follow up one-on-one with a persona. Accepts a saved Audience Panel Builder export or a quick audience description.
---

# Ask the Panel

Use this skill when the user wants to hear how a particular audience might react or wants to probe the reasoning of a persona. A roundtable can start with one line of copy, an unfinished draft, or a question. Use the formal creative testing workflow when the user asks to run an ad study.

## Choose the audience and mode

- Reuse the named panel from an available Audience Panel Builder `saved-audience-panel.json` or `audience-panel-package.zip`. Preserve the panel’s audience scope, usage restrictions, and evidence boundaries. For a quick audience, use the supplied description and any distinct roles or segments the user mentions. Create provisional profiles for the run.
- For a **Panel Roundtable**, capture the user’s question and the exact copy or idea. Include structured claim ratings when the user wants a proposition checked. Choose a preset and show the call count before dispatching.
- For a **1-on-1 Persona Follow-Up**, resolve the profile from the preceding roundtable or the selected panel. Carry forward the selected panelist’s answer when available. The user can also start a direct interview without running a roundtable.

## Run and deliver

Read [protocols.md](references/protocols.md) for planning, isolated dispatch, interview grounding, and artifact delivery. Use [contracts.md](references/contracts.md) for file formats.

For a roundtable, plan with [plan_roundtable.py](scripts/plan_roundtable.py), give each isolated worker [panelist-roundtable-prompt.md](agents/panelist-roundtable-prompt.md) and its individual inputs, then run [aggregate_roundtable.py](scripts/aggregate_roundtable.py) and [render_roundtable_html.py](scripts/render_roundtable_html.py). Present consensus, fault lines, meaningful segment differences, and the sharpest objections. Quote the panelists’ actual generated wording. Use the computed denominators and keep the counts scoped to the run. Ask each panelist to write their reaction and objection before adding ratings. Pass the profile's optional voice samples, contradictions, and private constraints to its worker for context. If requested, use `--sampling-mode verbalized` and ask each worker for the five candidates in its job instructions. Aggregation draws one complete candidate per job in proportion to the stated probabilities. Use `verbalized_tail` for explicit tail-prioritized sampling. When the audit flags repetitive wording or unusually uniform ratings, qualify the affected conclusions. More simulated responses do not increase statistical confidence about real people.

For an interview, use [persona-interview-prompt.md](agents/persona-interview-prompt.md). Take one user question at a time. Answer in the chosen persona’s voice, record that turn for the readout, and wait for the user’s next question. If the user explicitly requests a simulated multi-turn probe, state a budget of 3–5 turns before starting and stop when it is reached. The same aggregation and rendering scripts support direct interviews and follow-ups attached to a roundtable.

Begin each user-facing result with one note: “Reminder: this is a simulated audience panel.” The HTML renderer includes that note. When reporting in chat, use it once and move directly to the findings.
