# Crisis Simulator JSON contracts

## Brief and roster

A brief describes what is known, when it becomes visible and which response drafts should be tested. Observations are cumulative through their release stage. Set `audience` to `"public"` or a nonempty array of stakeholder group IDs. Always mark internal facts and drafts with their intended audience. Omitting `audience` makes the item public to the panel.

```json
{
  "title": "Delayed bookings at Alder Transit",
  "organization": "Alder Transit",
  "public_incident": "A checkout outage interrupted ticket purchases on Monday morning.",
  "observations": [
    {"stage": 1, "audience": ["affected_customers"], "text": "Some declined purchases still triggered a temporary card hold."},
    {"stage": 1, "audience": ["employees_internal"], "text": "Support is waiting on an internal script for duplicate-charge questions."},
    {"stage": 3, "audience": "public", "text": "The status page says ticket checkout is available again."}
  ],
  "statements": [
    {"id": "A", "label": "Status update", "kind": "holding_statement", "audience": "public", "text": "We are aware of the situation and are investigating."},
    {"id": "B", "label": "Customer FAQ", "kind": "faq", "audience": "public", "text": "We interrupted ticket purchases this morning. We are checking card holds and will post a status update at 1 p.m."}
  ]
}
```

Each of the 1–3 statements has a unique ID and exact nonempty text. `label` defaults to the ID. `kind` is `holding_statement` (default), `ceo_email`, or `faq`. Include enough of the original layout in `text` to preserve meaning. Release stage defaults to 1. The brief's title is display metadata and the `public_incident` is visible in every packet.

```json
{
  "profiles": [
    {"id": "commuter", "group": "affected_customers", "name": "Daily commuter", "profile": "Needs a ticket immediately. A payment hold could put a second ticket out of reach."},
    {"id": "transit-desk", "group": "skeptical_journalists", "name": "Transit reporter", "profile": "Checks incident timelines and asks who was affected and whether customers need to take action."},
    {"id": "desk-agent", "group": "employees_internal", "name": "Phone support agent", "profile": "Needs to tell customers when holds will clear and whom to direct urgent cases to."}
  ]
}
```

Roster IDs and group IDs use letters, numbers, hyphens or underscores. `name` defaults to the profile ID. Built-in group IDs are `affected_customers`, `skeptical_journalists`, `vocal_critics`, `loyal_advocates`, `employees_internal`, and `partners_or_regulators`. Custom groups are supported. For a press group, use `skeptical_journalists` to include it in headline and press question counts.

Saved v2 and v3 panel exports use grounded context profiles together with their persona archetypes and context strata. A ZIP may wrap the single `saved-audience-panel.json` in a folder. Use a separate map such as `{"frequent-commuters":"affected_customers","regional-transit-reporter":"skeptical_journalists"}` to assign saved profiles or segments. Profile ID takes precedence over segment ID. The default group is `affected_customers`. A custom roster can add groups alongside a saved panel. Replicates keep the same grounded context and receive separate reaction tracks. Sizing interleaves groups and does not interpret research weights as stakeholder prevalence.

## World state and packet

The internal `crisis-world-v1` object holds `run_id`, `engine`, `dry_run`, `preset`, the normalized `brief`, the expanded `members`, `plan`, `completed_stage` (0–3), `rounds` in sequence, and `ledgers` keyed by stakeholder ID. `plan` holds stakeholder and profile counts, omitted profile count, group counts, calls per stage, and total calls. For N seats and V drafts, planned reactions are N + NV + NV.

The packet array contains these fields for each isolated worker:

| Field | Value |
| --- | --- |
| `packet_id` | Opaque string to echo verbatim |
| `stage` | 1, 2, or 3 |
| `stakeholder` | `stakeholder_id`, `profile_id`, `name`, `group`, `profile`, and one-based `replicate` |
| `organization`, `public_incident` | Shared public context |
| `observations` | Array of visible objects with `stage` and `text` |
| `statement` | Visible `{kind, text}` or null |
| `memory` | Earlier records for this one stakeholder in this branch. Each has `stage`, `stance`, `action`, `rationale`, `headline`, `quote_post` and `follow_up_question` |
| `ripple` | Stage 3 shared signals from the same branch, each with `kind`, `text` and `count` |
| `can_share_publicly` | Whether Stage 2 can contribute simulated criticism to the shared Stage 3 world |

## Reactions

Ingest one array with exactly one object per current packet. These are the fields the worker emits:

```json
{
  "packet_id": "value copied from this packet",
  "stance": "mixed",
  "action": "ask_tough_questions",
  "rationale": "The update gives a time but I still do not know how to release my card hold.",
  "headline": "",
  "quote_post": "",
  "follow_up_question": "When should a customer dispute a hold?",
  "answer_to_prepare": "",
  "share_publicly": false,
  "flags": []
}
```

`stance` is `negative`, `mixed`, `neutral`, `reassured`, or `supportive`. `action` is one of the six actions in the [protocol](escalation-protocol.md). `rationale` is required. Unused headline, quote-post, follow-up and answer fields can be empty or omitted. `share_publicly` defaults to false. The Game Master clamps it to false when public sharing is unavailable. During Stage 2, an exposed worker can return flags such as `{"line":"We are aware of the situation","kind":"evasive_pr","reason":"It leaves the customer looking for an owner."}`. Use an exact contiguous excerpt and a kind of `evasive_pr` or `screenshot_dunk`. Persisted records add trusted `group`, `stakeholder_id`, `stage`, `variant_id` (null at baseline), `exposed`, and `press`.

## Aggregated crisis run

| Field | Contents |
| --- | --- |
| `schema_version` | `crisis-run-v1` |
| `run_id`, `engine`, `dry_run`, `reminder` | Run identity, engine label, fixture status and one simulation note |
| `title`, `organization`, `public_incident`, `preset`, `plan` | Readout header and panel composition |
| `baseline` | Summary plus ranked `headlines` and `pile_on_angles` arrays of `{text, count}` |
| `variants` | Per-draft `id`, `label`, `kind`, `audience`, matched-recipient `baseline`, `response`, `second_wave`, `response_delta_pp`, `second_wave_delta_pp`, `flags`, `questions`, `public_ripple` |
| `matrix` | Summary per `stage`, `variant_id`, `group`, plus the number `exposed` to the draft |
| `timeline` | Whole-panel summary per `stage` and `variant_id` |

Each summary contains `respondents`, `actions` and `stances` as full enum-to-count maps, and `elevated` as the combined count of `escalate_publicly` and `churn_or_boycott`. Statement changes are percentage-point differences between consecutive stages within the same exposed cohort. `flags` group exact excerpts and kind, with distinct stakeholder counts, counts by group, and reasons. `questions` include `question`, `count`, `press_count`, `elevated_count`, `groups`, and `answers_to_prepare`. `public_ripple` holds `criticism`, `quote_post` or `press_question` signals paired with text and a count.
