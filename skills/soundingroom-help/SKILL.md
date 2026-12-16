---
name: soundingroom-help
version: 1.0.0
license: Apache-2.0
description: Interactive guide, skill router, recipe book, and troubleshooter for SoundingRoom by Creative Instruments. Use when someone asks "how do I use SoundingRoom", "SoundingRoom help", "/soundingroom-help", "which SoundingRoom skill should I use", "getting started with SoundingRoom", "what can SoundingRoom do", "walk me through testing...", or asks about platform deployment, the CLI or MCP server, SUM, DuckDB, SSR, Concordia, panels, presets, Apify MCP, Last30Days, CRM privacy boundaries, or offline HTML readouts.
---

# SoundingRoom Help

Interactive router and quick-start guide for **SoundingRoom** by Creative Instruments. Use this skill to match any marketing, agency, comms, or research task to the right SoundingRoom skill, give a ready-to-run prompt, or answer setup and troubleshooting questions.

Use `/soundingroom-help` for read-only guidance. When the user asks to run an end-to-end workflow across skills, route them to [SoundingRoom Mode](../soundingroom-mode/SKILL.md) via `/soundingroom-mode`.

## Step 1: Load or build your audience panel

For test guidance and starter prompts, first ask about a saved panel or use the
path the user already gave. If none fits, recommend `audience-panel-builder`
first to build and save a grounded panel before testing. Route any private CRM
preparation through `audience-data-lab`. Recommend a quick inline audience
only when the user explicitly asks to skip research for a rough gut check.
Label this choice a **provisional, ungrounded scratchpad audience** in the
starter prompt and have Mode show the label at plan approval. Mode checks
saved inputs during execution. Help gives guidance only.

## Plain-English Skill Router

| Skill | Use it when you want to… | Key inputs & modes |
| --- | --- | --- |
| `audience-data-lab` | Turn private CRM, customer, or performance CSV/JSON/JSONL/XLSX files into privacy-reviewed aggregate handoffs. | Local privacy boundary; 3-step approval; never puts raw rows or PII in prompts. |
| `audience-panel-builder` | Research, build, refresh, audit, or calibrate reusable audience panels. | Census/BLS, surveys, native social, optional live Apify MCP & Last30Days (or manual JSON exports); outputs v2/v3 JSON + portable ZIP + HTML review. |
| `ask-the-panel` | Pressure-test rough drafts, positioning, value props, pricing ideas, or open questions in a roundtable or 1-on-1 persona interview. | Saved panel JSON/ZIP or explicit opt-in to a provisional audience; `pulse`, `quick` (20), `standard` (40), `large` (100), `custom`. |
| `content-simulator` | Simulate how an audience reacts to and acts on any non-ad content, pitch, offer, or pricing variation. | `N=1` diagnostic or `N=2–100` blind A/B & multi-variant across `email`, `landing_page`, `pitch_and_pricing`, `social_and_pr`, `decks_and_longform`, or `custom`; What-If re-runs & Round-2 Public Ripple; `pulse`, `quick` (18), `standard` (40), `large` (100), `custom`. |
| `crisis-simulator` | Rehearse a 3-stage PR, outage, or leadership crisis (incident breaks → draft statement showdown & screenshot-dunk flags → second-wave ripple & press Q&As). | Built-in zero-key Game Master by default, or optional DeepMind Concordia 2.4 power mode (`codex-subscription`, `claude-subscription`, `gemini`, `openai`, `anthropic`, or local `ollama`); `pulse`, `quick` (18), `standard` (42), `large` (100), `custom`. |
| `audience-ad-testing-lab` | Screen 2–100 finished paid ads (`copy_only`, `static_image`, `carousel`, `video_representation`) to shortlist winners for live testing. | Complete exposure (2–6 ads) or partial-exposure MaxDiff + Davidson boundary (7–100 ads), post-approval visual attention heatmaps, marketer HTML dashboard. |
| `focus-group-moderator` | Run a structured discussion where personas hear and respond to each other, or let a moderator conduct a guided interview. | 4–8 seats for a group or one for an interview, 2–5 topics, sealed blind baselines, offline transcript and debrief. |
| `real-world-outcome-data-prep` | Preregister an Ad Testing Lab prediction before launch and import aggregate Meta, Google, LinkedIn, TikTok, or DSP exports afterward. | `Prepare Study` (pre-launch) & `Import Results` (post-campaign) for held-out validation & calibration. |
| `soundingroom-mode` | Execute or resume an end-to-end playbook. | Playbook G covers moderated focus groups and guided interviews. |
| `soundingroom-help` | Find a skill or get help using it. | Read-only guidance, setup answers, and starter prompts. |

### Common Multi-Skill Sequences

- **Private data → reusable panel → test:** `audience-data-lab` → `audience-panel-builder` → `content-simulator` / `ask-the-panel` / `audience-ad-testing-lab`
- **Build once → use everywhere:** `audience-panel-builder` → reuse the saved JSON or ZIP across `ask-the-panel`, `content-simulator`, `crisis-simulator`, `focus-group-moderator`, and `audience-ad-testing-lab`
- **Saved panel → screen ads → validate against live spend:** `audience-ad-testing-lab` → `real-world-outcome-data-prep` → `audience-panel-builder` (validation/calibration)

## How to Answer Help Requests

Follow this four-part structure for every help or "how do I test X?" question:

1. **Diagnose in one line:** State clearly what the user is trying to accomplish and which SoundingRoom skill (or 2-step sequence) fits best.
2. **Give a copy-pasteable starter prompt:** Tailor the prompt to their content and decision. Include the saved panel path or the instruction to build the panel first, unless the user explicitly opted into the provisional route.
3. **Recommend a preset & output:** For a moderated focus group, use a 4–8 seat roster and state the planner's turn budget. For skills that use presets, name the right panel-size preset (`pulse`, `quick`, `standard`, `large` 100, or `custom`) for their stage of work, and note that the run produces a self-contained offline HTML readout.
4. **Keep tone clean and direct:** Include one brief note that SoundingRoom uses simulated audience panels. Never lecture or add walls of disclaimers.

### Quick-Pick Rules of Thumb

- **Rough idea, headline, or "why would a CFO object?"** → `ask-the-panel` (roundtable + 1-on-1 follow-up).
- **See how views change after peers speak** → `focus-group-moderator` (guided discussion). Use `ask-the-panel` for blind independent reactions or a manual 1-on-1 where you ask each question.
- **Email, landing page, pricing tier, sales offer, social post, deck, or article** → `content-simulator`.
- **Unfolding incident, holding statement, CEO apology, or press Q&A prep** → `crisis-simulator`.
- **2–100 finished paid ads needing a shortlist + attention heatmaps** → `audience-ad-testing-lab`.
- **No saved panel fits the audience** → `audience-panel-builder` first.
- **Want to use private CRM/customer CSVs or spreadsheets as evidence** → prepare approved summaries in `audience-data-lab`.
- **Deploy SoundingRoom, use the unified CLI or MCP server, or install SUM, DuckDB, SSR, or Concordia** → read [platform deployment](references/platform-deployment.md).

## Deep-Dive References

Read only the reference file the user's question needs:

- **[End-to-end recipes](references/recipes.md):** 8 copy-paste agency and marketer workflows (pricing page & offer test, reusable panel build, roundtable + 1-on-1 drill-down, crisis rehearsal, 20+ paid-ad screening, CRM-to-panel pipeline, and scaling to 100 panelists with What-If & Public Ripple, and a moderated focus group).
- **[Troubleshooting & setup](references/troubleshooting.md):** Quick answers on panel-size presets & call budgets, where saved v2/v3 panels live, live Apify MCP & Last30Days vs. manual JSON exports, Concordia 2.4 power mode (subscriptions, API keys, Ollama, zero PyTorch), offline HTML & PDF printing, CRM privacy boundaries, and optional transcript voicebanks, consumer raking, SSR, and verbalized sampling.
- [Platform deployment](references/platform-deployment.md) covers the unified CLI, MCP host configuration, the opt-in worker runner, and optional modules.
