# Deploy SoundingRoom for an agency or platform

Start with the plugin for team-led studies. Add the CLI for repeatable jobs or the MCP server when a host needs to call SoundingRoom tools directly. Pick one workflow and verify a complete run with fictional inputs before accepting client material.

## Architecture at a glance

| Layer | Responsibility |
| --- | --- |
| Deterministic Python core | Plans runs and isolates per-seat context packets. The standard-library workflows handle the Audience Data Lab privacy boundary and CRM aggregation, transcript identifier scrubbing, iterative proportional fitting (IPF) against supplied US Census or American Community Survey (ACS) margins, response validation, aggregation, scoring, and HTML rendering. The core also binds and checks attention overlays after the required reaction and approval steps. Local SUM inference uses a separate dependency stack. |
| Isolated LLM workers | Generate one reaction per scoped job in a fresh model context. Use the team’s existing Claude Desktop/Cowork, Claude Code, Codex, or Gemini CLI harness, the text-only `soundingroom run-workers --allow-network-llm` runner, or your own LLM router. Your dispatch layer must follow the selected skill’s packet, prompt, and response contract. |

The reports are self-contained HTML with embedded assets. Open them offline for interactive review or use the browser’s print dialog to save a PDF for stakeholders. See [how SoundingRoom’s skills fit together](../how-it-works.md).

## Level 1 — Roll out the plugin to your team

If you have the standalone CLI, preview setup for a supported host, then apply the plan. Run a project-scope install from the project directory.

```bash
soundingroom install --target codex --scope project --dry-run
soundingroom install --target codex --scope project
```

Use `--scope project` for one project or `--scope user` for skills shared across projects. The coding targets are `claude`, `codex`, `gemini`, and `cursor`. Use `all` for all four. Cursor also gets MCP configuration. To configure MCP for Claude Desktop, select `claude-desktop` explicitly. Claude Desktop and user-scope installs that include Cursor require an existing workspace via `--workspace-root /path/to/agency-runs`. See `soundingroom install --help` for the options.

The installer uses absolute paths to the current Python environment and workspace in generated MCP entries. Run it from a persistent Python environment and keep those entries local. Use the documented sample configs as templates for a team. An existing SoundingRoom entry with different settings requires `--force` to replace. Other servers’ settings are preserved. The installer upgrades SoundingRoom skill files in place and preserves extra files, while `--force` lets it merge those files into an existing directory owned by another skill.

The installer copies skills into the host’s native folders. Those copies omit the sealed SoundingRoom runtime root. For audited Real-World Outcome Data Prep runs, use the `soundingroom outcomes` commands, which execute against the sealed runtime bundled in the wheel or the full release checkout. Install the wheel with the `outcomes` extra to include NumPy and openpyxl.

```bash
pip install "soundingroom[outcomes] @ git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0"
soundingroom outcomes --list
```

For plugin installation through the host, use the following routes.

1. **Claude Team in Desktop or Cowork.** Download [`sounding-room-plugin.zip`](https://github.com/Creative-Instruments/sounding-room/releases/latest/download/sounding-room-plugin.zip). Keep it zipped and upload it under **Customize → Plugins** as a custom plugin. Start a new chat or Cowork task and open `/soundingroom-help`.
2. **Claude Code.** Run these commands in Claude Code.

   ```text
   /plugin marketplace add Creative-Instruments/sounding-room
   /plugin install sounding-room@creative-instruments-sounding-room
   ```

3. **OpenAI Codex.** Run these commands from a terminal.

   ```bash
   codex plugin marketplace add Creative-Instruments/sounding-room --ref main
   codex plugin add sounding-room@creative-instruments-sounding-room
   ```

4. **Gemini CLI.** Install the GitHub extension from a terminal.

   ```bash
   gemini extensions install https://github.com/Creative-Instruments/sounding-room
   ```

In a host with the skills installed, use SoundingRoom Help to choose a workflow and test a fictional draft. Run `soundingroom doctor` to check the local runtime before the first shared study.

Use a private, access-controlled Git repository or Agency OS folder for approved artifacts. Save reusable panel packages by version and keep each new run in its own directory.

```text
clients/<client-slug>/
  panels/<panel-version>/audience-panel-package.zip
  runs/<run-id>/
```

Check package and run permissions before sharing. Keep raw CRM exports in a restricted local intake area outside shared run folders and prompts. Start in [Audience Data Lab](../../skills/audience-data-lab/README.md), then use its approved aggregate handoff in [Audience Panel Builder](../../skills/audience-panel-builder/README.md). Restrict intermediate job and response files to the study team. Share approved readouts and exports according to the client’s access rules.

## Level 2 — Install the CLI and power modules

Use Python 3.11 or newer. Choose Python 3.12 or newer when using Concordia. The standalone wheel includes the skills and runtime resources. Try the CLI on demand with `uvx` without cloning the project.

```bash
uvx --from git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0 soundingroom doctor
```

For a persistent install, run the following in your active virtual environment.

```bash
pip install git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0
soundingroom doctor
```

Preview the power module setup before provisioning its environment.

```bash
soundingroom setup --with ssr,duckdb,concordia --dry-run
soundingroom setup --with ssr,duckdb,concordia --venv "$HOME/.soundingroom/venv"
```

Pass a comma-separated list to `--with` or repeat the flag. The supported names are `sum`, `ssr`, `duckdb`, `concordia`, `excel`, and `all`. The `all` option selects all five modules. Add `--json` for a machine-readable setup plan or result. For commands that need the power modules, run from the Python environment containing those packages. Install the SoundingRoom wheel into that environment if you want to run its entry points there. Inspect the power environment from the main CLI with `soundingroom doctor --venv "$HOME/.soundingroom/venv" --json`.

Build release wheels from a clean `git archive` or the sealed release ZIP. CI verifies the complete installed bundle against the release manifest, including its sealed content hashes.

From a release checkout, run `python3 -m soundingroom doctor` directly. Use `pip install -e .` if you want an editable install for development.

| Power module | Setup | Verify before use |
| --- | --- | --- |
| Attention heatmaps | `soundingroom setup --with sum --sum-dir "$HOME/.soundingroom/SUM"` gets the SUM checkout and installs PyTorch, torchvision, and Pillow. Complete the upstream inference dependencies and provision model weights separately. For an import-only deployment, use a documented provider’s overlay. | Generate an overlay against a fictional PNG on the target hardware, or import one for the exact original. Check the run’s image bindings and timestamps before rendering. |
| Live audience and social discovery | Connect Apify MCP or Last30Days in the host running Audience Panel Builder. These are host integrations. | Verify `run_apify_actor` or `run_last30days_export` in the capability inventory. Check that the selected route produces an approved, normalizable JSON export. |
| Verbatim voicebanks and US consumer raking | Use the local standard-library scripts. Add `soundingroom setup --with duckdb` for Nemotron-Personas-USA Parquet lookup. | Review candidate excerpts for residual identifiers. Check IPF convergence, thin or unmatched cells, effective sample size, and the scope of the input margins. |
| Semantic Similarity Rating (SSR) | `soundingroom setup --with ssr` installs `sentence-transformers` and `numpy`. Provision a local `all-MiniLM-L6-v2` model before running dense scoring. | Score a fixture with the local model and verify the intent distributions in the results JSON. |
| DeepMind Concordia 2.4 crisis power mode | `soundingroom setup --with concordia` provisions `gdm-concordia>=2.4,<3.0` and its dependencies. | Run the Concordia planner with `--plan-only` and check the text and embedding call budget. Run `--dry-run` to produce fixture output without contacting providers. |
| Excel workbook input | `soundingroom setup --with excel` installs `openpyxl`. | Run the relevant data intake with a fictional workbook. |

### Attention heatmaps with SUM or imported overlays

Follow the upstream inference instructions for your platform. Place `sum_model.pth` at `$HOME/.soundingroom/SUM/net/pre_trained_weights/sum_model.pth` for the local checkpoint route. Point `soundingroom doctor` at a custom checkout using `--sum-repo` or `SOUNDINGROOM_SUM_REPO`. Use condition `3` for landing pages, product UI, and layout-led content. Use `2` for commercial imagery, such as product, offer, ad, or Social & PR imagery. [SUM installation and weights](https://github.com/Arhosseini77/SUM#pre-trained-weights).

Set the intended focal area up front. In Content Simulator, collect all reactions, including Public Ripple when enabled, before generating or importing heatmaps. In Ad Testing Lab, finish reactions and finalist scoring and approve the finalist roster before revealing the required overlays. Keep overlays and attention metadata out of worker prompts. Use heatmaps to diagnose predicted visual prominence. The accepted reaction records determine the simulation scores and rankings. See the [Ad Testing Lab attention contract](../../skills/audience-ad-testing-lab/references/visual-attention-saliency.md) and [Content Simulator workflow](../../skills/content-simulator/SKILL.md).

For CLI doctor, session doctor, and Content Simulator saliency, `--sum-repo` takes precedence over `SOUNDINGROOM_SUM_REPO`, with `SUM_REPO` as the legacy environment fallback.

For Content Simulator, an overlay produced by Attention Insight, Neurons, EyeQuant, or another documented provider can be imported without a GPU. Use a same-size PNG from the exact tested original and name its method in the evidence. Add an `--overlay` for each planned image. Run this after reactions are complete.

```bash
soundingroom simulate saliency \
  --plan /path/to/run/simulation-plan.json \
  --responses /path/to/run/round1-responses.jsonl \
  --provider imported_heatmap \
  --overlay 'draft-a=/path/to/draft-a-overlay.png'
```

Pass the resulting `saliency-index.json` to `soundingroom simulate aggregate` with `--saliency-index`. Ad Testing Lab uses the representation-bound import contract linked above.

### Live audience research

In Audience Panel Builder, use an authorized Apify MCP collection actor or a verified Last30Days route. Normalize Apify or curated JSON with `normalize-social-evidence.py mapped` and a mapping file. For Last30Days, use the stable `1.x` agent JSON export (`1.2+`) and the `last30days` normalizer. Keep local-corpus opt-out on. Manually exported JSON goes through the same normalization step. See [source selection and connector setup](../../skills/audience-panel-builder/references/source-strategy.md).

### Voicebanks, raking, and SSR

- Run `soundingroom panel voicebank-scrub --input /path/to/transcript.md --permissioned --output /path/to/voicebank-bundle.json` with permissioned transcripts. Review candidates for names, employers, unique events, and other identifying context before curating excerpts for a profile.
- Run `soundingroom panel rake-consumer --pool /path/to/pool.json --targets /path/to/targets.json --output /path/to/weights.json` with a local pool and matched Census/ACS margins. With DuckDB installed, use `--nemotron-parquet /path/to/nemotron.parquet` in place of `--pool` for a locally provisioned Nemotron-Personas-USA file. Supply margins for the same population, geography, and time period as the filtered pool. See [voicebank and raking commands](../../skills/audience-panel-builder/references/voicebank-and-consumer-raking.md).
- Collect Free-Text-First reactions before scoring intent. `soundingroom simulate ssr` maps text to distributions using semantic similarity to rating anchors. For Content Simulator, pass `--ssr-mode local-dense --ssr-model-path /path/to/model` to `soundingroom simulate aggregate`. Use the distributions to inspect intent alongside the original text and action choices. See the [aggregation and scoring workflow](../../skills/content-simulator/SKILL.md).

### Concordia crisis rehearsals

The native Game Master runs in the plugin using the host’s LLM. To use Concordia for multi-stage stakeholder memory, select `claude-subscription` or `codex-subscription` from a signed-in local CLI, or use a supported BYO API-key provider for the rehearsal. Concordia has its own provider settings. Its Gemini credential is `GOOGLE_API_KEY`. See the [Concordia provider table and rehearsal commands](../../skills/crisis-simulator/references/concordia-engine.md).

## Level 3 — Embed SoundingRoom into your platform

### Pattern A — Unified CLI

| Command family | Use it for |
| --- | --- |
| `doctor`, `install`, `setup`, `skills` | Inspect the environment, install into a supported host, provision power dependencies, and discover skills. |
| `mode`, `panel`, `data` | Work with session stages, audience panels, and privacy-reviewed aggregate evidence. |
| `ask`, `focus-group`, `simulate`, `crisis` | Run the deterministic steps for feedback, moderated discussions, content tests, and crisis rehearsals. |
| `ads`, `outcomes` | Use Ad Testing Lab and its real-world outcome preparation tools. |
| `run-workers` | Dispatch scoped jobs to the selected API provider after operator opt-in. |
| `mcp` | Start the stdio server or inspect its tool catalog. |

From Node, Python, Go, a Slack bot, an n8n workflow, or a Docker job, spawn the CLI with an argument array. Use one working directory per run. Use `soundingroom --version` for the CLI version, `soundingroom skills --json` for machine-readable skill discovery, and `soundingroom <family> --list` for the routed actions and script paths. Run `soundingroom <family> <action> --help` for the underlying script’s flags. The standalone install finds the bundled skills automatically. Set `SOUNDINGROOM_ROOT` only when you want to select a separate release checkout. Check exit codes and validate output files before handing them to the next stage or displaying them in your portal.

Each workflow has versioned inputs and outputs. For a Content Simulator integration, use the following file contract. See [Content Simulator schemas](../../skills/content-simulator/references/contracts.md) and the [supported output files](../reference/outputs-and-files.md).

| Stage | Reads | Writes |
| --- | --- | --- |
| Plan | `simulation-request.json` and any authorized saved panel or exact test assets referenced by the request | `simulation-plan.json` and `round1-jobs.json` |
| Collect reactions | The approved job list and the workflow prompt. Send each worker only its scoped packet. | `round1-responses.jsonl` with one JSON object per line. Stamp responses with a timezone-aware `collected_at` for heatmap sequencing. If Public Ripple is enabled, repeat planning and dispatch for `round2-ripple-jobs.json` and `round2-responses.jsonl`. |
| Aggregate and render | The frozen plan, accepted response records, and validated overlay index if used | `simulation-results.json` and a self-contained `simulation-readout.html`. |

For a text-only run, use the `simulate` CLI family. Run the planner, review its planned calls, then collect the responses using the workflow’s worker prompt. Resume with aggregation once the response file is present.

```bash
cd /path/to/sounding-room
run_dir=/path/to/agency-runs/run-001

soundingroom simulate plan \
  --request "$run_dir/simulation-request.json" --output-dir "$run_dir"

# Run the approved worker jobs and save $run_dir/round1-responses.jsonl here.

soundingroom simulate aggregate --run-dir "$run_dir"
soundingroom simulate render \
  --run-dir "$run_dir" --output "$run_dir/simulation-readout.html"
```

Keep plan approval, dispatch, and report delivery visible as separate steps in the platform. Serve reports only to people authorized for the run. Use the structured JSON for app logic and the offline HTML for review or PDF printing.

### Pattern B — Headless BYO-API-key worker execution

For a server-side queue or unattended workflow, use a provider API credential issued for that service. A personal chat subscription authenticates an interactive app or supported local CLI. The headless runner authenticates provider API requests from its own process and uses the project’s API permissions, quotas, and billing.

| `--provider` | Process environment variable |
| --- | --- |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai` | `OPENAI_API_KEY` |
| `gemini` | `GEMINI_API_KEY` |

Enable network LLM calls explicitly with `--allow-network-llm` or `SOUNDINGROOM_ALLOW_API_RUNNER=1`. The example assumes your service has injected the selected credential into the worker environment and approved the exact jobs and prompt.

```bash
soundingroom run-workers \
  --jobs /path/to/run/jobs.json \
  --prompt /path/to/run/prompt.md \
  --output /path/to/run/responses.jsonl \
  --provider anthropic --model claude-haiku-4-5-20251001 \
  --allow-network-llm
```

Use `--dry-run --json` to validate the inputs without dispatching or writing responses. Use `--max-workers` to cap concurrency and `--timeout` to set the timeout for each provider request in seconds. The runner sends text, including captions present in the job packets. The summary reports the number of local paths redacted and metadata fields removed. Use a vision-capable host with the original assets for reactions to visual material.

Start a fresh provider request per job. Supply only the scoped persona context and approved material for that job. Keep full plans, variant identity maps, credentials, and other workers’ responses outside the request. A staged workflow can include its own approved public signals in the packet. Return validated records to the workflow’s next step. Keep secrets out of arguments, prompts, result files, and logs. Record the run ID, stage, job count, and exit status without dumping process environments, request headers, or worker payloads.

### Pattern C — Thin local or self-hosted MCP server

The standard-library MCP server runs over stdio. After installing the wheel, launch `soundingroom mcp --workspace-root /path/to/agency-runs` or use the `soundingroom-mcp` entry point with the same flags. From the checkout you can also start it with `python3 -m soundingroom mcp --workspace-root /path/to/agency-runs`. Use `--repo-root` or `SOUNDINGROOM_ROOT` to select a separate plugin checkout, `--list-tools` to inspect the JSON catalog, and `--version` to show the server version. An agency backend can launch it as a child process using its own MCP client.

The MCP catalog exposes **19 tools by default** and **20 with both worker opt-ins**. Start with `tools/list` for input schemas and `resources/list` for available documentation.

| Workflow | Tool names |
| --- | --- |
| Runtime and discovery | `soundingroom_doctor`, `soundingroom_list_skills`, `soundingroom_mode_doctor` |
| Panel research | `soundingroom_scrub_transcript`, `soundingroom_rake_consumer_panel` |
| Content Simulator | `soundingroom_plan_content_sim`, `soundingroom_run_content_saliency`, `soundingroom_aggregate_content_sim`, `soundingroom_render_content_html` |
| Ask the Panel | `soundingroom_plan_ask_panel`, `soundingroom_aggregate_ask_panel`, `soundingroom_render_ask_html` |
| Focus Group Moderator | `soundingroom_plan_focus_group`, `soundingroom_focus_group_packet`, `soundingroom_aggregate_focus_group`, `soundingroom_render_focus_group_html` |
| Crisis Simulator | `soundingroom_plan_crisis`, `soundingroom_aggregate_crisis`, `soundingroom_render_crisis_html` |
| API worker runner | `soundingroom_run_isolated_workers` with both opt-ins |

Use `resources/read` with `soundingroom://docs/agency-platform-deployment`, `soundingroom://docs/how-it-works`, or one of the ten skill URIs in the form `soundingroom://skills/<skill-slug>/SKILL.md`, such as `soundingroom://skills/content-simulator/SKILL.md`.

Set `--workspace-root` to an existing run directory or a client-specific workspace. Repeat it to allow extra roots, for example a read-only model directory. Omitting it leaves tool paths without a workspace restriction. In a shared platform, launch with a separate root per client or job and restrict the service account’s filesystem permissions. Keep unrelated files and secrets outside those roots. `soundingroom_run_isolated_workers` is disabled by default. Enabling it through MCP requires **both** `--allow-network-llm` on the server launch command and `SOUNDINGROOM_ALLOW_API_RUNNER=1` in the server environment. Credentials belong in the child process environment via your secret manager.

| Operator setting | Purpose |
| --- | --- |
| `SOUNDINGROOM_SUM_REPO` | Local SUM checkout allowed for inference. The server also accepts the legacy `SUM_REPO` setting when this variable is unset. |
| `SOUNDINGROOM_SUM_MODEL_PATH` | Optional local model directory for SUM’s `from_pretrained` input. |
| `SOUNDINGROOM_SSR_MODEL_PATH` | Local embedding model directory for dense SSR. |
| `SOUNDINGROOM_ALLOW_API_RUNNER=1` | Environment opt-in for the MCP worker tool. Pass `--allow-network-llm` as well. |

Keep configured checkout and model paths inside the allowlisted workspace roots. Launch the server with the Python interpreter that has the required optional modules. Local SUM and SSR model inputs must match the operator’s configured directories.

The stdio server handles one request at a time. The worker tool returns when the batch completes or fails, and its timeout applies per provider call. For long batches, run the CLI worker separately from the server that handles interactive tools.

Copy the named scenario and replace placeholder paths with absolute paths. Use absolute executable paths if the GUI or service cannot find the commands on its `PATH`. The installed wheel resolves its skills and guides with `SOUNDINGROOM_ROOT` unset. [MCP client configs](../examples/mcp-client-configs.json)

| Host | What to copy |
| --- | --- |
| Claude Desktop | Copy `claude_desktop_deterministic` into `claude_desktop_config.json`, merging its `mcpServers` entry into the existing object if present. Use the absolute path to `soundingroom-mcp` in the Python environment where you installed the wheel. Fully restart Desktop after the edit. [MCP client configuration](https://py.sdk.modelcontextprotocol.io/get-started/real-host/#claude-desktop) |
| Cursor | Copy `cursor_project_mcp` into `.cursor/mcp.json` and point it at the installed `soundingroom-mcp` executable. It launches with a workspace root and no network LLM opt-in. [MCP client configuration](https://py.sdk.modelcontextprotocol.io/get-started/real-host/#cursor). |
| Agency backend | Use the launch fields from `agency_platform_headless_byo_api` and remove `_note`. Your backend resolves `${ANTHROPIC_API_KEY}` through its secret manager before spawning the server. For deterministic-only deployments, use the Cursor launch settings with the backend’s own workspace root. |

## Security, privacy, and client-facing claims

- **Review what leaves the agency.** Process CRM exports locally through Audience Data Lab. Pass only approved aggregates on to panel research. Use `prepare_transcript_voicebank.py` for permissioned transcripts and review the scrubbed excerpts for residual identifiers. Apply the same review before sending confidential drafts or images to an LLM or an external heatmap provider. [Privacy and data boundaries](../reference/privacy-and-data-boundaries.md).
- **Scope access to the run.** Enforce client access in the portal, give each MCP process a confined root, and keep secrets in the service environment. Log operational metadata and protect run artifacts that contain client content.
- **Describe what the results support.** Use simulated reactions as directional decision support for choosing edits and live tests. Reserve statistical polling, click or CTR forecasts, and revenue forecasts for methods and data that support those claims. Treat predicted visual prominence as a placement diagnostic. Use human eye tracking when you need observed gaze. [Synthetic evidence and validity](../concepts/synthetic-evidence-and-validity.md).
- **Preserve redistribution notices.** SoundingRoom is distributed under Apache-2.0. Retain `LICENSE` and `NOTICE` with redistributed copies, including the original InnovAItion Partners attribution, and mark modified files where required by the license. Check third-party model and dataset terms before redistributing them. [LICENSE](../../LICENSE), [NOTICE](../../NOTICE).
