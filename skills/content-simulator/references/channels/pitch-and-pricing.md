# Channel Playbook: Pitch & Pricing (`pitch_and_pricing`)

Use for proposals, service packages, offer restructuring, proof points, pricing tables, retainer tiers, and partnership offers.

## Ordered Action Ladder

Panelists commit to **exactly one** behavioral action (ordered strongest commitment to clear pass):

| Rank | Action ID | Label | Polarity | Behavioral Meaning |
|---|---|---|---|---|
| 1 | `book_call_or_buy` | Book Call or Buy | `primary_goal` | Ready to schedule the scoping call, approve the proposal, or buy at the presented terms. |
| 2 | `reply_with_question` | Reply with Question | `positive` | Interested and engaged, replying with a specific clarifying question on scope, timeline, or fit. |
| 3 | `request_lower_tier_or_proof` | Request Lower Tier or Proof | `positive` | Sees potential value but pushes back to ask for a smaller pilot, lower price tier, or stronger proof first. |
| 4 | `stall_revisit_later` | Stall / Revisit Later | `neutral` | Polite "not right now / circle back next quarter"—lacks urgency or internal champion momentum. |
| 5 | `pass_on_price` | Pass on Price | `negative` | Understands the offer, but the fee feels unjustified or outside budget relative to expected ROI. |
| 6 | `pass_on_relevance` | Pass on Relevance | `negative` | Declines or ghosts because the problem, scope, or approach does not match their needs. |

- **Default primary goal actions:** `["book_call_or_buy"]`
  - *Tip:* When a prospect’s scope question also counts toward the goal, you can set `primary_goal_actions` to `["book_call_or_buy", "reply_with_question"]`.

## Simulated Artifact (`simulated_prospect_reply`)

Ask each panelist to write the realistic response they would send—or the candid note they would tell their co-founder/CFO:
- If `book_call_or_buy`: the reply agreeing to meet or move forward (and what specifically convinced them).
- If `reply_with_question` or `request_lower_tier_or_proof`: the exact question, pilot request, or proof ask they would type back.
- If `stall_revisit_later`, `pass_on_price`, or `pass_on_relevance`: the blunt internal rationale (or polite brush-off email) explaining why they are not moving forward.

## Diagnostic Dimensions (1–5)

| Dimension ID | Label | 1 (Low Anchor) | 5 (High Anchor) |
|---|---|---|---|
| `problem_fit` | Problem & Priority Fit | Solves a low-priority or misdiagnosed headache | Nails an expensive, top-3 pain point right now |
| `roi_believability` | ROI & Supporting Evidence | Unproven claims; feels risky to bet budget on | Concrete, peer-relevant proof makes ROI easy to justify |
| `price_value_ratio` | Price-to-Value Fairness | Feels overpriced or disconnected from deliverables | Fee feels clearly worth it—or a bargain—for the outcome |
| `scope_clarity` | Scope & Deliverable Clarity | Vague or generic offer jargon; unclear what gets delivered | Concrete deliverables, timeline, and team roles |
| `risk_reversal` | Low Engagement Risk | High lock-in, long retainer, or heavy client lift | Easy entry point, clear off-ramp, or low-risk pilot structure |
| `urgency` | Reason to Act Now | Easy to defer indefinitely with zero penalty | Clear cost of waiting or timely catalyst to start now |

## Isolate the price or offer change

For a price or offer test, hold the underlying product, delivery quality, team, and market alternatives constant. Evaluate what the stated price, terms, or offer scope changes for you. A higher or lower price alone gives you no new information about the product's quality. Keep the worker focused on the offer it sees. The planner supplies the same instruction to the baseline and every comparison group without naming other options. This follows [Gui and Toubia's analysis of confounding in LLM simulations](https://arxiv.org/abs/2312.15524).

## High-Leverage Experiments

- **A/B:** For fictional HarborOps, compare a contact-sales baseline with a transparent $49/month starter tier and 14-day sandbox for operations leads.
- **What-If:** Buyer is currently paying a competing agency vs. doing it in-house; pitching right after a 15% price increase vs. flat pricing; buyer has an upcoming board meeting vs. business-as-usual quarter.

## Optional Attention Heatmap

For a pricing page or table supplied as a PNG, the default SUM condition is `3` (`user_interface`). Declare `intended_attention_target` in the variant before reactions, for example “Starter price and sandbox button.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
