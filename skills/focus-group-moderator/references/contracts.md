# Focus Group Moderator file contracts

Use UTF-8 JSON and Python 3.9 or newer. IDs are case-sensitive. Accept optional ISO 8601 `timestamp` fields on the request, a baseline, a round, and a turn. They require a timezone and normalize to UTC `Z` in exported JSON.

## Request object

| Field | Accepted values |
| --- | --- |
| `mode` | `focus_group` (default) or `moderated_interview` |
| `title` and `decision` | Optional plain-language strings for the readout |
| `stance_target` | One proposition or decision rated throughout the session. Defaults to the stimulus or first guide question. |
| `discussion_guide` | 2–5 objects, each with a `title` and `question`. The planner assigns ordered IDs. |
| `stimulus` | Optional verbatim text |
| `max_rounds_per_topic` | Integer 1–3. Defaults to 2. |
| `participant_count` | 4–8 for a group (default 4) or 1 for an interview. With `profile_ids`, defaults to that list’s length. |
| `audience` | A description string or an object with a `description`, optional `name`, and optional `profiles` array. Each profile has a `name` and may have a `role`, `segment`, `traits` object, and `disposition`. Omit the audience when supplying `--panel`. |
| `profile_ids` | Optional explicit list of distinct IDs. Saved panels use grounded profile IDs. Inline profiles use `inline-1`, `inline-2`, and so on in listed order. |

Inline dispositions are `calibrated_skeptic`, `measured_contributor`, `quiet_observer`, and `dominant_driver`. The planner accepts `practical_skeptic` as an alias for `calibrated_skeptic`. When omitted, dispositions rotate in that order for a group and default to `measured_contributor` for an interview.

A saved panel is a v2/v3 `saved-audience-panel.json` or a ZIP with that exact member at its root. The reader uses that member in place, checks its version and privacy confirmation, and carries scope and allowed and excluded uses. The host confirms use falls inside those boundaries. Plan output uses the `focus-group-plan-v1` schema and includes session-local participant IDs, guide topic IDs, opening preferences, and the maximum participant-turn budget.

## Baseline array

Each row has `participant_id`, `stance` (`critical`, `mixed`, `supportive`), `confidence` (0–100 integer), `top_objection` and `private_baseline_note` (nonempty strings). The entire array is sealed into a `focus-group-baselines-v1` record that binds those rows to the plan. Record all seats exactly once before collecting room turns.

## Discussion array

Each entry records a `topic_id`, a 1-indexed `round`, the spoken `moderator` question and a `turns` array in speech order. Keep the guide order and contiguous rounds. Each first round must invite every planned seat once, and later rounds invite one or more distinct seats. While a round is in progress, give `guide` the accepted prefix. Begin from `[]`. Generated IDs follow `topic-1-r1-moderator` and `topic-1-r1-t1` for the first moderator question and first invitation of topic 1. Reference the IDs shown in the public-history projection.

| Turn field | Meaning |
| --- | --- |
| `participant_id` | Planned session-local seat ID |
| `private_thought` | Brief fictional reaction from this persona |
| `private_stance_now` | `critical`, `mixed`, or `supportive` |
| `dissonance` | `none`, `mild`, or `strong`. On a pass it measures the gap between private reaction and the room. |
| `willingness_to_speak` | `speak` or `pass` |
| `public_utterance` | 2–4 sentences, 35–85 words. Null on a pass. |
| `stance_now` | Public stance after this utterance, or null on a pass |
| `responding_to` | Optional earlier spoken turn ID on this topic, earlier speaker's participant ID, or null. Exported summaries use participant IDs. |
| `interaction` | `challenge` or `build_on` when replying. Null otherwise. |
| `evidence` | Optional object with `source_turn_id` (earlier public peer or moderator turn, or `stimulus`), `quote` (verbatim phrase of 3+ words), and `reasoning` (6+ words explaining the new reason). Must be null on a pass. |
| `social_pressure` | Optional private description of the pressure behind a public shift |

The moderator probe allows 1–2 sentences and at most 55 words. The validator checks the count and common consensus requests. The moderator prompt handles semantic neutrality and the host checks it before asking the question.

## Participant turn packet

```sh
python3 plan_focus_group.py packet --plan plan.json --round0 round-0.json \
  --discussion discussion.json --participant-id participant-1 --topic-id topic-1 \
  --round 1 --moderator-prompt "How would the next crew pick up an open item?" \
  --output packet.json
```

Pass the sealed Round 0 file and the accepted discussion prefix. Omit `--output` to write the packet to stdout. If the current round is already in the prefix, use its recorded moderator question and select a seat without a recorded turn in that round.

Send only the packet to the participant. It contains their `participant` profile, sealed `baseline` row, and `prior_turns`, including their private reactions. `public_history` contains earlier spoken moderator and room remarks only. The current question appears as `moderator_prompt` with its `moderator_turn_id` for evidence citations. The packet also includes `topic_id`, `round`, `stance_target`, and `stimulus`. Use an ID from `responding_to_turn_ids` to reply to an earlier spoken turn from another seat on this topic.

## Debrief and summary

The optional debrief object contains `verdict`, and 1–5 items each in `themes` and `next_moves`. An item has `title`, `detail`, and `turn_ids` citing recorded participant turns. Use the debrief for a finished client readout.

The `focus-group-summary-v1` object contains the tested guide and stimulus, transcript, participant journeys, debrief, and measures. Every rate carries `count`, `n`, and `percent` (null when the base is zero).

- **Stance:** Compare everyone’s initial private stance to their last spoken stance. A seat with only passes appears as “No public stance.” Each distribution uses the full roster as its base.
- **Journey:** `held_firm` means no recorded public change, including an entirely silent seat. `persuaded_by_evidence` requires a change to a sustained public stance, with the matching private stance at the last spoken turn and cited evidence from that sustained position. `social_conformance` requires a changed final public stance with documented pressure and private disagreement at the last spoken turn. An unexplained shift fails validation so the readout cannot falsely assign a cause. A later pass updates private state without revising the spoken trajectory. When it reverses a previously persuaded participant’s private position, `private_reverted_after` records that pass.
- **Disagreement collapse:** The denominator is all initially critical or mixed seats. A numerator seat conformed socially and moved closer on the critical–mixed–supportive scale to a strict majority of its other seats’ final public stance. Silent peers do not cast a vote and remain in the majority base. Ties never qualify. Interviews have no peer measure.
- **Private vs. public divergence:** `private_public_divergence` counts turns marked as mild or strong dissonance. `stance_splits` counts turns with different spoken and private stances. Both rates use every recorded participant turn as their denominator, including passes.
- **Speaking balance:** `speaking_time` records spoken turns and passes by seat and disposition in the summary JSON. Word share uses only spoken participant words. Each participant row in the transcript CSV includes their session word count, the room total, and their percentage. The Debrief shows a room balance note only when the highest share in a focus group exceeds 40% of spoken words.
- **Pushback and persuasion:** Pushback counts a spoken turn explicitly challenging a prior speaker. Persuasion links the final change to its cited source. Quotes and references are validated against the recorded room.
- **Language quality:** Distinct-1 and Distinct-2 use lowercased word tokens and within-utterance bigrams. The low-variety heuristic applies from eight spoken turns (below 18% or 45%, respectively). A repeated-sentence warning compares seven-word-or-longer sentences across seats at 0.85 similarity or higher. These thresholds flag passages for review.
