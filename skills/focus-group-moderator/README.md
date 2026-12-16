# Focus Group Moderator

Use SoundingRoom to run a simulated group discussion about a piece of messaging, a product decision, or another stance target. A moderator follows a guide, draws out quieter viewpoints, and records the reasons someone changed their view or stayed silent. Choose a one-on-one interview to explore one person’s decision without group influence.

**Example request**

> Run a four-person focus group on the fictional HarborOps shift-handoff pilot. Use the supplied notice and cover who owns overdue items, what works with gloves on, and what would justify a pilot. Use two rounds at most per topic and give me the report.

Bring a saved audience panel or describe the people you want in the room. Provide 2–5 topics and any text they should react to. The moderator handles the sequence through the debrief. The HTML report opens offline and includes a searchable transcript plus CSV and JSON downloads.

## Local run

Run these commands from the skill directory with Python 3.9+ and an existing output folder. The surrounding SoundingRoom plugin supplies the shared panel loader, stylesheet and bundled fonts. The [contracts](references/contracts.md) describe the inputs, and the [moderator protocol](references/moderator-protocol.md) defines what the host sends to each persona.

```sh
python3 scripts/plan_focus_group.py plan request.json --out run/plan.json
python3 scripts/plan_focus_group.py seal-baselines run/plan.json baselines.json --out run/round-0.json
python3 scripts/plan_focus_group.py guide run/plan.json run/round-0.json discussion.json --topic topic-1 --round 1
python3 scripts/aggregate_focus_group.py run/plan.json run/round-0.json discussion.json --out run/draft-summary.json
python3 scripts/aggregate_focus_group.py run/plan.json run/round-0.json discussion.json --debrief debrief.json --out run/summary.json
python3 scripts/render_focus_group_html.py run/summary.json --out run/readout.html
```

Add `--panel /path/to/audience-panel-package.zip` or `--panel /path/to/saved-audience-panel.json` to the planning command to reuse a panel. Use `"mode": "moderated_interview"` in the request for an interview. Supply a baseline for each seat from a blind call. Update the discussion file with each validated invitation and use `guide` again for the next seat.

Private reactions are part of the generated report, PDF, and downloads. They are simulated persona responses drawn from the supplied context. Share those files with the intended audience and use the findings to frame questions for real research.
