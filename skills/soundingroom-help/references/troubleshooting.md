# SoundingRoom Troubleshooting & Setup Guide

Use `/soundingroom-help` for setup and troubleshooting. Use [SoundingRoom Mode](../../soundingroom-mode/README.md) via `/soundingroom-mode` to run a workflow across skills.

Quick answers for the most common setup, preset, connector, power-mode, HTML readout, and privacy questions across SoundingRoom.

---

## 1. Panel-Size Presets & Call Budgets

Every SoundingRoom testing skill shows you the exact planned call count *before* dispatching workers. Use this table to pick the right size:

| Preset | `ask-the-panel` | `content-simulator` | `crisis-simulator` | Best for |
| --- | ---: | ---: | ---: | --- |
| `pulse` | 1 per profile | 1 per profile | 1 per profile | Fast sanity check while drafting |
| `quick` | 20 | 18, or more when there are more grounded profiles | 18 | Rapid diagnostic or 2-variant check |
| `standard` | 40 | 40, or more when there are more grounded profiles | 42 | Client-ready comparisons & tabletops |
| `large` | 100 | 100 | 100 | High-resolution segment cuts & ripple tests |
| `custom` | Any positive int | Any positive int | Any positive int | Exact budget or stakeholder-requested count |

### How call counts multiply

- **`ask-the-panel`:** 1 isolated call per panelist in a roundtable (claim ratings are included in that same call) + 1 call per 1-on-1 follow-up question.
- **`content-simulator`:**
  - `N=1` diagnostic = `panel_size` calls.
  - `N=2–4` paired A/B = `panel_size × variants` isolated blind calls (counterbalanced so every panelist sees each variant in a fresh context).
  - `N=5–100` multi-variant automatically switches to stratified between-subject / balanced partial blocks so calls stay practical.
  - Adding **What-If scenarios** adds one pass per scenario; enabling **Round-2 Public Ripple** adds one ripple pass per `(variant, scenario)`.
- **`crisis-simulator`:** Runs 3 stages (incident breaks, up to 3 response drafts in Stage 2, second-wave ripple in Stage 3). Example: `large` (100 stakeholders) with 2 drafts plans ~500 stakeholder generations.
- **`audience-ad-testing-lab`:** Uses `complete_exposure` (2–6 ads) or `partial_exposure_maxdiff` (7–100 ads) with a `maximum_synthetic_panelists` ceiling on unique job slots plus frozen boundary and finalist reserves.

**Tip to save quota:** Always iterate rough drafts at `pulse` or `quick`, tighten the copy, and reserve `large` (100) for final contenders.

---

## 2. Where Saved Panels Live & Reusing v2 / v3 ZIPs

- **What `audience-panel-builder` outputs:**
  - `audience-panel-review.html` and `audience-research-report.html` — **read these** to review personas, sources, and evidence gaps.
  - `saved-audience-panel.json` — canonical machine-readable panel (`v2` or `v3`).
  - `audience-panel-package.zip` (or `audience-panel-package-v3.zip`) — portable transfer/registration archive. Never treat the ZIP as your human preview surface.
- **Where panels are saved:** In the run/output directory you chose (or registered in your local audience library root if you ran `register-approved-panel.py`).
- **How to reuse a panel across skills:** Pass the path to either `saved-audience-panel.json` or the `audience-panel-package*.zip` directly into `ask-the-panel`, `content-simulator`, `crisis-simulator`, `focus-group-moderator`, or `audience-ad-testing-lab`. Skills that sample a roster can use the effective profile weights from the `v3` ZIP. The Focus Group Moderator seats the requested profiles or fills seats across available segments. Its readout reports counts for that room.
- **Don't have a saved panel yet?** `ask-the-panel`, `content-simulator`, `crisis-simulator`, and `audience-ad-testing-lab` all accept a **quick inline / provisional audience description** so you can test immediately—just note that provisional panels are run-local (never registered for reuse) and carry no external research citations.

---

## 3. Connecting Live Apify MCP or Last30Days vs. Manual JSON Exports

In `audience-panel-builder`, recent social/community research works in three ways—none of them is a hard dependency:

1. **Native public research (always available):** Uses your runtime's built-in web search, browser, and public sources directly. No external connectors needed.
2. **Live Apify MCP vs. manual Apify JSON export:**
   - **Live MCP:** If an Apify MCP server is connected in your client (Claude Code, Claude Desktop, Codex, or Gemini CLI) and verified in `connector-capability-inventory-v1` (`run_apify_actor`), Panel Builder inspects the actor schema at runtime, runs permitted read-only collection actors, and normalizes the dataset via `scripts/normalize-social-evidence.py mapped`.
   - **Manual export:** Export any Apify dataset (or curated social export) to JSON and supply it with a mapping file (`social-export-mapping-v1`). Panel Builder normalizes it through the exact same `mapped` script.
3. **Live Last30Days vs. supplied Last30Days JSON export:**
   - **Live `/last30days`:** When verified in the runtime (`run_last30days_export`), Panel Builder requests the stable `1.x` (`1.2+`) versioned agent JSON export and normalizes it with `--access-route live_last30days_agent_export`.
   - **Manual export:** Run `/last30days <topic> — return the versioned agent JSON export` yourself and hand the JSON file to Panel Builder.
   - **Common error:** Never pass `--json-profile=raw` from Last30Days—it is unversioned and rejected by the normalizer. Always use the stable `1.x` (`1.2+`) agent JSON profile, keeping local-corpus opt-out on by default.

---

## 4. Concordia 2.4 Power Mode (`crisis-simulator`)

By default, `crisis-simulator` runs its **built-in native Game Master** using your host assistant + Python 3 stdlib—**zero API keys and zero extra packages required**.

Use **DeepMind Concordia 2.4 power mode** when you want local CLI execution with persistent entity memory and simultaneous batches:

### Setup (Python 3.12+, zero PyTorch)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r skills/crisis-simulator/requirements-concordia.txt
```

No PyTorch or `sentence-transformers` is required—all providers either use lightweight provider embeddings or local NumPy deterministic token hashing.

### Choosing a provider

| Provider | Auth / Setup | Notes |
| --- | --- | --- |
| `codex-subscription` | Signed-in local Codex CLI subscription | Uses your existing Codex subscription; no separate API billing key needed. |
| `claude-subscription` | Signed-in local Claude CLI subscription | Uses your existing Claude subscription; no separate API billing key needed. |
| `gemini` | `GOOGLE_API_KEY` | Default: `gemini-2.5-flash` + `gemini-embedding-001`. |
| `openai` | `OPENAI_API_KEY` | Default: `gpt-4.1-mini` + `text-embedding-3-small`. |
| `anthropic` | `ANTHROPIC_API_KEY` | Default: `claude-haiku-4-5-20251001` + local NumPy hashing. |
| `ollama` | `OLLAMA_HOST` (e.g., `http://127.0.0.1:11434`) | Fully local; pull your text model (e.g., `llama3.1`) and embedding model (`nomic-embed-text`) first. |

### Safe pre-flight checks & rate limits

- **Preview call counts (zero spend, no optional deps needed):** add `--plan-only`.
- **Smoke-test the pipeline end-to-end with fixture data:** add `--dry-run`.
- **Hitting provider rate limits?** Lower `--batch-size` from `8` (e.g., `--batch-size 4` or `2`).
- **Mid-run failure?** The runner stops with the exact failing packet ID and never writes a partial/corrupt export.

---

## 5. Offline HTML Readouts & PDF Printing

- **100% offline & self-contained:** HTML readouts from `ask-the-panel`, `content-simulator`, `crisis-simulator`, `focus-group-moderator`, `audience-ad-testing-lab`, and `audience-panel-builder` embed their own CSS, fonts, interactive filters, and JSON/CSV download payloads with zero external network requests. Just double-click the `.html` file in any browser.
- **Exporting to PDF:** Open the HTML file in Chrome, Safari, Edge, or Firefox and use **Print → Save as PDF** (enable *Background graphics* for clean cards and charts).
- **Check Downloads before sharing externally:** Readouts include downloadable JSON/CSV payloads (and interview transcripts or draft excerpts). Review whether the embedded stimulus or crisis draft is safe for the recipient before forwarding the file.

---

## 6. CRM & Private Data Privacy Boundaries

SoundingRoom enforces strict separation between private row-level data and LLM prompts:

- **Always start private files in `audience-data-lab`:** Raw CRM, customer, sales, retention, or event-level CSV/JSON/JSONL/XLSX files must never be handed directly to `audience-panel-builder`, `content-simulator`, `ask-the-panel`, or `audience-ad-testing-lab`.
- **What never enters prompts or saved panels:** Names, emails, phone numbers, social handles, account/device/cookie IDs, IP addresses, raw rows, and person-level free text.
- **How privacy is enforced:** `audience-data-lab` profiles files locally, requires explicit column classification and data-owner approval before processing, records small-cell suppression observations in the audit for review, and emits a hash-bound aggregate JSON handoff (`authorized-audience-handoff-v1`, `audience-first-party-evidence-v1`, or `audience-performance-evidence-v1`). Review that handoff before approval.
- **Ad-platform exports vs. CRM:** `real-world-outcome-data-prep` accepts **aggregate** ad-platform exports (Meta, Google Ads, LinkedIn, TikTok, DV360, The Trade Desk, Xandr, generic programmatic) only—it rejects CRM, analytics, and person/event/device-level exports.

## 7. Voicebanks, Consumer Raking, and Response Options

- **Permissioned transcripts.** Run `prepare_transcript_voicebank.py` with
  `--permissioned` for material approved for this use. Review its local
  output for residual identifiers, curate excerpts, and use `--validate-pack`
  to bind a companion pack to the exact saved panel. See the
  [voicebank instructions](../../audience-panel-builder/references/voicebank-and-consumer-raking.md#prepare-permissioned-transcripts).
- **Consumer IPF raking.** Use `rake_consumer_panel.py` for US consumer
  profiles with approved margins. Check coverage, convergence, and
  effective sample size before using the weights. See the
  [raking instructions](../../audience-panel-builder/references/voicebank-and-consumer-raking.md).
- **Semantic Similarity Rating.** In Content Simulator, set
  `--ssr-mode lexical` on the aggregator for a `non_diagnostic_smoke` check of trigram overlap. The
  `local-dense` option also needs `--ssr-model-path`, an already-provisioned
  model directory, and local dependencies. See the
  [response options](../../content-simulator/README.md).
- **Verbalized Sampling.** Set `--sampling-mode verbalized` on the
  Content Simulator or Ask the Panel planner before dispatch. Follow the
  corresponding worker contract for five plausible candidates per job.
  The aggregator makes one repeatable draw per job using all stated probabilities as weights. Choose `verbalized_tail` to restrict the draw to probabilities at or below 0.10 when available.
