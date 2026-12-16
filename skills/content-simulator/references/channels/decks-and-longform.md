# Channel Playbook: Decks & Longform (`decks_and_longform`)

Use for sales decks, investor/board memos, whitepapers, long-form articles, customer stories, webinars, keynote outlines, and video scripts (text and/or slide images).

## Ordered Action Ladder

Panelists commit to **exactly one** behavioral action (ordered strongest advocacy to active pushback):

| Rank | Action ID | Label | Polarity | Behavioral Meaning |
|---|---|---|---|---|
| 1 | `champion_internally` | Champion Internally | `primary_goal` | Shares the deck/piece with leadership or a buying committee and actively argues for its recommendation. |
| 2 | `read_and_follow_up` | Read & Follow Up | `primary_goal` | Finishes the piece attentively and takes the logical next step (asks a question, books next meeting, applies the framework). |
| 3 | `skim_and_park` | Skim & Park | `neutral` | Scans headings/slides, nods mildly, and files it away without acting. |
| 4 | `tune_out_midway` | Tune Out Midway | `negative` | Loses interest partway through—too dense, too slow, too self-promotional, or fails the "so what?" test. |
| 5 | `challenge_premise` | Challenge Premise | `negative` | Disagrees with the core thesis, spots flawed logic/unsupported claims, and pushes back. |

- **Default primary goal actions:** `["champion_internally", "read_and_follow_up"]`

## Simulated Artifact (`simulated_reader_note`)

Ask each panelist to write the realistic artifact matching their action:
- If `champion_internally`: the 2-sentence Slack or email takeaway they send to their team/execs explaining why they should read it.
- If `read_and_follow_up`: the specific next-step question or takeaway they write down after finishing.
- If `skim_and_park` or `tune_out_midway`: the exact section/slide where their attention dropped and why.
- If `challenge_premise`: the pointed critique or counter-argument they would raise in a Q&A or comment.

## Diagnostic Dimensions (1–5)

| Dimension ID | Label | 1 (Low Anchor) | 5 (High Anchor) |
|---|---|---|---|
| `narrative_arc` | Narrative Flow & Structure | Disjointed, repetitive, or buried lead | Tight, logical arc that pulls the reader forward |
| `executive_clarity` | So-What / Executive Clarity | Hard to tell what decision or insight is being asked for | Unmistakable headline takeaway for busy decision-makers |
| `evidence_rigor` | Evidence & Data Rigor | Hand-wavy assertions or cherry-picked fluff | Credible data, concrete examples, and honest tradeoffs |
| `practical_utility` | Actionable Utility | Pure theory with nothing they can actually use | Immediately usable playbook, numbers, or decision framework |
| `pacing_density` | Pacing & Cognitive Load | Wall of text, bloated slides, or slow wind-up | Crisp, scannable, respects the reader's time |
| `persuasiveness` | Buy-In & Shareability | Leaves the reader unmoved or skeptical | Earns real conviction worth defending in a room |

## High-Leverage Experiments

- **A/B:** Executive-summary-first structure vs. story-build structure; adding a concrete customer teardown vs. conceptual framework; shorter 8-slide deck vs. 16-slide deck.
- **What-If:** Reader is a skeptical CFO reviewing budget vs. a VP champion looking for ammunition; reader has 3 minutes between meetings vs. 20 minutes of focused prep.

## Optional Attention Heatmap

For a slide or page image supplied as a PNG, the default SUM condition is `3` (`user_interface`). Declare `intended_attention_target` in the variant before reactions, for example “Recommendation headline and chart callout.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
