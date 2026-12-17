---
name: content-simulator
version: 1.0.0
license: Apache-2.0
description: Simulate how target audiences react to and act on any piece of content, pitch, offer, or pricing variation — single-asset diagnostics (N=1), blind A/B and multi-variant experiments (N=2–100), What-If scenario re-runs, and optional Round-2 Public Ripple checks for social and PR. Supports emails, landing pages, proposals and pricing tables, social/PR posts, decks, articles, and scripts, using saved SoundingRoom audience panels (JSON or ZIP) or quick inline audiences, panel-size presets up to 100+, deterministic Python aggregation, and a client-ready self-contained HTML readout. Trigger for requests such as "simulate how this email will perform", "compare a contact-sales page with a self-serve starter offer", "compare these pricing tiers", "run a what-if if we raise prices", "check if this LinkedIn post risks backlash", or "stress-test this landing page with our CFO panel."
---

# Content Simulator

**SoundingRoom · Creative Instruments**

Simulate how your target audience responds to and acts on **any type of content, pitch, offer, or pricing variation**—from a single draft email or landing page (`N = 1`) to blind A/B and multi-variant tests (`N = 2–100`), counterfactual What-If re-runs, and Round-2 Public Ripple checks for public-facing social or PR posts.

> **Tone rule:** Include one clean, concise note at the top of outputs and HTML readouts: *"Reminder: this is a simulated audience panel."* Do not add repeated disclaimers or walls of caveats.

---

## Three Simulation Modes

1. **Single-Asset Diagnostic (`N = 1`)**
   - Drop in one email, landing page, proposal, pricing table, LinkedIn post, press announcement, deck, article, or script (copy and/or screenshots/slides).
   - Produces a channel-native behavioral action distribution, diagnostic driver scores (1–5), realistic in-character reactions/artifacts (e.g., simulated replies, scroll-past thoughts, internal forwards), segment splits, and ranked revision priorities.
2. **A/B & Multi-Variant Comparison (`N = 2–100`)**
   - Run a blind, counterbalanced comparison. For example, test HarborOps’s contact-sales baseline against its $49/month starter tier with a 14-day sandbox, or compare three launch email subject lines.
   - Uses **paired isolated contexts** by default for `N = 2–4` (each panelist evaluates each variant in a separate, fresh, blind context with counterbalanced ordering so panelist mix is identical without side-by-side bias) and **stratified between-subject** (or balanced partial blocks) for `N = 5–100` to keep call counts practical. Optional `side_by_side` mode is available for `N = 2–4` when direct comparative commentary is preferred.
   - Measures exact percentage-point shifts across every action outcome, diagnostic dimension, and audience segment.
3. **What-If Scenario Re-Run**
   - Re-runs the exact same content against the exact same frozen panel while flipping one or more context variables—for example, buyer currently uses Competitor X vs. spreadsheets, announcing right after a price hike, or cold outreach vs. warm referral.
   - Measures deterministic before/after action and driver deltas on the identical panel roster.

### Optional Round-2 "Public Ripple" Pass (Social & PR)

For public-facing content (LinkedIn posts, X/Threads, PR statements, executive announcements, product launches):
- **Round 1** always runs isolated per panelist first so initial reactions are uncontaminated.
- **Round 2 (optional)** selects the sharpest supportive and sharpest critical Round-1 public replies/quote-posts, exposes each panelist to the original post + their own Round-1 stance + those replies, and measures whether support holds firm, converts positive, or tips into skepticism/backlash.

---

## Supported Channels & Playbooks

Select the matching channel playbook (read only the channel file needed for the current run):

| Channel ID | Use For | Playbook |
|---|---|---|
| `email` | Cold outreach, sales follow-ups, nurture emails, newsletters, lifecycle promos | `references/channels/email.md` |
| `landing_page` | Homepage heroes, campaign landing pages, pricing pages, signup/demo pages | `references/channels/landing-page.md` |
| `pitch_and_pricing` | Proposals, offers, proof points, pricing tables & tiers | `references/channels/pitch-and-pricing.md` |
| `social_and_pr` | Organic LinkedIn/X/Instagram posts, thought leadership, PR releases, exec comms (supports Public Ripple) | `references/channels/social-and-pr.md` |
| `decks_and_longform` | Sales decks, board memos, whitepapers, blog articles, webinars, video scripts | `references/channels/decks-and-longform.md` |
| `custom` | Anything else with a user-defined action ladder and primary success goal | `references/channels/custom.md` |

---

## Panel Sources & Size Presets

### Compatible Audience Sources
- **Saved SoundingRoom / Audience Panel Builder panels:**
  - `saved-audience-panel.json` (`saved-audience-panel-v2` or `saved-audience-panel-v3`)
  - `audience-panel-package.zip` or `audience-panel-package-v3.zip` (reads `saved-audience-panel.json` and, when present in v3 ZIPs, honors `panel-composition-plan.json` effective profile weights)
- **Quick inline audience spec:** A plain-language audience description or lightweight segment/profile list right inside the simulation request when the user wants to run immediately without building a full saved panel first.

### Panel-Size Presets

| Preset | Default Panelists | Best For |
|---|---|---|
| `pulse` | 1 per grounded profile | Fast directional sanity check |
| `quick` | 18, or the grounded profile count when that count is higher | Rapid single-asset diagnostic or 2-variant A/B check |
| `standard` | 40, or the grounded profile count when that count is higher | Client-ready A/B, pricing, or What-If comparison |
| `large` | 100 | High-resolution segment breakdowns & social/PR ripple tests |
| `custom` | Any positive integer | Exact budget or stakeholder-requested panel size |

When expanding 6–15 grounded profiles into 30–100+ panelists, `scripts/plan_simulation.py` uses deterministic largest-remainder weighting and stratified situational modifiers (attention budget, skepticism posture, timing pressure, buying authority nuance) so replicates stay grounded in their profile without producing repetitive clones.

---

## Routing Table

| Phase | Read or Run |
|---|---|
| Schema & file contracts | `references/contracts.md` |
| Channel-specific action ladder & dimensions | `references/channels/<channel>.md` |
| Build frozen plan & Round-1 job assignments | `python3 scripts/plan_simulation.py --request <req.json> --output-dir <run_dir>` |
| Build optional Round-2 Public Ripple jobs | `python3 scripts/plan_simulation.py --ripple-from <run_dir> --output-dir <run_dir>` |
| Dispatch Round-1 isolated panelist workers | `agents/round1-panelist-prompt.md` |
| Dispatch Round-2 ripple workers (when enabled) | `agents/round2-ripple-prompt.md` |
| Optional post-reaction attention heatmaps | `python3 scripts/run_content_saliency.py --plan <run_dir>/simulation-plan.json --responses <run_dir>/round1-responses.jsonl --provider sum --sum-repo <SUM checkout>` |
| Deterministic aggregation & delta math | `python3 scripts/aggregate_simulation.py --run-dir <run_dir>` |
| Qualitative themes & revision synthesis | `agents/synthesis-prompt.md` |
| Render self-contained client HTML readout | `python3 scripts/render_simulation_html.py --run-dir <run_dir> --output <readout.html>` |

---

## Workflow

### Step 1 — Intake & Simulation Spec
Collect only what is missing:
1. **Content variant(s):** Exact copy and/or image/slide paths (`N = 1` for diagnostic, `N = 2–100` for comparison). Mark one variant `is_baseline: true` for comparisons (defaults to the first variant).
2. **Channel:** Pick one of the 6 channel playbooks (or define `custom_actions` for `custom`). Confirm which action(s) count as the **primary goal** if different from the channel default.
3. **Audience:** Path to a saved panel JSON/ZIP, or an inline audience description/segment list.
4. **Panel-size preset:** `pulse`, `quick` (18), `standard` (40), `large` (100), or `custom` (`N`).
5. **Optional extensions:**
   - **What-If scenarios:** Baseline context + 1 or more counterfactual scenarios with explicit `context_overrides`.
   - **Public Ripple (Round 2):** Offer automatically for `social_and_pr` (optional on any other channel).
   - **Structured claim ratings:** Optional list of specific claims/proof points to score 1–5 for believability.

Write the normalized request to `<run_dir>/simulation-request.json`.

### Step 2 — Plan & Show Call Count Before Dispatch
Run the deterministic planner:

```bash
python3 scripts/plan_simulation.py \
  --request <run_dir>/simulation-request.json \
  --output-dir <run_dir>
```

This creates:
- `<run_dir>/simulation-plan.json` (frozen panel roster, channel ladder, scenarios, comparison design, planned call counts)
- `<run_dir>/round1-jobs.json` (isolated, blind, counterbalanced worker assignments)

**Pause and show the user the planned scope before dispatching workers:**
- Mode (`single_diagnostic`, `ab_comparison`, `what_if`), channel, and primary goal action(s)
- Panel source, grounded profiles count, panelist count (`panel_size`), and preset
- Planned Round-1 model calls (plus estimated Round-2 calls if Public Ripple is enabled)

Proceed once the user confirms (or immediately if the user already authorized the preset/size in their prompt).

### Step 3 — Run Round-1 Isolated Panelists
Dispatch each job in `<run_dir>/round1-jobs.json` in a **fresh, isolated context** using `agents/round1-panelist-prompt.md`.
- Every job exposes the panelist only to its assigned blind content (and scenario context overrides if What-If).
- Send only the fields listed in the worker prompt. Keep each job's `variant_map` and the full plan private. For an image, resolve its path from the matching canonical variant and asset position in the local plan. Attach it under its blind asset ID without forwarding the local path or original filename.
- Keep attention targets, condition codes, hashes, heatmaps, and saliency metadata out of both rounds. Attach only original test images.
- Never leak variant names or other panelists' responses into a Round-1 worker.
- Ask for the free-text reaction and sharpest objection before any action or rating. Pass optional persona fields and the planner's pricing frame only to the assigned worker.
- If the user wants a wider range of plausible reactions, plan with `--sampling-mode verbalized` and forward the sampling instruction. Each job still counts as one call; the aggregator draws one complete response per job in proportion to the stated probabilities. Use `verbalized_tail` for explicit tail-prioritized sampling.
- Collect valid JSON records into `<run_dir>/round1-responses.jsonl` (one JSON object per line).
- Stamp each response record with a timezone-aware `collected_at` when you save it. Apply the same stamp to each collected Round-2 record.

### Step 4 — Optional Round-2 Public Ripple Pass
If `ripple.enabled` is true:
1. Run Round-1 aggregation first (`aggregate_simulation.py`) or let the ripple planner pick top supportive & critical Round-1 replies:
   ```bash
   python3 scripts/plan_simulation.py \
     --ripple-from <run_dir> \
     --output-dir <run_dir>
   ```
   This writes `<run_dir>/round2-ripple-jobs.json` with a peer thread per recipient. Each thread excludes that panelist's own reply.
2. Dispatch each job in `<run_dir>/round2-ripple-jobs.json` using `agents/round2-ripple-prompt.md`.
3. Write responses to `<run_dir>/round2-responses.jsonl`.

### Optional Attention Heatmaps

To include an attention heatmap, supply the exact original PNG in each visual variant's `assets` during planning. Use `intended_attention_target` to record the intended focal area in plain language before reactions, for example “Starter price and sandbox button.” The planner defaults to SUM condition `3` (user interface) for layout-led channels and `2` (commercial imagery) for Social & PR. A variant can set `saliency_condition` to another condition when the imagery calls for it.

After collecting all planned reactions, including Public Ripple when enabled, run SUM with an existing checkout or import overlays produced for the exact PNGs used in the run:

```bash
python3 scripts/run_content_saliency.py --plan <run_dir>/simulation-plan.json \
  --responses <run_dir>/round1-responses.jsonl --provider sum --sum-repo <SUM checkout>

python3 scripts/run_content_saliency.py --plan <run_dir>/simulation-plan.json \
  --responses <run_dir>/round1-responses.jsonl --provider imported_heatmap --overlay contact-sales=<baseline-overlay.png> \
  --overlay transparent-starter=<starter-overlay.png>
```

Run one provider route. Import one same-size PNG overlay per planned image. The first image uses `variant_id=path`, and additional images use `variant_id:2=path`, `variant_id:3=path`, and so on. Use the returned `saliency-index.json` with `aggregate_simulation.py --run-dir <run_dir> --saliency-index <index>`. Text-only runs and runs without heatmaps use the regular aggregation command.

Aggregation saves image paths relative to the run folder, along with hashes and dimensions. It copies external images into the run so it can be moved as a unit. The renderer checks both files again before embedding them, with a 5 MB cap per image. The readout compares the original and overlay under **Attention Heatmap**. Predicted visual prominence is a diagnostic for layout and placement. All simulated reactions, scores, winners, lifts, What-If deltas, and Public Ripple outcomes come from the same reaction records.

### Step 5 — Deterministic Aggregation (Python Only)
Run the aggregator so **all percentages, deltas, segment splits, What-If shifts, and Ripple transition matrices are calculated deterministically in Python**—never by an LLM:

```bash
python3 scripts/aggregate_simulation.py --run-dir <run_dir>
```

This writes `<run_dir>/simulation-results.json`. Check `variant_comparison.winner_status` before naming a winner. Each compared variant needs responses to at least 80% of its planned baseline exposures and at least one accepted response.

### Step 6 — Qualitative Synthesis (Without Recalculating)
Pass `<run_dir>/simulation-results.json` and representative verbatim records to `agents/synthesis-prompt.md` to generate `<run_dir>/synthesis.json` (executive narrative, why the winner won or where a single asset stalled, key objections, and concrete copy/offer edits). The synthesis prompt must read numbers from `simulation-results.json` verbatim and never alter or recompute them. If comparison coverage is incomplete, describe the observed reactions and the missing coverage. When the JSON flags repeated wording, stock phrases, or unusually uniform ratings, qualify the affected conclusions. More simulated responses do not increase statistical confidence about real people.

For an optional text-based intent diagnostic in the machine-readable results, use `--ssr-mode local-dense` with an already provisioned model. The standalone scorer also accepts supplied dense vectors. Use `--ssr-mode lexical` for a `non_diagnostic_smoke` check of text overlap. Inputs without signal remain `unscored`. The action counts and rankings come from the accepted action choices.

### Step 7 — Render Client-Ready HTML Readout
Render the self-contained HTML report:

```bash
python3 scripts/render_simulation_html.py \
  --run-dir <run_dir> \
  --output <run_dir>/simulation-readout.html
```

Present the concise executive headline in chat (starting with the single reminder: *"Reminder: this is a simulated audience panel."*) along with the path to `simulation-readout.html` and key next-step edits.

---

## Guardrails

- **Never do math in prompts:** Action distributions, primary goal rates, percentage-point deltas, What-If shifts, and Ripple transitions must always come from `scripts/aggregate_simulation.py`.
- **Keep Round 1 isolated:** Never show other panelists' replies during Round 1; social exposure belongs exclusively in Round 2 Public Ripple.
- **Blind labels in A/B tests:** Use the planner's `blind_label` in Round-1 prompts and keep internal variant titles private.
- **Offline readout:** Content Simulator’s Python scripts use the standard library, and the HTML readout embeds its images, CSS, JavaScript, and fonts. Optional dense scoring requires a locally installed model and Python dependencies. The optional SUM route calls a prepared SUM checkout. A supplied `--from-pretrained` model can require a download through SUM.
- **One clean reminder:** State *"Reminder: this is a simulated audience panel."* once at the top of chat summaries and once in the HTML readout header. Do not clutter outputs with repeated legalistic caveats.
