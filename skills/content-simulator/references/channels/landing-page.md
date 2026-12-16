# Channel Playbook: Landing Page (`landing_page`)

Use for homepage heroes, campaign landing pages, product/service pages, pricing pages, demo-request pages, and signup flows (copy and/or full-page screenshots).

## Ordered Action Ladder

Panelists commit to **exactly one** behavioral action (ordered strongest conversion to fastest bounce):

| Rank | Action ID | Label | Polarity | Behavioral Meaning |
|---|---|---|---|---|
| 1 | `convert_now` | Convert Now | `primary_goal` | Submits the form, starts a trial, buys, or books the demo immediately. |
| 2 | `check_pricing_or_proof` | Check Pricing or Proof | `positive` | Stays engaged and clicks away to inspect pricing, customer examples, or reviews before deciding. |
| 3 | `bookmark_compare` | Bookmark & Compare | `neutral` | Saves the tab or notes the vendor to compare against alternatives later. |
| 4 | `drop_at_form` | Drop at Form | `negative` | Interested in the concept, but balks at the CTA/form fields, unclear pricing, or commitment level. |
| 5 | `bounce_at_hero` | Bounce at Hero | `negative` | Closes the tab within seconds—unclear what it does, not for them, or low trust. |

- **Default primary goal actions:** `["convert_now"]`

## Simulated Artifact (`simulated_page_reaction`)

Ask each panelist to capture their authentic on-page moment:
- If `convert_now`: the exact phrase, proof point, or offer detail that tipped them into clicking submit.
- If `check_pricing_or_proof` or `bookmark_compare`: the specific unanswered question they immediately click to resolve or compare.
- If `drop_at_form`: the exact hesitation at the CTA/form (e.g., "Why do you need my phone number just to see pricing?").
- If `bounce_at_hero`: the snap 5-second verdict that made them close the tab.

## Diagnostic Dimensions (1–5)

| Dimension ID | Label | 1 (Low Anchor) | 5 (High Anchor) |
|---|---|---|---|
| `hero_clarity` | Above-the-Fold Clarity | Cannot tell what the product/service actually is within 5 seconds | Instant comprehension of what it is and who it is for |
| `value_specificity` | Specificity of Value | Generic promises ("grow faster", "unlock AI") | Concrete outcome, mechanism, or before/after contrast |
| `proof_strength` | Social Proof & Credibility | Missing, vague, or unrelatable proof | Specific peer proof, metrics, or recognizable logos that reduce doubt |
| `offer_fit` | Offer & Pricing Fit | Wrong tier, hidden pricing, or misaligned entry point | Offer structure matches how this buyer wants to start |
| `form_friction` | Low Conversion Friction | High-friction ask, gated basics, or intimidating commitment | Effortless, transparent, low-risk next step |
| `differentiation` | Distinctiveness vs. Alternatives | Sounds identical to 10 other vendors or the status quo | Clear, defensible reason to choose this over alternatives |

## High-Leverage Experiments

- **A/B:** Benefit-led hero vs. category-literal hero; transparent pricing vs. "Contact Sales"; self-serve trial CTA vs. "Book a Demo".
- **What-If:** Arriving from a high-intent search query vs. a cold paid social click; visitor already evaluating Competitor X vs. building in-house.

## Optional Attention Heatmap

For a page screenshot supplied as a PNG, the default SUM condition is `3` (`user_interface`). Declare `intended_attention_target` in the variant before reactions, for example “Primary CTA and pricing link.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
