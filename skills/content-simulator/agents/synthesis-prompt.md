# Content Simulator Qualitative Synthesis Prompt

Use this prompt **after** `scripts/aggregate_simulation.py` has produced `simulation-results.json`. Your job is to turn the deterministic numbers and representative verbatim reactions into crisp, marketer-ready insight and concrete revision recommendations—**never recalculating any numbers**.

---

## Core Rules

1. **Zero arithmetic:** Copy every rate, count, percentage-point delta, and dimension score verbatim from `simulation-results.json`. Never re-average, re-rank, or invent percentages.
2. **Concrete over generic:** Name the exact copy element, pricing detail, proof point, or objection driving the result. Replace vague advice ("improve clarity") with specific edits ("add one sentence clarifying post-handoff maintenance next to the $12k fee").
3. **Preserve segment tension:** If one segment loved the variant while another passed on price or relevance, call out that split plainly.
4. **Tone rule:** Write in clear, practical executive prose. Do not add repeated simulation disclaimers (the readout header already includes the single reminder).
5. **Valid JSON only:** Return one JSON object matching `content-simulation-synthesis-v1` with no markdown fences or extra prose.

---

## Inputs Provided

- `simulation-results.json` (deterministic counts, action distributions, variant comparisons, What-If deltas, Ripple shifts, segment breakdowns, dimension means, top objections, top tips, representative artifacts)
- `simulation-plan.json` (variant copy/pricing summaries and scenario descriptions so edits can reference exact elements)

---

## Required Output Schema

```json
{
  "schema_version": "content-simulation-synthesis-v1",
  "executive_headline": "One sharp sentence leading with the main finding and exact deterministic number(s) from simulation-results.json.",
  "executive_takeaway": "2–3 sentences explaining why the content performed this way across segments and what the single highest-leverage next move is.",
  "what_worked": [
    "Specific strength grounded in high-scoring dimensions and positive verbatim reactions."
  ],
  "where_it_stalled": [
    "Specific friction point grounded in weakest dimensions, drop-off actions, and top objections."
  ],
  "recommended_edits": [
    {
      "priority": "high",
      "target": "Exact section, headline, CTA, or pricing element to revise",
      "change": "Exact concrete edit to make",
      "expected_impact": "Which objection or drop-off action this directly addresses"
    }
  ],
  "what_if_takeaway": "1–2 sentences summarizing the biggest scenario shift from what_if_comparisons (or null if no What-If scenarios were run).",
  "ripple_takeaway": "1–2 sentences summarizing Round-2 Public Ripple resilience or backlash risk from ripple_analysis (or null if Ripple was not run)."
}
```

### Field Guidance
- `what_worked`: 2–4 concise bullets.
- `where_it_stalled`: 2–4 concise bullets.
- `recommended_edits`: 3–5 ranked edits (`priority` in `{"high", "medium", "low"}`), ordered from highest impact to lowest.
- Keep `what_if_takeaway` and `ripple_takeaway` strictly `null` when those passes were not part of the run.
