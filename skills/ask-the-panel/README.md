# Ask the Panel

**SoundingRoom · Creative Instruments**

Pressure-test a question, positioning angle, pricing idea, or rough draft with a simulated audience roundtable — then pull any skeptical persona aside for a 1-on-1 follow-up interview. Start with a saved Audience Panel Builder panel or describe your audience in one sentence.

![Ask the Panel readout showing Consensus and Fault Lines across segments](../../docs/screenshots/soundingroom-ask-the-panel.png)

*Reminder: this is a simulated audience panel.*

**Talk 1-on-1 to any persona.** Choose a profile and ask one question at a time. A roundtable is optional.

## Example prompts

- **Panel Roundtable:** *"Ask our B2B billing buyers panel what would make them trust a flat $99/workspace price. Have each panelist rate the claim 'I can predict my monthly bill' from 0 to 10."*
- **1-on-1 Persona Follow-Up:** *"Pull the Skeptical Operations Director from that roundtable into a 1-on-1 and ask what proof or guarantee would change their mind."*

## What you get

- **Consensus & fault lines:** Where the whole panel aligns vs. where segments split (for example, Finance supportive while Operations is skeptical).
- **Claim checks:** Optional 0–10 agreement scores with mean, median, and score distributions.
- **Verbatim panelist reactions & 1-on-1 transcripts:** Every isolated reaction plus follow-up interviews in one place.
- **Offline HTML readout:** Self-contained report with segment filters, individual cards, interview transcripts, and CSV and JSON downloads.

## Panel sizes

| Preset | Planned roundtable calls |
| --- | ---: |
| `pulse` | 1 per profile |
| `quick` | 20 |
| `standard` | 40 |
| `large` | 100 |
| `custom` | Any positive integer |

Each panelist gets one context-isolated call (including any claim ratings). Planned call counts are shown upfront before dispatch. Each 1-on-1 follow-up question adds one call for that persona.

## Local CLI scripts

Run with Python 3.10+ from this skill directory. Python handles planning, arithmetic, and HTML rendering while your agent executes the isolated panelist calls in between:

```sh
python3 scripts/plan_roundtable.py request.json --panel audience-panel-package.zip --out plan.json
python3 scripts/aggregate_roundtable.py plan.json --responses responses.jsonl --out summary.json
python3 scripts/render_roundtable_html.py summary.json --out ask-the-panel.html
```

For a one-time audience, include `audience` in `request.json` and omit `--panel`. For a direct 1-on-1 interview, set `mode` to `interview` and pass `--follow-ups transcripts.json` to the aggregator (or supply both `--responses` and `--follow-ups` to attach interviews to a roundtable).

Review the HTML and embedded JSON before sharing externally so internal drafts or transcripts only go to intended recipients.

## Reference

- [Skill instructions](SKILL.md)
- [Execution protocol](references/protocols.md)
- [JSON contracts](references/contracts.md)

## Optional verbalized sampling

Add `--sampling-mode verbalized` to `plan_roundtable.py` to ask each roundtable worker for five distinct, plausible responses. The aggregator makes a repeatable draw from all five candidates in proportion to their estimated probabilities. Choose `verbalized_tail` to restrict the draw to candidates at or below 0.10 when available. Each job still contributes one response. Existing single-response records remain valid. [Verbalized Sampling](https://arxiv.org/abs/2510.01171)

Panelists write their reaction and objection before giving ratings. The summary JSON records checks for repeated phrases within segments, stock marketing language, and ratings clustered at the top of the scale. The readout alerts you only when a check fires. More simulated responses do not increase statistical confidence about real people.
