# SoundingRoom End-to-End Recipes

Use these recipes to plan a run. To have SoundingRoom carry out a multi-skill workflow, use [SoundingRoom Mode](../../soundingroom-mode/README.md) via `/soundingroom-mode`.

Eight copy-paste workflows for marketers, agency teams, and comms leads. Replace the bracketed details with your own content or panel path.

> Reminder: SoundingRoom uses simulated audience panels to surface reactions, fault lines, and revision priorities before live launch.

---

## 1. Test a Pricing Page & Tier Offer

- **Skill:** `content-simulator` (`landing_page` or `pitch_and_pricing` channel)
- **Recommended preset:** `standard` (40 panelists) for a stakeholder-ready comparison; start with `quick` (18) if you're still iterating on rough copy.
- **When to use it:** You want to know whether publishing transparent pricing tiers or a self-serve sandbox actually moves buyers toward signing up—and which objections block them.

### Copy-paste starter prompt

```text
Use content-simulator on the landing_page channel (or pitch_and_pricing for proposal decks) with the standard preset (40 panelists).
Audience: load a saved panel for mid-market Operations Directors and Business Systems Managers evaluating workflow software, or build one with audience-panel-builder before testing.
Run a blind A/B comparison of these two variants:
- Variant A (baseline): [paste Contact-Sales Gate pricing page]
- Variant B: [paste Transparent $49/mo Starter Tier + 14-Day Free Sandbox page]
Primary goal: convert now (start sandbox trial) or inspect pricing and proof details.
Also run a What-If scenario where the buyer's software budget is frozen for Q3 and they need fast self-serve validation.
Show me the planned call count before dispatching.
```

### What you get

- Blind, counterbalanced action shifts (percentage-point deltas by variant and segment), 1–5 diagnostic driver scores, verbatim buyer reactions/internal forwards, What-If before/after deltas on the same frozen panel, and a self-contained offline `simulation-readout.html`.

---

## 2. Build a Research-Backed Buyer Panel Once and Reuse It Everywhere

- **Skill sequence:** `audience-panel-builder` → reuse across `ask-the-panel`, `content-simulator`, `crisis-simulator`, `focus-group-moderator`, and `audience-ad-testing-lab`
- **Recommended preset:** Build the panel once (typically 6–15 grounded profiles), then scale up or down at test time (`pulse` to `large` 100) without re-running research.
- **When to use it:** You work with the same target audience across multiple campaigns, pitches, or client deliverables and want evidence-grounded personas backed by Census/BLS, surveys, and recent social/community language.

### Copy-paste starter prompt

```text
Use audience-panel-builder to create a reusable research-backed panel for [target audience, e.g., "US mid-market HR directors and CFOs evaluating benefits platforms"].
Geography & market: [e.g., United States, 100-1,500 employee companies].
Decision context: [e.g., annual benefits renewal and vendor switching].
Use structural public data, recurring surveys, and recent social/community research (use live Apify MCP or Last30Days if verified available; otherwise native public research).
Present the research plan first and pause for my approval before collecting sources.
```

### What you get

- An approval-gated research brief (`audience-research-report.html`), marketer-readable panel review (`audience-panel-review.html`), canonical `saved-audience-panel.json`, and portable `audience-panel-package.zip` (v2/v3) ready to pass directly into any downstream SoundingRoom skill.

---

## 3. Quick Messaging / Positioning Roundtable + 1-on-1 Skeptical-Buyer Drill-Down

- **Skill:** `ask-the-panel` (Panel Roundtable → 1-on-1 Persona Follow-Up)
- **Recommended preset:** `quick` (20 panelists) or `pulse` (1 per profile) for fast positioning checks.
- **When to use it:** You have a rough tagline, positioning statement, or pricing angle—not a finished asset—and want to hear where segments split, then interrogate the toughest skeptic directly.

### Copy-paste starter prompt (Step 1 — Roundtable)

```text
Use ask-the-panel for a Panel Roundtable with the quick preset (20 panelists).
Audience: load the saved panel for agency founders, growth leads, and enterprise procurement managers, or build it with audience-panel-builder first.
Question: What is your honest reaction to this positioning statement, and what makes you skeptical?
Copy: "[paste rough positioning statement or value prop]"
Have each panelist rate these two claims on a 0-10 scale:
1. "This solves an urgent problem I actually have."
2. "I believe they can deliver this without adding work for my team."
Show the planned call count before dispatching.
```

### Copy-paste follow-up prompt (Step 2 — 1-on-1 Drill-Down)

```text
Now run a 1-on-1 Persona Follow-Up in ask-the-panel with the most skeptical [e.g., CFO / Procurement] panelist from that roundtable.
Ask them: "What exact proof, guarantee, or pricing structure would change your mind from a pass to taking a 20-minute call?"
Update the HTML readout with the interview transcript.
```

### What you get

- Consensus themes, segment fault lines, claim score distributions, verbatim objections, an in-character 1-on-1 interview transcript, and an offline HTML readout with segment filters and JSON download.

---

## 4. Rehearse a PR / Outage Crisis Before Publishing a Holding Statement

- **Skill:** `crisis-simulator` (3-stage rehearsal: incident breaks → statement showdown → second-wave ripple & press Q&As)
- **Recommended preset:** `quick` (18 stakeholders) or `standard` (42) for fast tabletop prep; `large` (100) for high-stakes public incidents.
- **Two engine options:**
  - **Built-in native Game Master (default):** Zero API keys, zero extra installs. Works in Claude Desktop/Cowork, Claude Code, Codex, and Gemini CLI.
  - **Optional DeepMind Concordia 2.4 power mode:** Persistent entity memory and simultaneous batches on local CLI—supports subscription-backed `codex-subscription` / `claude-subscription`, API keys (`gemini`, `openai`, `anthropic`), or local `ollama`.

### Copy-paste starter prompt (Native Game Master)

```text
Use crisis-simulator with the native Game Master and the quick preset (18 stakeholders).
Incident: [describe what happened, what is public, and what is still internal].
Stakeholders: load a saved panel for enterprise customers, trade press, employees, and industry commentators, or build it with audience-panel-builder first.
Compare these two response drafts in Stage 2:
- Draft A (conservative holding statement): [paste Draft A]
- Draft B (transparent CEO note with remediation timeline): [paste Draft B]
Show me the stakeholder mix and total reaction calls across all 3 stages before dispatching.
```

### Optional Concordia 2.4 power-mode CLI commands

```bash
# 1. Inspect planned calls first (zero spend)
python3.12 skills/crisis-simulator/scripts/run_concordia_crisis.py \
  --brief brief.json --panel saved-audience-panel.json --preset large \
  --provider codex-subscription --output crisis-run.json --plan-only

# 2. Run (swap --provider to claude-subscription, gemini, openai, anthropic, or ollama)
python3.12 skills/crisis-simulator/scripts/run_concordia_crisis.py \
  --brief brief.json --panel saved-audience-panel.json --preset large \
  --provider codex-subscription --output crisis-run.json

# 3. Render offline HTML report
python3.12 skills/crisis-simulator/scripts/render_crisis_report.py \
  --input crisis-run.json --output crisis-report.html
```

### What you get

- Draft-by-draft escalation shifts, exact lines flagged as screenshot-dunk risks, second-wave backlash trajectories, tough press/customer Q&As to prepare for, and an offline `crisis-report.html` with JSON + CSV downloads.

---

## 5. Screen 20+ Paid Ads With Visual Attention Heatmaps

- **Skill:** `audience-ad-testing-lab` (optional follow-on: `real-world-outcome-data-prep`)
- **Method:** Automatically uses `partial_exposure_maxdiff` (4-item balanced blocks + Davidson boundary resolution) for 7–100 ads, or `complete_exposure` for 2–6 ads.
- **When to use it:** You have a batch of finished paid ads (`static_image`, `carousel`, `video_representation`, or `copy_only`) and need a rigorous, auditable shortlist for live media spend—plus post-approval visual attention heatmaps on imagery.

### Copy-paste starter prompt

```text
Use audience-ad-testing-lab to screen these [24] finished static-image paid ads.
Audience: load the approved panel for US e-commerce founders, or use audience-panel-builder to create one before screening.
Creative folder: [path/to/ads/].
Goal: shortlist the top [4] ads to enter our live Meta test, and run automatic post-approval attention heatmaps on the approved finalists.
Pause at the run-plan gate and show me grounded profiles, planned isolated synthetic executions, and estimated model calls before dispatching.
```

### Optional next step after selecting winners

Run `real-world-outcome-data-prep` in **Prepare Study** mode *before* launching the live campaign, then **Import Results** afterward with your Meta/Google/LinkedIn/TikTok/DSP aggregate export to package held-out validation evidence.

### What you get

- Screened shortlist with boundary resolution, finalist approval gate, post-approval visual attention heatmaps for imagery, full downloadable audit lineage, and a self-contained marketer HTML dashboard.

---

## 6. Turn Private CRM / Customer CSVs Into Safe Panel Evidence

- **Skill sequence:** `audience-data-lab` → `audience-panel-builder`
- **When to use it:** You have permissioned first-party CRM, customer, sales, or campaign CSV/JSON/JSONL/XLSX files and want real customer segments/patterns informing your panel *without* ever exposing raw rows or PII to an LLM.

### Copy-paste starter prompt (Step 1 — Privacy-Safe Profiling & Aggregation)

```text
Use audience-data-lab to profile and prepare privacy-reviewed aggregate evidence from [path/to/crm-export.csv].
Data owner & permission: [e.g., Marketing Ops approved for internal audience research, aggregate-only release, retain raw file locally only].
Purpose: inform segment structure and buying-context evidence for Audience Panel Builder.
Start with Response 1 (intake & column classification confirmation) before reading or processing any private rows.
```

### Copy-paste handoff prompt (Step 2 — Feed Approved Handoff to Panel Builder)

```text
Use audience-panel-builder with the approved Audience Data Lab handoff at [path/to/audience-first-party-evidence.json] (or authorized-audience-handoff).
Combine it with public structural and social/community research to build a reusable panel for [target audience].
Present the research plan first and pause for approval.
```

### What you get

- A local privacy audit (`private-data-audit.json`), human-readable `data-methodology-report.html`, and an approval-bound aggregate JSON handoff that Panel Builder ingests safely without ever seeing individual customer rows.

---

## 7. Scale to 100 Panelists & Run What-If / Public Ripple Checks Without Wasting Quota

- **Skills:** `content-simulator` (or `ask-the-panel` / `crisis-simulator`)
- **Strategy:** Two-pass workflow—iterate cheap at `pulse`/`quick`, then spend `large` (100) only on your final contender(s).

### Pass 1 — Fast Draft Tightening (`pulse` or `quick`)

```text
Use content-simulator on the social_and_pr channel with the quick preset (18 panelists).
Audience: [path/to/saved-audience-panel.json].
Run a Single-Asset Diagnostic (N=1) on this LinkedIn launch post: "[paste draft]"
Give me the top 3 revision priorities before we scale up.
```

### Pass 2 — High-Resolution Validation (`large` 100 + What-If + Round-2 Public Ripple)

```text
Now run content-simulator on the revised LinkedIn post using the large preset (100 panelists) against the same saved panel.
Enable:
1. Round-2 Public Ripple (test whether supportive reactions hold up after the sharpest critical comments circulate).
2. A What-If scenario where a major competitor announced a free tier 48 hours earlier.
Show me the exact Round-1 and estimated Round-2 call counts before dispatching.
```

### What you get

- You fix obvious copy flaws at 18 calls instead of 200+, then get high-resolution segment splits, Round-1 → Round-2 ripple transition matrices, and What-If resilience deltas at 100-panelist scale—all rendered in one offline HTML readout.

## 8. Run a Moderated Focus Group

- **Decision** — Find out which objections change once peers can respond to each other.
- **Inputs** — A saved audience panel, the exact stimulus, and 2–5 guide topics. Build the panel first if no saved one matches.

```text
Run a four-person moderated focus group for the fictional HarborOps
shift-handoff pilot. Load the saved shift-leads panel or build it first.
Use the attached notice verbatim. Ask who owns late items and where crews
would check the board during a busy shift. Collect
a blind Round 0, run two rounds per topic at most, and deliver the offline
debrief, transcript, and private reactions. Use focus-group-moderator.
```

Choose an `ask-the-panel` blind roundtable when you want each persona's
independent first reaction. Choose its manual 1-on-1 when you want to
ask every follow-up yourself. For a moderator-led 1-on-1 using a guide,
select `moderated_interview` in `focus-group-moderator`. Use
[Playbook G](../../soundingroom-mode/playbooks/moderated-focus-group.md) to
track approval, baseline sealing, and the verified readout.
