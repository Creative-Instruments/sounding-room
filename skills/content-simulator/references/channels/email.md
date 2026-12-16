# Channel Playbook: Email (`email`)

Use for cold outbound emails, warm sales follow-ups, nurture sequences, newsletters, product update emails, and lifecycle promotions.

## Ordered Action Ladder

Panelists commit to **exactly one** behavioral action (ordered strongest conversion to strongest rejection):

| Rank | Action ID | Label | Polarity | Behavioral Meaning |
|---|---|---|---|---|
| 1 | `reply_or_book` | Reply or Book | `primary_goal` | Replies directly with interest or clicks a calendar link to book time. |
| 2 | `click_cta` | Click CTA | `primary_goal` | Clicks the main link/resource/offer to inspect further. |
| 3 | `forward_internally` | Forward Internally | `positive` | Forwards to a teammate, boss, or buyer with a quick note. |
| 4 | `save_for_later` | Save for Later | `neutral` | Stars, flags, or leaves unread to revisit when timing is better. |
| 5 | `open_and_delete` | Open & Delete | `negative` | Opens the email, skims 3–5 seconds, and archives/deletes without acting. |
| 6 | `ignore_subject` | Ignore Subject | `negative` | Never opens; scrolls past or bulk-archives based on subject/sender preview. |
| 7 | `mark_spam` | Mark Spam | `negative` | Flags as spam, blocks sender, or unsubscribes in annoyance. |

- **Default primary goal actions:** `["reply_or_book", "click_cta"]`
  - *Tip:* For pure cold outbound, override `primary_goal_actions` to `["reply_or_book"]`. For editorial newsletters, override to `["click_cta", "forward_internally"]`.

## Simulated Artifact (`simulated_email_reaction`)

Ask each panelist to write the realistic artifact matching their chosen action:
- If `reply_or_book`: a 1–3 sentence email reply they would actually type from their inbox.
- If `forward_internally`: the 1–2 line note they would write above the forwarded email to a colleague.
- If `click_cta` or `save_for_later`: the specific curiosity or question driving the click/save.
- If `open_and_delete`, `ignore_subject`, or `mark_spam`: the blunt 1-sentence internal thought when skipping, deleting, or flagging it.

## Diagnostic Dimensions (1–5)

| Dimension ID | Label | 1 (Low Anchor) | 5 (High Anchor) |
|---|---|---|---|
| `subject_pull` | Subject & Hook Pull | Looks like bulk spam or vague fluff; zero reason to open | Immediately earns an open in a crowded inbox |
| `relevance` | Role & Timing Relevance | Feels sent to the wrong person or wrong problem | Hits an active priority on this buyer's desk right now |
| `clarity` | Offer Clarity | Unclear what is being offered or asked after a 5-second skim | Crystal-clear value and ask in one glance |
| `credibility` | Trust & Proof Credibility | Unsubstantiated hype or generic buzzwords | Grounded, believable proof from a recognizable context |
| `cta_friction` | Low Friction to Act | Asks for too much commitment too early (e.g., 45-min demo cold) | Easy, low-risk next step that fits their current trust level |
| `spam_safety` | Authenticity vs. Pitch Fatigue | Screams automated sequence or pushy sales template | Reads like a thoughtful, human note written for them |

## High-Leverage Experiments

- **A/B:** Subject line + first sentence hook; soft-interest CTA ("worth a look?") vs. direct calendar link; adding 1–2 lines of peer proof vs. feature list.
- **What-If:** Cold sender vs. warm referral; inbox during Q4 budget freeze vs. Q1 planning; recipient currently using Competitor X vs. manual workflow.

## Optional Attention Heatmap

For a rendered email supplied as a PNG, the default SUM condition is `3` (`user_interface`). Declare `intended_attention_target` in the variant before reactions, for example “Hero offer and primary button.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
