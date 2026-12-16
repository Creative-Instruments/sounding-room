# SoundingRoom

**SoundingRoom** by **Creative Instruments** lets you test messaging, pitches, pricing, emails, landing pages, social posts, PR crises, and paid ads with research-backed synthetic audiences — right inside Claude Code, Codex, Gemini CLI, or Claude Desktop/Cowork, with offline client-ready HTML readouts for everything.

Build a reusable audience panel grounded in real research (or start with a one-sentence audience description), run blind comparisons up to 100 panelists, interview the sharpest skeptics 1-on-1, and open crisp standalone HTML readouts you can share with clients or leadership.

> **[Download the latest plugin ZIP for Claude Desktop or Cowork →](https://github.com/Creative-Instruments/sounding-room/releases/latest/download/sounding-room-plugin.zip)**

![SoundingRoom Content Simulator — HarborOps: Pricing Page & Offer Test](docs/screenshots/soundingroom-content-simulator.png)

*Reminder: audience reactions and performance signals are simulated — built to sharpen messaging, catch blind spots, and choose what to test live. See [what the evidence can tell you](docs/concepts/synthetic-evidence-and-validity.md).*

---

## How SoundingRoom works

SoundingRoom includes ten skills and the `soundingroom-agent` delegate. Start with `/soundingroom-mode` to run an entire workflow end to end, `/soundingroom-help` to find the right skill and starter prompt, or call any specialist skill directly.

SoundingRoom Mode uses [modular playbooks](skills/soundingroom-mode/references/playbooks.md), the `soundingroom-agent` delegate, and `soundingroom_session.py` to record approvals, validate stage handoffs, and resume a saved session.

```mermaid
flowchart LR
    subgraph Front["Front Doors"]
        MODE["/soundingroom-mode\nEnd-to-End Orchestrator"]
        HELP["/soundingroom-help\nRead-Only Guide & Recipes"]
    end

    subgraph Foundation["Audience & Data Foundation"]
        DATA["Audience Data Lab\nPrivacy-Safe CRM Aggregates"]
        PANEL["Audience Panel Builder\nGrounded Panels · Apify / Last30Days"]
    end

    subgraph Engines["Testing & Simulation Engines"]
        ASK["Ask the Panel\nRoundtables & 1-on-1s"]
        CONTENT["Content Simulator\nAny Asset · A/B · What-If · Ripple"]
        CRISIS["Crisis Simulator\nNative GM + Concordia 2.4"]
        FOCUS["Focus Group Moderator\nGuided Discussion & Debrief"]
        ADS["Ad Testing Lab\n2-100 Finished Ads + Heatmaps"]
    end

    subgraph Calibration["Real-World Calibration"]
        OUTCOME["Real-World Outcome Data Prep\nPre-Launch Lock & Result Import"]
    end

    MODE --> Foundation
    MODE --> Engines
    MODE --> Calibration
    HELP -. routes .-> Foundation
    HELP -. routes .-> Engines
    DATA --> PANEL
    PANEL --> ASK
    PANEL --> CONTENT
    PANEL --> CRISIS
    PANEL --> FOCUS
    PANEL --> ADS
    ADS --> OUTCOME
```

---

## Choose a skill

| Skill | Best for | Output |
| --- | --- | --- |
| [**SoundingRoom Mode**](skills/soundingroom-mode/README.md) | Use `/soundingroom-mode` to run an end-to-end workflow across skills, from audience setup through verified HTML readouts. | Full playbook run + verified HTML & JSON |
| [**SoundingRoom Help**](skills/soundingroom-help/README.md) | Use `/soundingroom-help` for a read-only guide, 8 marketer recipes, preset advice, and setup answers. | Tailored skill match + copy-paste prompt |
| [**Audience Data Lab**](skills/audience-data-lab/README.md) | Turn permissioned CRM, pipeline, or campaign data into privacy-reviewed aggregate summaries without exposing raw rows. | Privacy audit + aggregate handoff |
| [**Audience Panel Builder**](skills/audience-panel-builder/README.md) | Research and save a reusable panel of grounded profiles using public sources, private aggregates, or optional live Apify MCP and Last30Days integrations. | Panel review HTML + immutable panel ZIP |
| [**Ask the Panel**](skills/ask-the-panel/README.md) | Pressure-test a question, positioning angle, or rough draft in a roundtable, then pull a skeptical persona aside for a 1-on-1 follow-up. | Roundtable & interview HTML readout |
| [**Content Simulator**](skills/content-simulator/README.md) | Diagnose one draft or compare 2–100 versions of an email, landing page, pricing tier, offer, social post, deck, article, or script — plus What-If scenario re-runs and Round-2 Public Ripple. | Action-shift & segment HTML readout |
| [**Crisis Simulator**](skills/crisis-simulator/README.md) | Rehearse an unfolding PR or operational incident across customers, employees, and press; compare holding statements; flag "screenshot-dunk" lines. Native zero-key Game Master built in; DeepMind Concordia 2.4 optional. | Crisis war-room HTML readout |
| [**Focus Group Moderator**](skills/focus-group-moderator/README.md) | Run a guided discussion with 4–8 personas or a moderator-led interview. See what changed after people heard each other and what stayed private. | Executive debrief, full transcript, private reactions, and offline downloads |
| [**Ad Testing Lab**](skills/audience-ad-testing-lab/README.md) | Test 2–100 finished ads with a saved panel or a provisional audience, review structured rankings and verbatim feedback, and inspect post-approval attention heatmaps for imagery. | Executive ad-test HTML dashboard |
| [**Real-World Outcome Data Prep**](skills/real-world-outcome-data-prep/README.md) | Record the panel’s ranking and campaign plan before launch, import aggregate results afterward, and package the evidence for separate validation. | Locked pre-launch & post-campaign bundle |

**Scale & readouts:** Ask the Panel, Content Simulator, and Crisis Simulator support **Pulse**, **Quick**, **Standard**, a **100-panelist Large preset**, and **Custom** panel sizes, with planned call counts shown upfront before dispatch. Ask the Panel, Content Simulator, Crisis Simulator, Focus Group Moderator, and Ad Testing Lab generate **self-contained executive HTML readouts** that open offline with embedded fonts, filters, and JSON/CSV exports.

---

## Visual tour

Every SoundingRoom readout opens offline in any browser — no server, no external CDNs, ready to share with stakeholders.

### 1. Test pricing pages, offers, emails, and campaigns — Content Simulator
*Example: Does showing a transparent $49/mo Starter tier with a 14-day sandbox lift signups over a contact-sales gate among mid-market operations leads?*

Content Simulator scores native channel actions (`Convert Now`, `Check Pricing or Proof`, `Bookmark & Compare`, `Drop at Form`, `Bounce at Hero`), computes exact percentage-point shifts between variants, breaks down every segment, and lets you flip real-world conditions with **What-If** re-runs.

Start with free-text reactions. Optional dense Semantic Similarity Rating (SSR), inspired by PyMC Labs, scores action intent locally. For a What-If pricing test, change one condition at a time and hold the rest fixed (*ceteris paribus*).

When a test includes images, add SUM or imported predictive attention heatmaps after collecting the panel's reactions. The readout includes a reading key and expandable quotes.

![Content Simulator readout showing +35.0 pt primary goal lift on HarborOps Pricing Page test](docs/screenshots/soundingroom-content-simulator.png)

### 2. Rehearse a crisis before you publish — Crisis Simulator
*Example: An outage hits during the morning rush. Which holding statement calms affected customers, employees, and skeptical journalists — and which phrases invite a public pile-on?*

Crisis Simulator runs a 3-stage escalation (incident break → statement showdown → second-wave ripple), flags exact **"screenshot-dunk" lines** like `"We are aware"`, and surfaces the hardest press Q&As before your spokesperson steps up.

The report puts the full draft statements side by side with flagged lines highlighted. Use the reading key to interpret the metrics and filter the Individual Responses tab by stage or stakeholder group.

![Crisis Simulator Statement Showdown and Screenshot-Dunk Flags](docs/screenshots/soundingroom-crisis-simulator.png)

### 3. Surface consensus and segment fault lines — Ask the Panel
**Talk 1-on-1 to any persona.** Pick a profile from your panel and ask a question directly, or follow up on a roundtable answer.

*Example: Before locking in flat $99/workspace pricing, ask Finance and Operations buyers what would make them trust the bill — then interview the toughest skeptic 1-on-1.*

Ask the Panel highlights where the whole room agrees and where segments split. The readout includes a reading key, expandable verbatim quotes, and 1-on-1 transcripts. Ask the Panel and Content Simulator support optional Verbalized Sampling, which draws one response per panelist job from multiple plausible answers.

![Ask the Panel Consensus and Fault Lines across segments](docs/screenshots/soundingroom-ask-the-panel.png)

### 4. See which objections survive a discussion — Focus Group Moderator

Four fictional HarborOps crew members discuss whether to pilot a shift-handoff board. Their blind Round-0 positions are sealed before discussion. The debrief tracks whose views changed, what they said, and the concerns they kept to themselves.

![Focus Group Moderator executive debrief for the HarborOps shift-handoff pilot](docs/screenshots/soundingroom-focus-group.png)

### 5. Ground your personas in transparent evidence — Audience Panel Builder
*Example: Build an Operations Leaders panel you can reuse across messaging sprints, pitch tests, and ad evaluations.*

Audience Panel Builder shows exactly what your research established across seven buying-decision areas — and explicitly calls out gaps so nobody mistakes a thin assumption for settled fact.

Optional Verbatim Voicebanks capture language and tensions from permissioned transcripts. Consumer IPF raking fits US consumer profile weights to supplied population margins. Both routes include review steps for the underlying evidence.

![Audience Panel Builder review showing evidence coverage and research boundaries](docs/screenshots/audience-panel-segments.png)

### 6. Screen finished ad libraries with visual attention evidence — Ad Testing Lab
*Example: Narrow a batch of finished ads down to a live-test shortlist, inspect verbatim AI audience reactions, and compare original imagery against predicted attention heatmaps.*

| Executive Overview | AI Audience Responses | Post-Approval Attention Heatmap |
| :---: | :---: | :---: |
| ![Ad Testing Lab Overview](docs/screenshots/dashboard-summary.png) | ![Ad Testing Lab AI audience responses](docs/screenshots/dashboard-panelists.png) | ![Ad Testing Lab Attention heatmap](docs/screenshots/dashboard-visual-evidence.png) |

See [docs/examples/README.md](docs/examples/README.md) for full walkthroughs of each readout.

---

## Installation

### Claude Desktop and Cowork

1. [Download the plugin ZIP](https://github.com/Creative-Instruments/sounding-room/releases/latest/download/sounding-room-plugin.zip) and keep it zipped.
2. In Claude Desktop, open **Customize → Plugins** and upload the ZIP as a custom plugin.
3. Start a new chat or Cowork task and type `/soundingroom-mode` or `/soundingroom-help`.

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

---

## Agency Platform Deployment, Unified CLI & MCP Server

Use the CLI to run SoundingRoom workflows from scripts or a job queue. Use the stdio MCP server to expose local tools and documentation to an MCP client. Run these commands from a release checkout with Python 3.12 or newer for the Concordia setup example.

```bash
python3 -m soundingroom doctor
pip install -e .
soundingroom setup --with ssr,duckdb,concordia --dry-run
soundingroom mcp --workspace-root /path/to/agency-runs
```

Drop `--dry-run` when you are ready to install the selected optional modules. The MCP worker tool requires explicit network opt-ins. See the [agency platform deployment guide](docs/guides/agency-platform-deployment.md) and [MCP client configs](docs/examples/mcp-client-configs.json).

## Optional Concordia 2.4 power mode (Crisis Simulator)

Crisis Simulator works out of the box with its built-in **Native Game Master** (zero extra API keys). For multi-agent social memory and persistent stakeholder state powered by **DeepMind Concordia 2.4**, create a Python 3.12+ virtual environment from a local checkout and install the optional dependencies:

```bash
pip install -r skills/crisis-simulator/requirements-concordia.txt
```

- **Zero extra API keys (recommended):** Use `codex-subscription` or `claude-subscription` to run Concordia through your signed-in local Codex or Claude CLI subscription.
- **API-key providers:** Set `GOOGLE_API_KEY` (Gemini), `OPENAI_API_KEY` (OpenAI), or `ANTHROPIC_API_KEY` (Anthropic).
- **Local open-weights:** Run Ollama locally, pull your generation and embedding models, and set `OLLAMA_HOST` if needed.

See [Concordia provider setup and commands](skills/crisis-simulator/references/concordia-engine.md).

---

## Improve a panel from real campaign results

If a saved panel repeatedly ranks ads differently from eligible live campaigns, you can use Experimental Real-World Panel Calibration. You provide or identify the aggregate campaign-result exports. The workflow can propose one specific change to a persona. The workflow pauses until you run a fresh held-out campaign and provide its results. If those results support the change, you can approve a new panel version. [Read the calibration workflow](docs/concepts/calibration-and-real-world-validation.md).

---

## Documentation

- [Documentation home](docs/README.md) and [how the skills work together](docs/how-it-works.md)
- [Examples and screenshots](docs/examples/README.md)
- [Ad Testing Lab guide for marketers](docs/guides/marketer-guide.md)
- [Privacy and data boundaries](docs/reference/privacy-and-data-boundaries.md)
- [Contributing](CONTRIBUTING.md) and [development and release](docs/maintainers/development-and-release.md)

SoundingRoom is maintained by [Creative Instruments](https://github.com/Creative-Instruments) under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original InnovAItion Partners attribution.
