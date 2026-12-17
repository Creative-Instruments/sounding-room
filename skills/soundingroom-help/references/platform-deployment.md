# Choose a SoundingRoom deployment

| Route | Use it when |
| --- | --- |
| Plugin skills | A team works in Claude Desktop/Cowork, Claude Code, Codex, or Gemini CLI. Start with `/soundingroom-help` or run a playbook with `/soundingroom-mode`. |
| Unified CLI (`soundingroom`) | A script, workflow engine, or backend needs repeatable planning, validation, scoring, or HTML rendering from local files. |
| MCP server (`soundingroom mcp` or `soundingroom-mcp`) | An MCP host needs deterministic tools and read-only skill and guide resources. Launch over stdio with `--workspace-root /path/to/agency-runs`. Use `--list-tools` or MCP `tools/list` to inspect the 19 default tools. |
| Headless BYO-API runner (`soundingroom run-workers`) | A backend needs to send approved, scoped text jobs to Anthropic, OpenAI, or Gemini with its own API credentials. The CLI accepts `--allow-network-llm` or `SOUNDINGROOM_ALLOW_API_RUNNER=1`. The MCP server requires both to expose the 20th tool, `soundingroom_run_isolated_workers`. |

## Install the standalone CLI and configure a host

The wheel includes the skills and runtime resources. Run the CLI on demand without a local checkout.

```bash
uvx --from git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0 soundingroom doctor
```

For regular use, install into your active Python environment. Preview the host install from the project directory and drop `--dry-run` when you’re ready to apply it.

```bash
pip install git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0
soundingroom install --target codex --scope project --dry-run
```

Choose `claude`, `codex`, `gemini`, or `cursor` to install skills for one coding client, or `all` for all four. Use `--scope project` or `--scope user` to choose where the skills are installed. The Claude Code target also installs the SoundingRoom agent, and Cursor also gets MCP configuration. Choose `claude-desktop` explicitly for Desktop MCP configuration. Claude Desktop and user-scope installs that include Cursor require an existing workspace via `--workspace-root /path/to/agency-runs`. Use the plugin ZIP for Desktop or Cowork skills. See `soundingroom install --help` for options.

Run the installer from a persistent Python environment and keep generated MCP entries local. They include absolute paths to the environment and workspace. Use `--force` when you intend to replace an existing SoundingRoom entry with different settings.

The installer copies skills into the host’s native folders. Those copies omit the sealed SoundingRoom runtime root. For audited Real-World Outcome Data Prep runs, use the `soundingroom outcomes` commands, which execute against the sealed runtime bundled in the wheel or the full release checkout. Install the wheel with the `outcomes` extra to include NumPy and openpyxl.

```bash
pip install "soundingroom[outcomes] @ git+https://github.com/Creative-Instruments/sounding-room.git@v2.3.0"
soundingroom outcomes --list
```

Start wheel-installed MCP with `soundingroom mcp --workspace-root /path/to/agency-runs` or use `soundingroom-mcp` with the same flags. The wheel finds its bundled resources with `SOUNDINGROOM_ROOT` unset.

## Check and extend a local install

Run `soundingroom doctor` after installation or `python3 -m soundingroom doctor` from a release checkout. Use Python 3.11 or newer, or Python 3.12 or newer for the Concordia setup example. Preview power module setup before installing into the external environment. Use `soundingroom skills --json` for the CLI skill inventory. The setup choices are `sum`, `ssr`, `duckdb`, `concordia`, `excel`, or `all` to select all five.

```bash
soundingroom setup --with ssr,duckdb,concordia --dry-run
soundingroom setup --with ssr,duckdb,concordia --venv "$HOME/.soundingroom/venv"
```

| What you need | Setup and first check |
| --- | --- |
| Attention heatmaps | Run `soundingroom setup --with sum --sum-dir "$HOME/.soundingroom/SUM"` for the checkout and PyTorch foundation. Install the upstream inference dependencies and model weights separately. For an import-only run, use overlays for the exact original images. Keep overlays out of worker inputs. Generate or import them after Content Simulator reactions or after Ad Testing Lab's finalist approval and scoring. |
| Live audience and social discovery | Connect and verify Apify MCP or Last30Days in the Panel Builder host. Provide a supported JSON export if live access is unavailable. These connectors are configured in the host. |
| Voicebanks and US consumer raking | Use `prepare_transcript_voicebank.py` and `rake_consumer_panel.py` locally with the standard library. Run `soundingroom setup --with duckdb` if you want to rake a seed pool from local Nemotron-Personas-USA Parquet. Review scrubbed excerpts and raking diagnostics before reuse. |
| Semantic Similarity Rating (SSR) | Run `soundingroom setup --with ssr` and provision the embedding model locally. Use dense SSR after collecting free-text reactions. |
| Concordia crisis rehearsals | Run `soundingroom setup --with concordia` with Python 3.12+. Use `claude-subscription`, `codex-subscription`, or a supported API-key provider. Verify the plan with `--plan-only` before calling a provider. |
| Excel workbook input | Run `soundingroom setup --with excel` to install `openpyxl`. Test with a fictional workbook. |

For MCP, the operator sets `SOUNDINGROOM_SUM_REPO` for the trusted SUM checkout. Set `SOUNDINGROOM_SUM_MODEL_PATH` for a local SUM model directory and `SOUNDINGROOM_SSR_MODEL_PATH` for the dense SSR model directory as needed. Keep these paths within the configured workspace roots. Use `resources/list` for the document inventory and `resources/read` with `soundingroom://docs/agency-platform-deployment` for the guide.

Run `soundingroom doctor` again with the Python environment that will execute the workflow. Start private CRM work in Audience Data Lab. Review scrubbed transcripts locally and pass only cleared excerpts or approved aggregates into persona context. Frame results as directional feedback from simulated audiences.

For team rollout, scripts, and hosting patterns, see the [Agency Platform & Full-Stack Deployment Guide](https://github.com/Creative-Instruments/sounding-room/blob/main/docs/guides/agency-platform-deployment.md) and [MCP client configs](https://github.com/Creative-Instruments/sounding-room/blob/main/docs/examples/mcp-client-configs.json) in the release repository.
