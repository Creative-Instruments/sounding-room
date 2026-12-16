# Crisis Simulator

**SoundingRoom · Creative Instruments**

Rehearse an unfolding PR, operational, or executive crisis across customers, employees, partners, regulators, and skeptical journalists before you publish a word. Compare holding statements head-to-head, flag exact **"screenshot-dunk" lines**, and prep for the hardest press Q&As in an offline war-room HTML report.

![Crisis Simulator Statement Showdown and Screenshot-Dunk Flags](../../docs/screenshots/soundingroom-crisis-simulator.png)

*Reminder: this is a simulated audience panel.*

## Example prompt

- *"Simulate a morning checkout outage at a retail SaaS company across affected customers, employees, and skeptical tech journalists. Compare our generic holding statement against our concrete timeline statement, flag any screenshot-dunk lines, and give me the toughest press Q&As."*

## How the 3-stage escalation works

1. **Stage 1 — Incident Break:** Stakeholders react independently to the breaking facts, surfacing immediate escalation risks, likely headlines, and pile-on angles.
2. **Stage 2 — Statement Showdown:** Test one or more draft holding statements (public or internal) side by side, measuring exact escalation deltas (`pp` change) and flagging evasive lines stakeholders will screenshot and mock.
3. **Stage 3 — Second-Wave Ripple & Press Q&As:** Expose stakeholders to the sharpest public reactions and surface follow-up journalist questions before your spokesperson goes on record.

Both engines (built-in **Native Game Master** and optional **DeepMind Concordia 2.4**) write the exact same `crisis-run-v1` JSON report and render the exact same standalone HTML readout with stakeholder filters and JSON/CSV downloads.

Open the reading key to interpret the escalation metrics. **Statement Showdown** shows the full drafts side by side and highlights flagged phrases in context. **Individual Responses** shows full quotes and lets you filter by stakeholder group, stage, draft, or search term.

## Panel compatibility & presets

- Works with custom stakeholder rosters (`roster.json`) or saved **Audience Panel Builder** panels (`--panel saved-audience-panel.json` or `--panel audience-panel.zip`, routed with `--panel-group-map groups.json`).
- Supports `pulse`, `quick`, `standard`, `large` (100 stakeholders), and `--preset custom --size N`.

## Native Game Master (zero extra API keys)

Works out of the box in Claude Desktop/Cowork, Claude Code, Codex, and Gemini CLI with Python 3.9+. Python manages visibility, state transitions, and counts while your host assistant generates stakeholder reactions:

```sh
python3 scripts/crisis_game_master.py init --brief brief.json --roster roster.json --preset pulse --state world.json
python3 scripts/crisis_game_master.py stage-packets --state world.json --output stage-1-packets.json
# Dispatch one packet at a time using agents/stakeholder-stage-prompt.md -> stage-1-reactions.json
python3 scripts/crisis_game_master.py ingest --state world.json --reactions stage-1-reactions.json
# Repeat stage-packets and ingest for Stage 2 and Stage 3
python3 scripts/crisis_game_master.py aggregate --state world.json --output crisis-run.json
python3 scripts/render_crisis_report.py --input crisis-run.json --output crisis-report.html
```

## Optional Concordia 2.4 power mode

For persistent multi-agent memory and deeper social simulation locally, [set up Concordia power mode](references/concordia-engine.md):

- **Zero extra API keys (recommended):** `codex-subscription` or `claude-subscription` using your existing local CLI sign-in.
- **API-key or local providers:** Gemini (`GOOGLE_API_KEY`), OpenAI (`OPENAI_API_KEY`), Anthropic (`ANTHROPIC_API_KEY`), or local **Ollama**.

Test the runner and HTML renderer anytime with `--dry-run` (no dependencies or keys required):

```sh
python3 scripts/run_concordia_crisis.py --brief brief.json --roster roster.json --preset pulse --dry-run --output crisis-run.json
python3 scripts/render_crisis_report.py --input crisis-run.json --output crisis-report.html
```

Review the HTML and embedded JSON/CSV downloads before sharing externally, as draft holding statements and internal incident details may be confidential.

## Reference

- [Skill instructions](SKILL.md)
- [Concordia 2.4 engine setup](references/concordia-engine.md)
- [Escalation protocol](references/escalation-protocol.md)
- [JSON contracts](references/contracts.md)
