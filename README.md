# SoundingRoom

**Find out where your message lands, what buyers question, and what to change before you launch.** SoundingRoom by Creative Instruments helps you test drafts, offers, crisis responses, and finished ads with a simulated audience grounded in research.

**[Read the Marketer's Guide →](docs/guides/marketer-guide.md)** · [Jump to installation](#installation)

## How it works in 3 simple steps

1. **Build your audience panel once.** Start with Audience Panel Builder or load a saved panel that fits the audience. Build from public research, customer transcripts you have permission to use, or privacy-checked CRM summaries prepared with Audience Data Lab. Reuse the panel across campaigns and tests for that audience. For a two-minute gut check, explicitly ask to skip research and use a quick provisional audience for that run.
2. **Put your work in front of them.** Interview a persona or run a roundtable with Ask the Panel. Lead a guided discussion with Focus Group Moderator. Try landing pages, pricing, emails, or social posts with Content Simulator. Rehearse a response with Crisis Simulator, or test 2–100 finished ads with Ad Testing Lab. All five tools produce self-contained executive HTML readouts you can open offline and share.
3. **Improve your panel with real results (optional).** With Real-World Outcome Data Prep, record the panel’s ranking and campaign plan before launch, import aggregate results afterward, and package the evidence for separate validation. If eligible campaigns show a recurring mismatch, you can [test a proposed panel change on a fresh campaign](docs/concepts/calibration-and-real-world-validation.md).

Audience reactions and performance signals are simulated. Use them to decide what to revise and what to validate with real people. [What the evidence can tell you](docs/concepts/synthetic-evidence-and-validity.md)

```mermaid
flowchart TD
    MODE["/soundingroom-mode"]
    PANEL["Step 1 · Audience & Data Foundation<br/>Load a saved panel or build one"]
    TEST["Step 2 · Testing & Simulation Engines<br/>Get feedback on your work"]
    RESULTS["Step 3 · Real-World Calibration<br/>Compare ad rankings with live results (optional)"]

    MODE --> PANEL
    PANEL --> TEST
    TEST -->|"For eligible ad tests"| RESULTS
```

## Visual tour

### 1. Build your audience panel first — Audience Panel Builder

Build grounded profiles from public research, customer transcripts you have permission to use, or approved data. The panel review shows what the research supports, where sources disagree, and what remains unknown. When you have suitable data, you can include short excerpts from approved transcripts and adjust how much weight each consumer group carries. [Guide to building a panel](docs/guides/build-an-audience-panel.md)

![Audience Panel Builder review showing evidence coverage and research boundaries](docs/screenshots/audience-panel-segments.png)

### 2. Test pricing pages, offers, emails, and campaigns — Content Simulator

Get feedback on one draft or compare 2–100 versions. Try changing one condition, such as the price or the audience's buying situation, and see how the simulated reactions shift. For supported public-facing content, explore how reactions might spread after the first response. You can also add predicted attention heatmaps to images to see what may draw the eye.

![Content Simulator report for a fictional HarborOps pricing page and offer test](docs/screenshots/soundingroom-content-simulator.png)

### 3. Talk 1-on-1 or run a roundtable — Ask the Panel

Ask any persona a question directly, or put the same message in front of several audience groups to see where they agree and where they split. Follow up 1-on-1 with a skeptic to find out what wording or proof would address their objection.

![Ask the Panel report showing where audience groups agree and disagree](docs/screenshots/soundingroom-ask-the-panel.png)

### 4. Run a moderated focus group — Focus Group Moderator

Each persona records a private opinion before hearing anyone else. The moderator then leads the discussion. The debrief shows who changed their mind, where someone appeared to go along with the group, and which concerns stayed private.

![Focus Group Moderator debrief for a fictional HarborOps shift-handoff pilot](docs/screenshots/soundingroom-focus-group.png)

### 5. Rehearse a crisis before you publish — Crisis Simulator

Compare draft holding statements side by side. Spot lines a skeptical reader might screenshot and circulate, work through how customers, employees, and press might respond as the story develops, and prepare for tough press questions.

![Crisis Simulator report comparing holding statements and highlighting risky lines](docs/screenshots/soundingroom-crisis-simulator.png)

### 6. Screen finished ad libraries — Ad Testing Lab

Test 2–100 finished ads to narrow the field for a live test. Read the panel's feedback and use predicted attention heatmaps to review where the ad imagery is likely to draw the eye.

| Test overview | Audience feedback | Attention heatmap |
| :---: | :---: | :---: |
| ![Ad Testing Lab overview](docs/screenshots/dashboard-summary.png) | ![Ad Testing Lab AI audience responses](docs/screenshots/dashboard-panelists.png) | ![Ad Testing Lab attention heatmap](docs/screenshots/dashboard-visual-evidence.png) |

[Explore example reports](docs/examples/README.md)

## Choose a skill

| Where to start | Skill | Use it to |
| --- | --- | --- |
| **Start here** | [SoundingRoom Mode](skills/soundingroom-mode/README.md) | Run `/soundingroom-mode` to load or build a panel and carry your test through to a report. |
| | [SoundingRoom Help](skills/soundingroom-help/README.md) | Run `/soundingroom-help` to choose a workflow and get a starter prompt. |
| **Step 1 · Build your audience** | [Audience Data Lab](skills/audience-data-lab/README.md) | Prepare privacy-checked summaries if you want to use private CRM or campaign data. |
| | [Audience Panel Builder](skills/audience-panel-builder/README.md) | Research and save a panel you can use again. |
| **Step 2 · Test your work** | [Ask the Panel](skills/ask-the-panel/README.md) | Interview a persona or compare audience views in a roundtable. |
| | [Focus Group Moderator](skills/focus-group-moderator/README.md) | See how opinions change during a guided discussion. |
| | [Content Simulator](skills/content-simulator/README.md) | Diagnose one piece of content, compare drafts, or try a what-if scenario. |
| | [Crisis Simulator](skills/crisis-simulator/README.md) | Rehearse an incident and compare responses. |
| | [Ad Testing Lab](skills/audience-ad-testing-lab/README.md) | Shortlist finished ads for a live test. |
| **Step 3 · Calibrate (optional)** | [Real-World Outcome Data Prep](skills/real-world-outcome-data-prep/README.md) | Save the plan before launch and bring back aggregate results for validation. |

Ask the Panel, Content Simulator, and Crisis Simulator offer Pulse, Quick, Standard, a 100-panelist Large preset, and a custom size. You can review the planned workload before a test starts.

## Installation

For the full set of workflows, use Claude Code, OpenAI Codex, or Gemini CLI. Some features also need local setup.

### Claude Code

```text
/plugin marketplace add Creative-Instruments/sounding-room
/plugin install sounding-room@creative-instruments-sounding-room
```

### OpenAI Codex

```bash
codex plugin marketplace add Creative-Instruments/sounding-room --ref main
codex plugin add sounding-room@creative-instruments-sounding-room
```

### Gemini CLI

```bash
gemini extensions install https://github.com/Creative-Instruments/sounding-room
```

### Claude Desktop and Cowork

1. [Download the latest plugin ZIP for Claude Desktop or Cowork →](https://github.com/Creative-Instruments/sounding-room/releases/latest/download/sounding-room-plugin.zip)
2. In Claude Desktop, open **Customize → Plugins** and upload the ZIP as a custom plugin. Keep the file zipped.
3. Start a chat or Cowork task and type `/soundingroom-mode` or `/soundingroom-help`.

**Cowork limitations.** Cowork is the simplest way to run a quick test without a terminal. Use Claude Code, Codex, or Gemini CLI with isolated workers for full-scale parallel panels (40–100 panelists). Local SUM attention heatmaps, DuckDB lookups for Nemotron Parquet data used in consumer weighting, Concordia 2.4 crisis mode, and the local CLI and MCP server need a local Python environment with the appropriate setup. [Platform setup guide](docs/guides/agency-platform-deployment.md)

## The science behind SoundingRoom

A single chat answer blends perspectives into one response. SoundingRoom records separate reactions so you can trace disagreements to the audience profile, version, or situation that prompted them.

- **Profiles with evidence behind them.** Public sources such as the U.S. Census and Bureau of Labor Statistics help define who belongs in the audience. Optional Verbatim Voicebanks preserve language, contradictions, and private constraints from approved transcripts. That gives a profile a reason to care about an offer beyond a job title or age bracket. For U.S. consumer panels with suitable data, iterative proportional fitting (IPF, or raking) can adjust weights to match supplied population totals.
- **Blind first reactions.** In blind comparisons, each simulated panelist starts in a fresh context and sees only its own assigned material. Version labels and other panelists' answers stay out of that first reaction.
- **Free text before scores.** Asking for a reaction and the sharpest objection before a rating gives polite, generic praise less room to dominate. Optional Semantic Similarity Rating (SSR), inspired by PyMC Labs research, compares the meaning of open-ended answers with rating examples using a local model.
- **Private opinions before group discussion.** Focus Group Moderator seals each initial view in a blind Round 0. Its Think-Before-Speak step records a private reaction before a participant speaks or passes. Ask the Panel and Content Simulator can use Verbalized Sampling to draw from several plausible answers per job. Automated checks flag repeated wording and unusually uniform responses for review.
- **One change at a time, with repeatable math.** A controlled What-If test changes one condition and holds the rest fixed (*ceteris paribus*). Python calculates reported shifts, shares, and audience splits from the recorded responses.
- **Layout checks and live results.** Heatmaps are revealed after reactions and any required approval, so they can inform layout changes without influencing the audience ranking. For eligible ad studies, a pre-launch record gives you a fixed comparison when live results come back. A proposed panel change is tested against a fresh campaign.

Use these results to guide the next decision. The figures describe simulated reactions and do not measure public opinion or forecast clicks, click-through rates, conversions, or revenue. [How SoundingRoom works](docs/how-it-works.md)

## Improve a panel from real campaign results

If a saved panel repeatedly ranks ads differently from eligible live campaigns, you can use Experimental Real-World Panel Calibration to test a change to one persona. You provide or identify the aggregate campaign-result exports. The workflow pauses until you run a fresh held-out campaign and provide its results. If those results support the change, you can approve a new panel version. [Read the calibration workflow](docs/concepts/calibration-and-real-world-validation.md)

## Documentation

- [Documentation home](docs/README.md)
- [Privacy and data boundaries](docs/reference/privacy-and-data-boundaries.md)
- [Contributing](CONTRIBUTING.md) and [development and release](docs/maintainers/development-and-release.md)

## For Engineering & Agency Platform Teams

### Unified CLI and MCP server

Use the `soundingroom` CLI from scripts or a job queue. The Python standard-library MCP server uses stdio to expose local tools and documentation to an MCP client. Run these commands from a release checkout with Python 3.12 or newer for the Concordia setup example.

```bash
python3 -m soundingroom doctor
pip install -e .
soundingroom setup --with ssr,duckdb,concordia --dry-run
soundingroom mcp --workspace-root /path/to/agency-runs
```

Drop `--dry-run` to install the selected modules. The MCP worker tool requires explicit network opt-ins. [Agency platform deployment](docs/guides/agency-platform-deployment.md) · [MCP client configs](docs/examples/mcp-client-configs.json)

### Optional Concordia 2.4 power mode

Crisis Simulator includes a built-in Native Game Master that needs no extra API key. For persistent stakeholder state and social memory with DeepMind Concordia 2.4, use a Python 3.12+ virtual environment and install the optional dependencies.

```bash
pip install -r skills/crisis-simulator/requirements-concordia.txt
```

- **Subscription providers.** Use `codex-subscription` or `claude-subscription` with your signed-in local Codex or Claude CLI.
- **API-key providers.** Configure `GOOGLE_API_KEY` for Gemini, `OPENAI_API_KEY` for OpenAI, or `ANTHROPIC_API_KEY` for Anthropic.
- **Local models.** Run Ollama with local generation and embedding models. Set `OLLAMA_HOST` if needed.

[Concordia provider setup and commands](skills/crisis-simulator/references/concordia-engine.md)

- [Technical methodology and workflow architecture](docs/how-it-works.md) covers Verbalized Sampling, SSR scoring, consumer IPF raking, and session orchestration, including `soundingroom_session.py` and the `soundingroom-agent` delegate.

SoundingRoom is maintained by [Creative Instruments](https://github.com/Creative-Instruments) under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original InnovAItion Partners attribution.
