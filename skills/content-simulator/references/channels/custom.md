# Channel Playbook: Custom (`custom`)

Use when simulating a format or decision environment outside the five standard playbooks—for example, SMS/WhatsApp nudges, app store listings, packaging/shelf labels, podcast host-read sponsorships, event invitations, partner co-marketing briefs, or internal change-management memos.

## How to Define a Custom Channel

Provide a `custom_channel` block inside `simulation-request.json`:

```json
{
  "channel": "custom",
  "custom_channel": {
    "label": "Event & Webinar Invitation",
    "artifact_type": "simulated_invite_reaction",
    "artifact_label": "Simulated Invite Reaction",
    "supports_public_ripple": false,
    "actions": [
      {
        "id": "register_and_invite_peer",
        "label": "Register & Invite Peer",
        "polarity": "primary_goal"
      },
      {
        "id": "register_self",
        "label": "Register Self",
        "polarity": "primary_goal"
      },
      {
        "id": "watch_recording_only",
        "label": "Sign Up for Recording Only",
        "polarity": "positive"
      },
      {
        "id": "maybe_later",
        "label": "Ignore / Maybe Later",
        "polarity": "neutral"
      },
      {
        "id": "decline_not_worth_time",
        "label": "Decline — Not Worth an Hour",
        "polarity": "negative"
      }
    ],
    "dimensions": [
      {
        "id": "topic_urgency",
        "label": "Topic Urgency",
        "low_anchor": "Low priority right now",
        "high_anchor": "Must-solve issue this quarter"
      },
      {
        "id": "speaker_credibility",
        "label": "Speaker Credibility",
        "low_anchor": "Feels like a veiled sales pitch",
        "high_anchor": "Practitioner I actually want to learn from"
      },
      {
        "id": "time_value",
        "label": "Value vs. Time Cost",
        "low_anchor": "Not worth blocking my calendar",
        "high_anchor": "Clear ROI on 45 minutes"
      },
      {
        "id": "clarity",
        "label": "Takeaway Clarity",
        "low_anchor": "Vague agenda",
        "high_anchor": "Exact skills or takeaways promised"
      }
    ]
  }
}
```

## Validation Rules

1. **Ordered action ladder:** Must contain at least **2** actions, ordered from strongest positive/conversion action to strongest negative/rejection action.
2. **Polarity values:** Every action must declare `polarity` in `{"primary_goal", "positive", "neutral", "negative"}`.
3. **Primary goal:** At least one action must have `polarity == "primary_goal"`, OR `primary_goal_actions` must explicitly name valid action IDs from the ladder.
4. **Dimensions:** Provide 1–8 diagnostic dimensions with `{id, label, low_anchor, high_anchor}`. If `dimensions` is omitted, the planner supplies 5 clean defaults:
   - `relevance` (Audience Relevance)
   - `clarity` (Message Clarity)
   - `credibility` (Trust & Credibility)
   - `differentiation` (Distinctiveness)
   - `action_pull` (Pull to Act)
5. **Public Ripple:** Set `supports_public_ripple: true` if your custom channel has a public comment/social layer (e.g., Reddit AMA, community forum post, app store reviews).

## Optional Attention Heatmap

For a PNG layout supplied as a PNG, the default SUM condition is `3` (`user_interface`). Declare `intended_attention_target` in the variant before reactions, for example “Product title and confirmation button.” Use the original image for panelist exposure, then generate or import the overlay after reaction collection.
