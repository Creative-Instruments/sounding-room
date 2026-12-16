---
name: focus-group-moderator
description: Run a hands-off simulated focus group with 4–8 audience personas reacting to each other, or a moderator-led 1-on-1 interview. Use a discussion guide and optional messaging or stimulus with a saved SoundingRoom panel or a quick audience description. Produces an offline report with the discussion, private reactions, and what changed.
---

# Focus Group Moderator

Use this skill when the user wants a neutral moderator to run a structured qualitative discussion through to a debrief. For independent reactions or a live chat in which the user asks each follow-up, use Ask the Panel.

1. Capture the decision, what participants will take a stance on, the exact stimulus when supplied, and 2–5 guide topics. Use supplied topics or draft them from the decision. Default to a four-person focus group and two rounds per topic. A moderated interview seats one persona and follows the same guide without peer metrics. Preserve the saved panel’s scope and usage restrictions. For an inline audience, use supplied roles and fill out provisional profiles only as needed.
2. Read the [moderator protocol](references/moderator-protocol.md) and [contracts](references/contracts.md). Run [the planner](scripts/plan_focus_group.py). Collect each persona’s blind baseline in an isolated context and seal the completed set before starting the discussion.
3. Run the guide with [the moderator prompt](agents/moderator-prompt.md) and [the participant prompt](agents/participant-turn-prompt.md). Use the planner’s `guide` command to schedule invitations and project public history. For each invitation, use [`packet`](references/contracts.md#participant-turn-packet) and send only its output to the participant. Record passes, private reactions, and exact spoken wording.
4. Run [the aggregator](scripts/aggregate_focus_group.py) before synthesis. Use [the debrief prompt](agents/debrief-prompt.md) with the computed summary. Re-run aggregation with the grounded debrief, then compile the offline [HTML readout](scripts/render_focus_group_html.py). Deliver the readout and the decision-relevant finding. Identify the session as simulated in chat and keep counts scoped to this run.

If the host cannot isolate persona calls, explain the limitation before starting Round 0. An improvised joint response would expose baselines to other voices. The CLI handles local contracts, scheduling guidance, arithmetic, and rendering. The host supplies the moderated and persona responses.
