# Content Simulator

**SoundingRoom · Creative Instruments**

Simulate how your target audience reacts to — and acts on — **any piece of content, pitch, offer, or pricing variation**, not just finished ads. Diagnose a single draft, run blind A/B tests up to 100 variants, flip context with What-If re-runs, or preview a Round-2 social ripple — all delivered in an offline executive HTML readout.

![Content Simulator readout showing HarborOps Pricing Page and Offer Test with +35.0 pt primary goal lift](../../docs/screenshots/soundingroom-content-simulator.png)

*Reminder: this is a simulated audience panel.*

## Example prompts

- **Blind A/B Pricing Page Test:** *"Compare these two SaaS pricing pages (Contact-Sales Gate vs. Transparent $49/mo Starter Tier + 14-Day Sandbox) across our mid-market operations leads panel using the `standard` preset. Show me which one lifts trial signups."*
- **Single-Asset Diagnostic:** *"Run a `quick` diagnostic on this cold outbound email against VP Engineering buyers and give me the top 3 revision priorities."*
- **What-If Re-Run:** *"Re-run the winning pricing page assuming the buyer's team just froze new software budgets for the quarter."*

## Four simulation modes

- **Single-Asset Diagnostic (`N = 1`):** Drop in one cold email, landing page, pricing table, sales offer, LinkedIn post, press release, sales deck, article, or script (copy and/or screenshots) to see likely action outcomes, diagnostic scores, realistic replies, and prioritized edits.
- **A/B & Multi-Variant Comparison (`N = 2–100`):** Run blind, counterbalanced comparisons and measure exact percentage-point shifts across every channel action and audience segment.
- **What-If Scenario Re-Runs:** Hold the content and panel constant while flipping a real-world condition (competitor lock-in, cold outreach vs. warm referral, post-price-hike timing) to measure how behavior shifts.
- **Round-2 Public Ripple (Social & PR):** Collect isolated Round-1 reactions first, then expose the panel to the sharpest supportive and critical Round-1 comments to check whether sentiment holds or triggers a pile-on.

## Channel playbooks

| Channel | Native Action Ladder |
| --- | --- |
| **Email** (`email`) | Reply / Book → Click CTA → Forward Internally → Save for Later → Open & Delete → Ignore Subject → Mark Spam |
| **Landing Page** (`landing_page`) | Convert Now → Check Pricing / Proof → Bookmark & Compare → Drop at Form → Bounce at Hero |
| **Pitch & Pricing** (`pitch_and_pricing`) | Book Call / Buy → Reply with Question → Request Lower Tier / Proof → Stall / Revisit Later → Pass on Price → Pass on Relevance |
| **Social & PR** (`social_and_pr`) | Amplify / Share → Comment Positive → Save / Like → Scroll Past → Skeptical Comment → Quote-Critique / Backlash |
| **Decks & Longform** (`decks_and_longform`) | Champion Internally → Read & Follow Up → Skim & Park → Tune Out Midway → Challenge Premise |
| **Custom** (`custom`) | Define your own ordered action ladder and primary success goal |

## Panel compatibility & presets

- Accepts any saved **Audience Panel Builder** panel (`saved-audience-panel.json` v2/v3 or `audience-panel-package.zip` / `audience-panel-package-v3.zip`), or a quick inline audience description.
- Five presets: `pulse` (1 per profile), `quick` (18), `standard` (40), `large` (100), and `custom` (any positive integer), with planned call counts shown upfront before dispatch.

## Outputs & local CLI

Every run writes deterministic JSON/JSONL artifacts (`simulation-plan.json`, `round1-jobs.json`, `round1-responses.jsonl`, `simulation-results.json`, `synthesis.json`) and a single-file offline `simulation-readout.html` with interactive tabs, SVG action bars, segment filters, verbatim reactions, and JSON/CSV downloads.

Open the reading key to interpret the scores and expand individual quotes for the panelist's full response. For image variants, collect panel reactions before running `run_content_saliency.py` with SUM or imported heatmaps. Pass the resulting index to `aggregate_simulation.py --saliency-index` to add the **Attention Heatmap** tab. It shows where each image is predicted to draw attention.

```bash
# 1. Plan the simulation and check planned call counts
python3 skills/content-simulator/scripts/plan_simulation.py \
  --request run_dir/simulation-request.json \
  --output-dir run_dir

# 2. (Optional) Generate Round-2 Public Ripple jobs after Round-1 responses
python3 skills/content-simulator/scripts/plan_simulation.py \
  --ripple-from run_dir \
  --output-dir run_dir

# 3. Aggregate deterministically
python3 skills/content-simulator/scripts/aggregate_simulation.py \
  --run-dir run_dir

# 4. Render the self-contained HTML readout
python3 skills/content-simulator/scripts/render_simulation_html.py \
  --run-dir run_dir \
  --output run_dir/simulation-readout.html
```

## Reference

- [Skill instructions](SKILL.md)
- [JSON contracts](references/contracts.md)

## Optional elicitation and rating diagnostics

- **Verbalized sampling** is available through `plan_simulation.py --sampling-mode verbalized`. Workers give five plausible responses with estimated probabilities. The aggregator draws from all candidates in proportion to their stated probabilities. Choose `verbalized_tail` to restrict the draw to candidates at or below 0.10 when available. One response counts per job. [Verbalized Sampling](https://arxiv.org/abs/2510.01171)
- **Semantic Similarity Rating** supports an offline lexical smoke check through `aggregate_simulation.py --ssr-mode lexical`. The lexical backend reports trigram overlap as `non_diagnostic_smoke`. For an intent diagnostic, use `--ssr-mode local-dense --ssr-model-path <model-directory>` with installed `sentence-transformers` and NumPy and an already provisioned all-MiniLM-L6-v2 model. The scorer only loads local files. The standalone `scripts/ssr_scorer.py --help` also covers precomputed vectors and opening-sentence scoring. The five ordered anchor sets cover rejection through strong action intent. The published purchase-intent study used different anchors, embeddings, and human survey data, so its validation figures do not measure these local backends. [Maier et al.](https://arxiv.org/abs/2510.08338), [PyMC Labs implementation](https://github.com/pymc-labs/semantic-similarity-rating)
- **Response quality** metrics are in the results JSON. The report shows a plain-language alert only when a check fires. A larger set of simulated responses provides more modeled perspectives without increasing statistical confidence about real people. [Bisbee et al.](https://www.cambridge.org/core/journals/political-analysis/article/synthetic-replacements-for-human-survey-data-the-perils-of-large-language-models/B92267DC26195C7F36E63EA04A47D2FE)
