# Channel Playbook: Social & PR (`social_and_pr`)

Use for organic LinkedIn posts, X/Twitter threads, Instagram captions, executive thought leadership, press releases, product launches, crisis statements, and public announcements.

> **Supports Round-2 Public Ripple:** Because public posts do not live in a vacuum, this channel natively supports the optional Round-2 Public Ripple pass to test whether initial support holds up once critical comments or quote-posts appear.

## Ordered Action Ladder

Panelists commit to **exactly one** behavioral action (ordered strongest advocacy to strongest backlash):

| Rank | Action ID | Label | Polarity | Behavioral Meaning |
|---|---|---|---|---|
| 1 | `amplify_or_share` | Amplify or Share | `primary_goal` | Reposts, shares with a positive note, or sends to peers/Slack as a strong endorsement. |
| 2 | `comment_positive` | Comment Positive | `primary_goal` | Leaves an engaged, supportive, or thoughtful public reply. |
| 3 | `save_or_like` | Save or Like | `positive` | Taps like/bookmark silently—mild approval without risking social capital. |
| 4 | `scroll_past` | Scroll Past | `neutral` | Glances and keeps scrolling; forgettable, predictable, or irrelevant. |
| 5 | `skeptical_comment` | Skeptical Comment | `negative` | Pushes back politely or questions an unverified claim, missing caveat, or angle in the replies. |
| 6 | `quote_critique_or_backlash` | Quote-Critique or Backlash | `negative` | Calls out tone-deafness, hypocrisy, or fluff publicly (quote-post, dunk, or sharp negative comment). |

- **Default primary goal actions:** `["amplify_or_share", "comment_positive"]`
  - *Tip:* For sensitive PR announcements where avoiding backlash matters more than virality, monitor `negative_rate` and `quote_critique_or_backlash` alongside Round-2 Public Ripple stability.

## Simulated Artifact (`simulated_public_reaction`)

Ask each panelist to write the exact social artifact matching their action:
- If `amplify_or_share`: the 1–2 sentence repost caption or Slack share note.
- If `comment_positive`, `skeptical_comment`, or `quote_critique_or_backlash`: the literal public reply or quote-post they would post under their name.
- If `save_or_like` or `scroll_past`: the honest 1-sentence internal reaction as their thumb moves past.

## Diagnostic Dimensions (1–5)

| Dimension ID | Label | 1 (Low Anchor) | 5 (High Anchor) |
|---|---|---|---|
| `thumb_stop` | Hook & Scroll-Stop | Generic opening line; invisible in a fast feed | Immediately breaks pattern and earns a pause |
| `insight_novelty` | Novelty & Substance | Recycled platitudes everyone has seen 50 times | Sharp point of view, concrete data, or earned lesson |
| `authenticity` | Voice & Authenticity | Reads like corporate PR spin or generic AI copy | Sounds like a real, credible human speaking plainly |
| `shareability` | Social Currency / Shareability | Embarrassing or pointless to put your name behind | Makes the sharer look smart, helpful, or plugged-in |
| `reputation_safety` | Low Backlash Risk | Tone-deaf, self-congratulatory, or invites cynical pile-ons | Grounded, self-aware, and resilient under public scrutiny |
| `clarity` | Takeaway Clarity | Rambling or buries the point | Clean, memorable takeaway in one read |

## Round-2 Public Ripple Guidance

When `ripple.enabled` is true:
1. Run Round 1 completely isolated so panelists react to the post alone.
2. `scripts/plan_simulation.py --ripple-from <run_dir>` selects the sharpest supportive and sharpest critical Round-1 replies/quote-posts (default 2 supportive + 2 critical, or user-supplied custom seeds).
3. Round 2 exposes each panelist to those replies and checks whether they **hold firm**, **shift positive**, or **tip negative / join the backlash**.

## High-Leverage Experiments

- **A/B:** Founder-voice narrative vs. company brand announcement; bold contrarian hook vs. data-led hook; transparent pricing/tradeoff framing vs. pure hype.
- **What-If:** Announcing a new AI feature right after industry layoffs vs. during an expansion cycle; posting from CEO profile vs. brand page.

## Optional Attention Heatmap

For a social creative supplied as a PNG, the default SUM condition is `2` (`e_commercial`). Declare `intended_attention_target` in the variant before reactions, for example “Product and launch date.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
