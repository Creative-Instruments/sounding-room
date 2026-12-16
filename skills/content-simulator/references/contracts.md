# Content Simulator Contracts

Closed JSON schemas for every file produced or consumed by `skills/content-simulator/`. All scripts use strict deterministic parsing and emit UTF-8 JSON with sorted keys where canonical stability matters.

---

## 1. `simulation-request.json` (`content-simulation-request-v1`)

Input to `scripts/plan_simulation.py`.

```json
{
  "schema_version": "content-simulation-request-v1",
  "simulation_id": "harborops-pricing-offer",
  "title": "HarborOps — Pricing Page & Offer Test",
  "decision_question": "How do operations leads respond to upfront pricing and a sandbox?",
  "channel": "pitch_and_pricing",
  "primary_goal_actions": ["book_call_or_buy"],
  "panel_preset": "standard",
  "panel_size": null,
  "comparison_design": "auto",
  "seed": 42,
  "panel_source": {
    "type": "saved_panel_json",
    "path": "/path/to/saved-audience-panel.json"
  },
  "variants": [
    {
      "variant_id": "contact-sales",
      "label": "Contact-Sales Baseline",
      "is_baseline": true,
      "subject_or_headline": "Keep a complete shift log",
      "body": "Track equipment handoffs across teams.",
      "cta": "Compare plans",
      "pricing_summary": "Contact Sales for pricing",
      "intended_attention_target": "Product benefit and Compare plans button",
      "assets": [
        {
          "asset_id": "baseline-screen",
          "path": "/path/to/harborops-baseline.png",
          "media_type": "image/png",
          "caption": "HarborOps contact-sales page"
        }
      ]
    },
    {
      "variant_id": "transparent-starter",
      "label": "Transparent Starter Tier ($49/mo) + 14-Day Sandbox",
      "subject_or_headline": "Keep a complete shift log",
      "body": "Track equipment handoffs across teams. Try it with sample data.",
      "cta": "Start a sandbox",
      "pricing_summary": "$49/month after a 14-day sandbox",
      "intended_attention_target": "Starter price and sandbox button",
      "saliency_condition": 3,
      "assets": [
        {
          "asset_id": "starter-screen",
          "path": "/path/to/harborops-starter.png",
          "media_type": "image/png",
          "caption": "HarborOps starter pricing page"
        }
      ]
    }
  ],
  "scenarios": [
    {
      "scenario_id": "baseline",
      "label": "Baseline Context",
      "is_baseline": true,
      "description": "Operations lead replacing a manual shift log.",
      "context_overrides": {
        "current_solution": "manual_spreadsheets"
      }
    }
  ],
  "ripple": {
    "enabled": false,
    "positive_seeds": 2,
    "critical_seeds": 2,
    "custom_seed_replies": []
  },
  "custom_channel": null
}
```

### Field Rules
- `variants`: 1 to 100 items.
  - `N = 1` with 1 scenario → mode `single_diagnostic`.
  - `N >= 2` with 1 scenario → mode `ab_comparison`.
  - Any `N >= 1` with `len(scenarios) >= 2` → mode `what_if` (supports both single-asset What-If and multi-variant × What-If matrices).
  - Visual variants may declare a plain-language `intended_attention_target` and integer `saliency_condition` (`0` natural scene mouse, `1` natural scene eye tracking, `2` commercial imagery, `3` user interface). Defaults are `2` for `social_and_pr` and `3` elsewhere. Supply PNG originals during planning if the run will use heatmaps.
- `channel`: one of `email`, `landing_page`, `pitch_and_pricing`, `social_and_pr`, `decks_and_longform`, `custom`.
- `custom_channel` (required only when `channel == "custom"`):
  ```json
  {
    "label": "Partner Co-Marketing Brief",
    "artifact_label": "Simulated Partner Reply",
    "actions": [
      {"id": "sign_on_now", "label": "Sign On Now", "polarity": "primary_goal"},
      {"id": "ask_for_budget_split", "label": "Ask for Budget Split", "polarity": "positive"},
      {"id": "defer_next_quarter", "label": "Defer to Next Quarter", "polarity": "neutral"},
      {"id": "decline_fit", "label": "Decline on Fit", "polarity": "negative"}
    ],
    "dimensions": [
      {"id": "audience_overlap", "label": "Audience Overlap", "low_anchor": "Weak fit", "high_anchor": "Exact fit"}
    ]
  }
  ```
- `panel_source.type`:
  - `saved_panel_json`: path to `saved-audience-panel.json` (v2 or v3).
  - `saved_panel_zip`: path to `audience-panel-package.zip` or `audience-panel-package-v3.zip`.
  - `inline`: provides `inline_audience` object directly inside `panel_source`:
    ```json
    {
      "type": "inline",
      "panel_name": "Operations Leads",
      "description": "Operations leads at multi-shift warehouses.",
      "segments": [
        {
          "segment_id": "shift-operations",
          "name": "Shift Operations",
          "weight": 0.6,
          "profiles": [
            {
              "profile_id": "warehouse-operations-lead",
              "display_name": "Warehouse Operations Lead",
              "role_context": "Oversees equipment handoffs across three shifts",
              "decision_context": "Can trial new software with a single shift",
              "motivations": ["Catch incomplete handoffs", "Reduce duplicate data entry"],
              "anxieties": ["A rollout could slow the first shift down"],
              "objections": ["Needs export access for incident reviews"],
              "proof_needs": ["Try a full handoff using sample equipment"]
            }
          ]
        }
      ]
    }
    ```
    If `segments` is omitted in `inline`, the planner creates a single segment and grounded profile from `description`.
- `panel_preset`: `pulse` (1 per profile), `quick` (18), `standard` (40), `large` (100), or `custom` (requires positive integer `panel_size`).
- `comparison_design`:
  - `auto`: chooses `single_exposure` for `N=1`, `paired_isolated` for `N=2–4`, `between_subject` for `N=5–100`.
  - `paired_isolated`: every panelist evaluates every variant in separate isolated worker contexts (exact matched comparison).
  - `between_subject`: distributes panelists across variants stratified by profile; if `N > panel_size`, assigns balanced minimal multi-item isolated slots so every variant gets coverage.
  - `side_by_side`: valid for `N=2–4`; each panelist evaluates variants in one counterbalanced call and records per-variant actions plus a preferred variant.

---

## 2. `simulation-plan.json` (`content-simulation-plan-v1`)

Frozen plan emitted by `scripts/plan_simulation.py`.

Top-level keys:
- `schema_version`: `"content-simulation-plan-v1"`
- `created_at`: UTC ISO-8601 timestamp
- `simulation_id`, `title`, `decision_question`, `mode`, `comparison_design`, `seed`
- `channel`: full resolved channel spec (`channel_id`, `label`, `artifact_type`, `artifact_label`, `actions[]`, `primary_goal_actions[]`, `dimensions[]`, `supports_public_ripple`)
- `panel`:
  - `source_type`, `panel_id`, `panel_name`, `panel_version`, `panel_sha256`
  - `preset`, `panel_size`, `grounded_profile_count`, `segment_count`
  - `segments[]` (ID, name, weight, description)
  - `profiles[]` (normalized grounded profiles with `grounded_profile_id`, `segment_id`, `segment_name`, `display_name`, `role_context`, `decision_context`, `motivations`, `anxieties`, `objections`, `proof_needs`, `weight`, `allocated_slots`)
  - `panelists[]` (frozen instantiated roster of `panel_size` panelists, each with `panelist_id`, `grounded_profile_id`, `segment_id`, `segment_name`, `display_name`, `replicate_index`, `situational_modifiers`)
- `variants[]`: normalized variants with `variant_id`, `label`, `is_baseline`, `subject_or_headline`, `body`, `cta`, `pricing_summary`, `assets[]`, and `claims[]`. Visual variants store the resolved `saliency_condition` and any `intended_attention_target`. Each local image stores `media_sha256` and the existing `content_hash`, both in `sha256:<hex>` form. Worker packets contain only blind asset metadata and the original test image.
- `scenarios[]`: normalized scenarios (`scenario_id`, `label`, `is_baseline`, `description`, `context_overrides`)
- `ripple`: `{enabled, positive_seeds, critical_seeds, custom_seed_replies}`
- `call_budget`:
  - `round1_jobs`: exact number of Round-1 worker calls
  - `round2_estimated_jobs`: exact planned Round-2 worker calls (0 if ripple disabled)
  - `total_planned_calls`: `round1_jobs + round2_estimated_jobs`

---

## 3. `round1-jobs.json` (`content-simulation-jobs-v1`)

Array of isolated worker jobs emitted by `scripts/plan_simulation.py`.

Each job contains:
- `job_id`: unique stable ID (e.g., `r1-p001-v01-s01`)
- `round`: `1`
- `simulation_id`, `mode`, `comparison_design`
- `panelist`: full frozen panelist snapshot (profile + `situational_modifiers`)
- `scenario`: `{scenario_id, label, description, context_overrides}`
- `channel`: `{channel_id, label, artifact_type, artifact_label, actions[], dimensions[]}`
- `exposure`:
  - For `single_exposure`, `paired_isolated`, and `between_subject`, the single item has a job-local `variant_id` such as `option-1`, a `blind_label`, and the creative fields.
  - For `side_by_side`, `items[]` contains blind items in the order of the blind IDs in `shown_order`.
  - Visual assets expose only a blind asset ID, verified image type, and caption. Use the asset's position in the canonical variant to retrieve an attachment on the dispatcher side.
- `claim_map` maps blind claim IDs such as `claim-1` to the original claim IDs for each blind option. Workers see only the blind claim IDs and claim text.
- `variant_map`: private mapping from each job-local blind ID to its canonical variant ID. Pass the exposure to the worker and keep the map, canonical labels, and local file paths with the dispatcher.

---

## 4. `round1-responses.jsonl` (`content-simulation-round1-response-v1`)

One JSON object per line returned by each Round-1 worker.

For single-item jobs (`single_exposure`, `paired_isolated`, `between_subject`):
```json
{
  "schema_version": "content-simulation-round1-response-v1",
  "job_id": "r1-p001-v01-s01",
  "round": 1,
  "panelist_id": "panelist-001",
  "variant_id": "option-1",
  "scenario_id": "baseline",
  "action": "book_call_or_buy",
  "confidence": 4,
  "dimensions": {
    "problem_fit": 5,
    "roi_believability": 4,
    "price_value_ratio": 4,
    "scope_clarity": 4,
    "risk_reversal": 3,
    "urgency": 4
  },
  "claim_ratings": {},
  "reaction_summary": "The monthly price fits my budget, and the sandbox lets me test a handoff before paying.",
  "artifact_text": "I'll try the sandbox with sample equipment and see whether I can export a shift log.",
  "top_objection": "I need to know whether three shift leads can use one Starter account.",
  "top_tip": "Show the Starter seat limit next to the price."
}
```

For `side_by_side` jobs, either emit one line per evaluated variant referencing the same `job_id` with `variant_id` and optional `preferred_variant_id`, OR emit a single `side_by_side` record with `"evaluations": [ ... ]` and `"preferred_variant_id"`. Echo the blind IDs in both forms. Include `preference_reason` with the preference. If sending separate lines, repeat the same preference and reason on each line. The summary counts one preference per completed job.

### Validation Rules
- `job_id` must exist in `round1-jobs.json`. The panelist, scenario, and blind variant ID must belong to that exact job. Each job and variant pair may be counted once.
- `action` must be a valid action ID from the plan's channel ladder.
- Every required channel dimension must be an integer `1..5`.
- `confidence` (optional, default `3`) must be an integer `1..5`.
- `reaction_summary` and `artifact_text` must be non-empty strings.

---

## 5. `round2-ripple-jobs.json` & `round2-responses.jsonl`

Generated by `scripts/plan_simulation.py --ripple-from <run_dir> --output-dir <run_dir>`.

Round-2 jobs have `round: 2` and a sequential ID such as `r2-0001`, with at least four digits.
- The panelist snapshot, scenario, blind content exposure, and private `variant_map` for the dispatcher
- `round1_stance`: `{action, reaction_summary, artifact_text}` (the panelist's own Round-1 output)
- `public_thread_context` contains peer replies, excluding the recipient's own reply:
  - `supportive_replies[]` contains `{seed_id, panelist_id, stance: "supportive", speaker_profile, action, text}`.
  - `critical_replies[]` contains `{seed_id, panelist_id, stance: "critical", speaker_profile, action, text}`.
  - A custom seed uses a `custom-seed-*` ID and omits `panelist_id`.

A Round-2 response must match the assigned job ID, panelist, scenario, and blind variant ID. Each planned job is accepted at most once.

Each Round-2 response line (`schema_version: "content-simulation-round2-response-v1"`):
```json
{
  "schema_version": "content-simulation-round2-response-v1",
  "job_id": "r2-0001",
  "round": 2,
  "panelist_id": "panelist-001",
  "variant_id": "option-1",
  "scenario_id": "baseline",
  "round1_action": "save_or_like",
  "round2_action": "skeptical_comment",
  "shift_direction": "tipped_negative",
  "social_influence_note": "Seeing two agency owners call out the hidden fee structure made me rethink endorsing this publicly.",
  "round2_artifact_text": "Fair point in the thread above — how are you handling overage fees on smaller retainers?"
}
```

Allowed `shift_direction` values: `held_firm`, `converted_positive`, `softened_positive`, `tipped_negative`, `escalated_negative` (the aggregator also computes deterministic shift polarity from the resolved primary goal actions and the ordered action ladder).

---

## 6. `simulation-results.json` (`content-simulation-results-v1`)

Deterministic output of `scripts/aggregate_simulation.py`.

Top-level keys:
- `schema_version`: `"content-simulation-results-v1"`
- `generated_at`, `simulation_id`, `title`, `decision_question`, `mode`, `comparison_design`
- `reminder`: `"Reminder: this is a simulated audience panel."`
- `channel`: full channel spec
- `panel_summary`: `{panel_name, source_type, preset, panel_size, grounded_profile_count, segment_count, segments[]}`
- `counts`: `{planned_round1_jobs, accepted_round1_records, rejected_round1_records, unique_panelists_round1, planned_round2_jobs, accepted_round2_records, rejected_round2_records}`
- `baseline_variant_id`, `baseline_scenario_id`
- `cells[]`: one entry per `(variant_id, scenario_id)` containing:
  - `variant_id`, `variant_label`, `is_baseline_variant`, `scenario_id`, `scenario_label`, `is_baseline_scenario`
  - `n`, `unique_panelists`, `unique_profiles`
  - `primary_goal_rate`, `primary_goal_count`, `primary_goal_ci95` (`[low, high]` legacy Wilson interval for simulated draws only)
  - `positive_rate`, `neutral_rate`, `negative_rate`
  - `action_distribution[]`: ordered list of `{id, label, polarity, count, share, pct}`
  - `dimension_means`: `{dim_id: {label, mean, min, max, count}}`
  - `overall_dimension_mean`: float
  - `claim_means`: `{claim_id: {text, mean, count}}` (if claims present)
  - `segment_breakdown[]`: per segment `{segment_id, segment_name, n, primary_goal_rate, positive_rate, negative_rate, action_distribution[], dimension_means}`
  - `profile_breakdown[]`: per grounded profile `{grounded_profile_id, display_name, segment_id, segment_name, n, primary_goal_rate, top_action}`
  - `weakest_dimensions[]` & `strongest_dimensions[]`
  - `top_objections[]`, `top_tips[]`, `representative_artifacts[]`
- `variant_comparison` (present when `len(variants) >= 2` on baseline scenario):
  - `scenario_id`, `baseline_variant_id`, `winner_status`, per-variant `coverage`, and the winner fields. The winner fields are null when any variant has no accepted baseline response or has fewer than 80% of its planned baseline responses.
  - `ranked_variants[]`: contains observed outcomes, ordered by `primary_goal_rate` desc, `positive_rate` desc, `overall_dimension_mean` desc; each entry includes `delta_primary_goal_pts`, `delta_positive_pts`, `delta_negative_pts`, `action_deltas[]`, `dimension_deltas[]`, `segment_deltas[]`, and (when paired) `paired_shifts: {upgraded_to_goal, downgraded_from_goal, improved_ladder, worsened_ladder, unchanged, paired_n}`
  - Segment rates are null for unobserved segments. A segment delta requires responses for both variants.
- `side_by_side_preferences` holds per-scenario vote totals, canonical variant counts and shares, and verbatim reasons from completed side-by-side jobs. See `dropped_side_by_side_preferences` and `dropped_side_by_side_preference_reasons` for submitted votes excluded from the totals.
- `what_if_comparisons[]` (present when `len(scenarios) >= 2`):
  - Each entry has a `comparison_status` and baseline and scenario coverage. A comparison needs at least 80% of each cell's planned responses and at least one response per cell. Incomplete entries have null comparison deltas and no paired shifts.
  - A complete entry has exact `delta_primary_goal_pts`, `delta_positive_pts`, `delta_negative_pts`, `action_deltas[]`, `dimension_deltas[]`, `segment_deltas[]`, and exact `paired_shifts` + transition counts (`baseline_action -> scenario_action`).
- `ripple_analysis` (present when Round-2 responses exist):
  - `cells[]`: per `(variant_id, scenario_id)` with `n_paired`, `round1_primary_goal_rate`, `round2_primary_goal_rate`, `delta_primary_goal_pts`, `round1_negative_rate`, `round2_negative_rate`, `delta_negative_pts`, `held_firm_count`, `held_firm_rate`, `shifted_positive_count`, `shifted_positive_rate`, `shifted_negative_count`, `shifted_negative_rate`, `tipped_into_backlash_count`, `tipped_into_backlash_rate`, `resilience_status` (`resilient`, `watch`, `pile_on_risk`), `transition_matrix[]`, `seed_replies`, and `top_shift_quotes[]`.
- `revision_priorities[]`: deterministically ranked friction items derived from weakest dimensions, drop-off actions, and objections.
- `reactions[]`: normalized, render-ready list of individual Round-1 (+ matched Round-2 when present) reactions for the HTML readout's filterable Individual Reactions tab and CSV export.
- `saliency`: optional validated attention evidence, added only with `--saliency-index`. The export embeds the original and overlay PNGs as data URIs alongside their hashes and metadata. Local asset paths stay in the plan and index. Heatmaps leave all reaction-derived fields unchanged.

---

## 7. `synthesis.json` (`content-simulation-synthesis-v1`, optional)

Optional qualitative synthesis generated by `agents/synthesis-prompt.md` and merged into the HTML readout when present.

```json
{
  "schema_version": "content-simulation-synthesis-v1",
  "executive_headline": "The $49 starter offer with a sandbox lifted simulated uptake by 32.0 percentage points (24.0% to 56.0%).",
  "executive_takeaway": "Operations leads liked seeing the price upfront and wanted to confirm the Starter seat limit.",
  "what_worked": [
    "The sample data made a trial feel possible without contacting IT."
  ],
  "where_it_stalled": [
    "Leads who cover several shifts hesitated over the unknown seat limit."
  ],
  "recommended_edits": [
    {
      "priority": "high",
      "target": "Starter offer",
      "change": "State the included seat count beside the monthly price.",
      "expected_impact": "Helps multi-shift leads check whether Starter will cover their team."
    }
  ],
  "what_if_takeaway": null,
  "ripple_takeaway": null
}
```

The optional `response-lookup.json` export maps each round and job ID to the canonical variant and claim IDs used in the results. Pair it with the raw response exports, which retain their original blind IDs.

## 8. `saliency-index.json` (`content-simulation-saliency-index-v1`, optional)

The index contains `simulation_id`, `status: "available"`, `provider`, `generated_after_reactions_utc`, and `entries[]`. The runner writes `SUM` or `imported_heatmap`. The aggregator also accepts `another_computational_provider` with the same evidence contract.

- Provide one row per planned image, keyed by `variant_id` and 1-based `asset_position`. Each row contains `provider`, `condition`, `condition_label`, `intended_attention_target` (null if undeclared), `original_path`, `original_sha256`, `overlay_path`, and `overlay_sha256`. Paths may be absolute or relative to the index. Both images must be valid PNGs with matching dimensions. Original bytes must match the planned image hash (`content_hash` also works in older plans). Both index digests use `sha256:<hex>`.
- Start the runner after all Round-1 and requested Round-2 reactions are collected. Its timestamp records the start of inference or indexing. The dispatcher supplies `collected_at` or `completed_at` in response records as timezone-aware ISO 8601. Pass `--responses` with complete Round-1 response JSONL. The runner also checks any Round-2 response file next to the plan. Aggregation requires complete Round-1 coverage and verifies that the index timestamp follows the plan and every reaction timestamp.
- For imports, supply the overlay made for the exact planned original and first reveal it after reactions. The index verifies the exact input and overlay bytes and their dimensions. The dispatcher supplies the external overlay's provenance.

## Optional reaction elicitation and diagnostics

- `sampling_mode` defaults to `standard`. In `verbalized` and `verbalized_tail` jobs, the worker follows `sampling_instruction` and may replace the response fields with `candidates`. Each entry contains an estimated `probability` in (0, 1] and a full `response` object. The outer record retains the job identity and collection timestamp. Side-by-side candidates contain all evaluations and the preference. One seeded draw per job uses all submitted probabilities as relative weights. In explicit `verbalized_tail` mode, weights at or below 0.10 take priority when present. Legacy response rows still work.
- The planner includes `pricing_frame` for Pitch & Pricing and What-If studies in which the scenario text or changed overrides indicate an offer or price change. It gives all jobs in the study the same instruction without naming variants. Optional `voice_samples`, `contradictions`, and `private_constraints` are worker inputs. Keep them out of responses and shared exports.
- `--ssr-mode lexical|local-dense` adds `ssr` to each result cell. Each cell reports the backend, status, and scored and unscored counts. Only dense cells with scored responses include five ordered `pmf` values, `expected_rating`, `entropy_bits`, and `variance`. Lexical cells use `non_diagnostic_smoke` and count responses with trigram overlap. These are computed from the accepted free-text reactions. `off` is the default. The standalone vector backend accepts a JSON object containing `response` (one vector) and `anchor_sets` (arrays of five vectors each in rating order).
- `response_quality` records Distinct-1/2, the largest within-segment verbatim and four-gram duplicate shares, the largest top-box share, top-box collapse, cliché hits per 100 words, warning codes, and the sample-size note. Text comparisons are within the same exposure and segment. Duplicate warnings require at least half of three or more comparable responses to repeat. Top-box warnings require more than 85% at the maximum of a single rating scale, at least five ratings, and normalized variance at or below 0.01. Cliché warnings require at least two text entries and a 15% share. These checks are diagnostic heuristics. The readout only shows plain-language warnings.
