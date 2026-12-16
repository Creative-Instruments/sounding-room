# Concordia power mode

Use power mode on a local CLI with Python 3.12 or newer. It uses [DeepMind Concordia v2.4](https://github.com/google-deepmind/concordia/releases/tag/v2.4.0) entities and its simultaneous engine to collect structured stakeholder turns in bounded batches. A SoundingRoom Game Master supplies the observations and resolves stage transitions from those turns. Shared public signals and private memory carry across the three stages.

## Setup

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-concordia.txt
```

### Use a local subscription

On macOS or Linux, install a current Codex or Claude Code CLI and sign in with the account you want the rehearsal to use. These providers use the CLI's existing subscription sign-in and local NumPy token hashing for embeddings.

| Provider | Sign in | Text model |
| --- | --- | --- |
| `codex-subscription` | Run `codex login` and choose ChatGPT sign-in (Plus or Pro) | Codex's configured default |
| `claude-subscription` | Run `claude auth login` and choose Claude account sign-in (Pro, Max, or Team with Claude Code access) | Claude Code's configured default |

A rehearsal reuses one CLI process and sends one request at a time. Codex starts a fresh ephemeral, read-only thread for each stakeholder. Claude Code clears the conversation before each request. Both CLIs run with model tools and MCP disabled. Use `--model` to select an available model, for example `--provider claude-subscription --model haiku`.

### Use an API key or Ollama

Set the environment variable for the provider you intend to use. Override the defaults with `--model` and, for providers that embed over their connection, `--embedding-model`.

| Provider | Environment variable | Default text model | Default embeddings |
| --- | --- | --- | --- |
| `gemini` | `GOOGLE_API_KEY` | `gemini-2.5-flash` | `gemini-embedding-001` |
| `openai` | `OPENAI_API_KEY` | `gpt-4.1-mini` | `text-embedding-3-small` |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-haiku-4-5-20251001` | Local deterministic token hashing |
| `ollama` | `OLLAMA_HOST` (for example `http://127.0.0.1:11434`) | `llama3.1` | `nomic-embed-text` |

For Ollama, start the server and pull the generation and embedding models. Gemini, OpenAI and Ollama embed through their existing provider connection. Anthropic and both subscription providers use the local NumPy embedder without model downloads. Text generation sends the scoped packets to the selected provider. For remote embeddings, requests contain the stakeholder context or public signal text needed for ordering. Use a provider approved for the material in your rehearsal.

## Run

```sh
python scripts/run_concordia_crisis.py --brief brief.json --roster roster.json --preset pulse --provider codex-subscription --output crisis-run.json --plan-only
python scripts/run_concordia_crisis.py --brief brief.json --roster roster.json --preset pulse --provider codex-subscription --output crisis-run.json
python scripts/render_crisis_report.py --input crisis-run.json --output crisis-report.html
```

Use `--preset custom --size 50` for 50 stakeholders or set any higher count. A 100-stakeholder rehearsal with two drafts plans 500 text generations. The CLI prints planned calls and maximum text and embedding attempts. Each provider call gets up to three attempts with backoff. Text calls retry malformed JSON and reactions that fail validation. Stage 3 embedding work depends on which public signals are shared. The in-process cache can reuse embeddings. Reduce `--batch-size` from 8 if your provider rate limit is tight.

Set `--max-tokens` to change the response budget from the default 2048. For subscription providers, that budget is a request in the prompt and the CLI controls sampling. For API-key providers or Ollama, use `--temperature` to override the default 0.45 or `--temperature none` to omit optional sampling controls.

The runner saves an atomic checkpoint at `<output>.checkpoint.json` after each accepted reaction and completed stage. After a failure, repeat the command with `--resume`, the same inputs, output path, provider models, and sampling settings. The runner skips the reactions and stages already saved. For a subscription run, it also remembers the model reported by the CLI so a changed default cannot silently switch models midway. The checkpoint contains the rehearsal state and stakeholder reactions. The runner removes it after successfully writing the final report.

`--dry-run` creates a clearly marked fixture report with zero provider calls, no keys, and no optional packages. `--plan-only` also works without optional dependencies. A live run names the packet that failed once retries are exhausted. The report is exported after all three stages validate.
