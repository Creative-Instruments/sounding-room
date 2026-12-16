# Audience Panel Builder

**SoundingRoom · Creative Instruments**

Research and save a reusable, evidence-backed audience panel you can run across **Ask the Panel**, **Content Simulator**, **Crisis Simulator**, and **Ad Testing Lab**. Every saved profile traces back to verified sources, explicitly surfaces evidence gaps, and packages into an immutable ZIP you can reuse across studies.

![Audience Panel Builder review showing evidence coverage and research boundaries](../../docs/screenshots/audience-panel-segments.png)

## Example prompts

- **Build from public research + live social listening:** *"Research and build a reusable panel of mid-market Operations Leaders evaluating workflow software. Pull public benchmark data plus live Reddit/community objections via Apify MCP or Last30Days if connected."*
- **Build with approved private evidence:** *"Build a buyer panel using this approved aggregate handoff from Audience Data Lab alongside published industry surveys."*

## Where the research comes from

Depending on your audience, Audience Panel Builder draws on:

- **Census & labor data:** U.S. Census and Bureau of Labor Statistics data for roles, industries, employer types, company sizes, and geographies.
- **Surveys & industry research:** Published surveys and professional research supporting priorities, needs, and buying criteria.
- **Public communities & social listening:** Forums, product reviews, optional live **Apify MCP** and **Last30Days** integrations, licensed social-listening outputs, and authorized exports for authentic language, objections, and proof expectations.
- **Approved private summaries:** Aggregate evidence from [Audience Data Lab](../audience-data-lab/README.md) (CRM, win/loss, interviews, support themes — stripped of individual customer details).
- **Historical aggregate campaign results:** Background context only, never proof that a new creative will perform.

Every panel report cites the exact sources used (with links, dates, methods, and limitations) and lists unsupported assumptions separately so thin evidence is never disguised as settled fact.

## Optional voicebanks and consumer weighting

Use a permissioned interview, call note, or survey verbatim to add authentic
language and evidence-backed decision tensions to a persona. The local
transcript tool scrubs common identifiers and produces excerpts for review.
Attach curated fields in a separate file bound to the saved panel.

For a broad US consumer comparison, the local raking tool can weight a
synthetic candidate pool against supplied Census or ACS targets. A locally
available Nemotron-Personas-USA Parquet file is an optional source of synthetic
seeds. See [the companion tools guide](references/voicebank-and-consumer-raking.md).

## Use it when

- You want grounded segments and buyer profiles backed by verifiable research.
- You want one immutable audience package reusable across messaging sprints, pitch simulations, crisis rehearsals, and ad tests.
- You have approved aggregate evidence from Audience Data Lab.
- You want to refresh, audit, or evaluate a narrow behavior update to an existing saved panel.

## Do not use it for

- Processing raw CRM or customer rows (route those through [Audience Data Lab](../audience-data-lab/README.md) first).
- Modifying a panel from a single study, descriptive feedback, late creative annotations, or synthetic sandbox evidence.

## Improve an existing panel from real results

Use Experimental Real-World Panel Calibration when an existing saved panel has repeatedly ranked ads differently from eligible real campaign outcomes. You select the saved panel and provide or identify the aggregate campaign-result exports. The surrounding workflow routes any new exports through Real-World Outcome Data Prep and Outcome Validation before Audience Panel Builder receives them. The system handles the rest of the evidence workflow:

1. Resolves authenticated validation results and checks for the same narrow miss across at least two independent studies of the exact panel version.
2. Checks whether delivery, tracking, targeting, timing, offer, landing page, or attribution better explains the mismatch, asking a targeted factual question only when evidence cannot rule out one of those causes.
3. If one supported persona-behavior explanation remains, creates a complete versioned panel candidate with an exact before-and-after diff without modifying or registering over the original panel.
4. Freezes a fresh validation plan and pauses until you provide aggregate results from a fresh held-out campaign (diagnostic studies are never reused for validation).
5. If fresh results support the candidate and every gate passes, presents the exact change and package for human approval before registering a new version.

The user does not assemble validation packages, registries, JSON contracts, hashes, internal identifiers, authority files, candidate folders, or registration proposals. Those are system-managed records.

## Inputs & outputs

- **Inputs:** Audience scope, decision context, category, geography, buying context, exclusions, research direction, and optional approved aggregate evidence (or aggregate campaign exports for calibration).
- **Outputs:** Human-readable HTML panel review, research report & source inventory, canonical saved-audience JSON, construction audit & approval bindings, and an immutable reusable panel package ZIP.

Grounded profiles are evidence snapshots. Synthetic reactions produced from them are model-generated, not responses from recruited people.

## Reference

- [Plain-language guide for marketers](../../docs/guides/marketer-guide.md)
- [Build a reusable audience panel](../../docs/guides/build-an-audience-panel.md)
- [Research and grounding](../../docs/concepts/research-and-grounding.md)
- [Profiles, replicates, and people](../../docs/concepts/profiles-replicates-and-people.md)
- [Calibration and real-world validation](../../docs/concepts/calibration-and-real-world-validation.md)
- [Outputs and files](../../docs/reference/outputs-and-files.md)
- [Skill instructions](SKILL.md)

## Next step

Pass your approved panel ZIP directly into [Ask the Panel](../ask-the-panel/README.md), [Content Simulator](../content-simulator/README.md), [Crisis Simulator](../crisis-simulator/README.md), or [Ad Testing Lab](../audience-ad-testing-lab/README.md).
