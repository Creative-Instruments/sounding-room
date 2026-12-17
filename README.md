# SoundingRoom

**Find out where your message lands, what buyers question, and what to change before you launch.** SoundingRoom by Creative Instruments helps you test drafts, offers, crisis responses, and finished ads with a simulated audience grounded in research. Run the free, open-source plugin in Claude Code, OpenAI Codex, Gemini CLI, or Claude Desktop and Cowork using your existing AI plan.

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

Build grounded profiles from public research, customer transcripts you have permission to use, or approved data. The panel review shows what the research supports, where sources disagree, and what remains unknown. When you have suitable data, you can include short excerpts from approved transcripts and adjust how much weight each audience segment carries. [Guide to building a panel](docs/guides/build-an-audience-panel.md)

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

**Cowork limitations and local setup**

| Feature | What works in Cowork | Local setup |
| --- | --- | --- |
| Draft feedback and reports | Run a quick test and open the report offline. | Use Claude Code, Codex, or Gemini CLI for parallel tests with 40–100 panelists. |
| Attention heatmaps | Review heatmaps included in an offline report. | Run the SUM model locally to generate heatmaps. |
| U.S. consumer weighting | Use a panel with weights already prepared. | Use DuckDB to look up and weight a local Nemotron persona pool. |
| Crisis rehearsal | Run the built-in crisis rehearsal. | Set up Concordia 2.4 for persistent stakeholder memory. |
| Automation and audited outcomes | Run workflows in a Cowork task. | Use the Python CLI for audited outcomes or MCP to connect a supported tool. |

[Platform setup guide](docs/guides/agency-platform-deployment.md)

---

**Installing from a terminal?** The standalone CLI includes the SoundingRoom runtime. Use `soundingroom install` to set up a supported host from the command line. [Standalone CLI and MCP setup](#unified-cli-and-mcp-server)

## The science behind SoundingRoom

SoundingRoom builds research-backed synthetic audience panels and uses structured simulation methods — from interview-grounded personas and visual attention models to multi-agent social rehearsal and choice-modeling rankings — to model how different segments of your market will react before you go live. Each technique below addresses a known failure mode of ordinary AI prompting (generic personas, politeness bias, groupthink, and inconsistent scoring):

- **Built-in · Independent reactions and blind comparisons.** Each panelist starts in a fresh context with its assigned material. In blind comparisons, the panelist sees neither version labels nor other panelists’ answers. [Workflow and comparison methods](docs/how-it-works.md)
- **Built-in · Personas grounded in interviews.** Stanford’s Generative Agents research found that rich interviews improved simulations of survey answers and reduced distortions associated with demographic prompts. SoundingRoom’s optional Verbatim Voicebanks use excerpts from permissioned transcripts, scrubbed locally for identifying details and reviewed before reuse. A buyer’s own language, competing priorities, and private constraints give the persona concrete reasons to hesitate or act. [Park et al. paper](https://arxiv.org/abs/2411.10109v4) · [Stanford research code](https://github.com/StanfordHCI/genagents)
- **Built-in · Population grounding and consumer weights.** U.S. Census and Bureau of Labor Statistics data help define who belongs in the market. For U.S. consumer panels, Deming–Stephan iterative proportional fitting (IPF, or raking) can adjust weights to match supplied population totals across several dimensions. [U.S. Census](https://www.census.gov/programs-surveys/acs/methodology.html) · [BLS data](https://www.bls.gov/data/) · [SoundingRoom weighting method](skills/audience-panel-builder/references/voicebank-and-consumer-raking.md)
- **Optional local add-on · Census-derived persona pool.** DuckDB can read NVIDIA’s Nemotron-Personas-USA as a candidate pool for weighting. NVIDIA generated the profiles using U.S. Census demographic distributions. [NVIDIA dataset](https://huggingface.co/datasets/nvidia/Nemotron-Personas-USA)
- **Optional local add-on · Visual attention prediction with SUM.** SUM (*Saliency Unification through Mamba*) is a unified neural saliency model trained on human visual attention data across interfaces, commercial imagery, and natural scenes. SoundingRoom uses dedicated modes for user-interface layouts and commercial imagery. Heatmaps show where the model expects attention to go. Content Simulator adds them after reactions, and Ad Testing Lab reveals them after finalist approval and scoring. They provide a layout diagnostic, with no measured gaze and no effect on the simulation ranking. [WACV paper](https://openaccess.thecvf.com/content/WACV2025/html/Hosseini_SUM_Saliency_Unification_through_Mamba_for_Visual_Attention_Modeling_WACV_2025_paper.html) · [SUM code and weights](https://github.com/Arhosseini77/SUM#pre-trained-weights)
- **Optional local add-on · Multi-agent social simulation with Google DeepMind Concordia 2.4.** Crisis Simulator’s optional Concordia engine uses generative agent-based modeling to carry stakeholder state across an escalating incident. A Game Master manages what each stakeholder sees and when the story advances. Associative memory retrieves relevant past events, including what other stakeholders said or did, so earlier interactions can shape later turns. [Google DeepMind Concordia](https://github.com/google-deepmind/concordia) · [SoundingRoom’s Concordia engine](skills/crisis-simulator/references/concordia-engine.md)
- **Built-in · Crisis rehearsal and second-round reactions.** The Native Game Master runs with the host’s model and needs no extra API key. Content Simulator’s Public Ripple tests how reactions change after the panel sees selected supportive and critical replies. [Crisis Simulator](skills/crisis-simulator/README.md) · [Content Simulator](skills/content-simulator/README.md)
- **Built-in · Free-text-first reactions.** Asking for an open-ended reaction and the sharpest objection before assigning a rating helps surface concerns that a direct score request can miss.
- **Optional local add-on · Semantic Similarity Rating (SSR).** Content Simulator compares open-ended reactions with examples ranging from rejection to strong intent. This helps curb the tendency of AI to give everything four out of five when asked for a score directly. [Maier et al. paper](https://arxiv.org/abs/2510.08338) · [PyMC Labs SSR code](https://github.com/pymc-labs/semantic-similarity-rating)
- **Built-in · Verbalized Sampling and response diversity checks.** Ask the Panel and Content Simulator can ask for several plausible answers and their estimated probabilities, then draw one in proportion to those weights. An explicitly selected tail mode can give rarer answers more room. Deterministic checks flag repeated wording, low Distinct-2 scores (too few unique pairs of adjacent words), and unusually uniform high ratings for review. [Verbalized Sampling paper](https://arxiv.org/abs/2510.01171)
- **Built-in · Moderated discussions designed to surface groupthink.** Focus Group Moderator seals each participant’s starting position in a blind Round 0. Each participant then sees a separate packet with only their own private history and the public discussion so far. Think-Before-Speak records a private reaction before each participant speaks or passes. The debrief tracks how disagreement narrows (Disagreement Collapse) and where private views diverge from public remarks, so you can see who changed their view and who only appeared to agree. Microsoft’s TinyTroupe inspired how the workflow bounds the discussion and extracts the results. [Think-Before-Speak](https://arxiv.org/abs/2606.03137) · [Believed but Not Said](https://arxiv.org/abs/2610.22138) · [TinyTroupe](https://github.com/microsoft/TinyTroupe#tinyworld) · [Moderator protocol](skills/focus-group-moderator/references/moderator-protocol.md)
- **Built-in · Choice modeling for finished ads.** In Ad Testing Lab, isolated workers rank the full set for 2–6 ads. With 7–100 ads, workers choose the strongest and weakest in balanced sets of four using MaxDiff (Best-Worst Scaling). Close calls at the shortlist cutoff can get a separate head-to-head round using Davidson’s extension of Bradley–Terry, which accounts for ties. The shortlist depends on how consistently ads place near the top when the software resamples and re-scores the recorded choices. [Ad testing methods](docs/reference/methods-and-capacity.md)
- **Built-in · One-variable experiments and repeatable math.** A What-If test changes one condition, such as price or buyer urgency, while holding the rest fixed (*ceteris paribus*). For a price test, the prompt holds product quality constant so a higher price does not itself imply a better product. Python calculates changes in response rates, shares, transitions between answers, and segment splits from recorded responses. [Gui and Toubia on confounding in LLM simulations](https://arxiv.org/abs/2312.15524)
- **Optional local add-on · Preregistration and chronological holdouts.** In eligible paid-ad studies, Real-World Outcome Data Prep freezes the panel ranking and campaign plan before launch and imports aggregate outcomes afterward. Separate validation compares the frozen ranking with eligible results. After repeated misses, a proposed persona change must be tested on a fresh held-out campaign before it can be approved. [Calibration and real-world validation](docs/concepts/calibration-and-real-world-validation.md)

Use simulated results as directional decision support for what to revise and validate with real people. Statistical polling and forecasts of clicks, click-through rates (CTR), conversions, or revenue require separate real-world evidence. [Synthetic evidence and validity](docs/concepts/synthetic-evidence-and-validity.md)

To install any optional local add-on (`sum`, `ssr`, `duckdb`, `concordia`, or `excel`), run `soundingroom setup --with <modules>` — see the [agency platform deployment guide](docs/guides/agency-platform-deployment.md) for setup details and external model weight / dataset downloads.

## Improve a panel from real campaign results

If a saved panel repeatedly ranks ads differently from eligible live campaigns, you can use Experimental Real-World Panel Calibration to test a change to one persona. You provide or identify the aggregate campaign-result exports. The workflow pauses until you run a fresh held-out campaign and provide its results. If those results support the change, you can approve a new panel version. [Read the calibration workflow](docs/concepts/calibration-and-real-world-validation.md)

## Documentation

- [Documentation home](docs/README.md)
- [Privacy and data boundaries](docs/reference/privacy-and-data-boundaries.md)
- [Contributing](CONTRIBUTING.md) and [development and release](docs/maintainers/development-and-release.md)

## For Engineering & Agency Platform Teams

### Unified CLI and MCP server

The standalone wheel includes the CLI, skills, and runtime resources. Run it on demand with `uvx`, or install it into a Python environment for repeated use. Use Python 3.11 or newer, or Python 3.12 or newer for Concordia.

```bash
uvx --from git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0 soundingroom doctor
```

```bash
pip install git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0
soundingroom doctor
soundingroom install --target codex --scope project --dry-run
```

Run the installer from the project directory or pass `--project-dir /path/to/project` for project scope. Drop `--dry-run` to apply the plan. Choose `claude`, `codex`, `gemini`, or `cursor` to install skills for one coding client, or `all` for all four. Use `--scope user` if you want those skills available across projects. The Claude Code target also installs the SoundingRoom agent, and Cursor also gets MCP configuration. Choose `claude-desktop` explicitly to configure MCP in Claude Desktop. Claude Desktop and user-scope installs that include Cursor require an existing workspace via `--workspace-root /path/to/agency-runs`. Use the ZIP above for the Desktop and Cowork plugin skills. Run `soundingroom install --help` for the supported options.

Use `setup` to provision power modules. The MCP server uses stdio and the wheel’s bundled resources.

```bash
soundingroom setup --with ssr,duckdb,concordia --dry-run
soundingroom mcp --workspace-root /path/to/agency-runs
```

The MCP worker tool requires explicit network opt-ins. [Agency platform deployment](docs/guides/agency-platform-deployment.md) · [MCP client configs](docs/examples/mcp-client-configs.json)

### Optional Concordia 2.4 power mode

Crisis Simulator includes a built-in Native Game Master that needs no extra API key. For persistent stakeholder state and social memory with DeepMind Concordia 2.4, use Python 3.12 or newer and run `soundingroom setup --with concordia`. From a release checkout, you can also install the dependencies in an active virtual environment.

```bash
pip install -r skills/crisis-simulator/requirements-concordia.txt
```

- **Subscription providers.** Use `codex-subscription` or `claude-subscription` with your signed-in local Codex or Claude CLI.
- **API-key providers.** Configure `GOOGLE_API_KEY` for Gemini, `OPENAI_API_KEY` for OpenAI, or `ANTHROPIC_API_KEY` for Anthropic.
- **Local models.** Run Ollama with local generation and embedding models. Set `OLLAMA_HOST` if needed.

[Concordia provider setup and commands](skills/crisis-simulator/references/concordia-engine.md)

- [Technical methodology and workflow architecture](docs/how-it-works.md) covers Verbalized Sampling, SSR scoring, consumer IPF raking, and session orchestration, including `soundingroom_session.py` and the `soundingroom-agent` delegate.

## Confidentiality & 15-minute trust test

**Confidentiality.** Local processing stays on your machine. Your chosen AI host receives what you submit for a model run. For NDA work, use a client-approved Enterprise setup with suitable retention terms, an approved zero-data-retention option, or a supported local Ollama workflow. [Privacy and data boundaries](docs/reference/privacy-and-data-boundaries.md) · [Local Ollama setup for crisis rehearsal](skills/crisis-simulator/references/concordia-engine.md)

**15-minute trust test.** Pick two drafts from a past campaign with a known winner. Run a quick comparison without sharing the results, then see whether the ranking and the reasoning line up with what happened before relying on the tool for a live decision.

SoundingRoom is maintained by [Creative Instruments](https://github.com/Creative-Instruments) under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original InnovAItion Partners attribution.
