# Ad Testing Lab

**SoundingRoom · Creative Instruments**

Screen **2–100 finished ads** against a saved audience panel or a quick provisional audience to decide which creatives deserve live media spend. Ad Testing Lab collects context-isolated AI reactions, filters malformed responses, re-scores ads across bootstrap resamples to test shortlist stability, and renders an offline executive HTML dashboard with verbatim AI responses and post-approval visual attention heatmaps.

![Ad Testing Lab Overview dashboard](../../docs/screenshots/dashboard-summary.png)

## Example prompts

- **Small creative set (2–6 ads):** *"Test these 4 finished LinkedIn ads against our saved Operations Leaders panel, show me the shortlist and verbatim reactions, and generate attention heatmaps after I approve the shortlist."*
- **Large library screening (7–100 ads):** *"Run a partial-exposure MaxDiff screen on these 24 finished display ads using a provisional audience of mid-market IT directors to narrow down the top 4 finalists."*

## Post-approval attention heatmaps for imagery

After you approve the shortlist, Ad Testing Lab automatically creates or imports a predicted-attention heatmap for every tested image, carousel card, thumbnail, keyframe, or supplied video frame (using external image analysis such as the [SUM research model](https://openaccess.thecvf.com/content/WACV2025/html/Hosseini_SUM_Saliency_Unification_through_Mamba_for_Visual_Attention_Modeling_WACV_2025_paper.html)).

![Ad Testing Lab Attention heatmap comparing original creative and predicted visual attention](../../docs/screenshots/dashboard-visual-evidence.png)

- You record the intended visual focus **before** the heatmap is revealed; the dashboard compares each original ad beside its heatmap (warmer areas indicate higher predicted visual attention) and flags distracting hotspots or missed focus elements.
- Heatmaps cannot alter rankings or shortlists. They are not eye tracking and do not predict clicks, conversions, revenue, or lift. Copy-only tests omit heatmaps.

## Use it when

- You have **2–100 finished ads** (static images, carousels, video representations, or copy-only) and want to pick which ones to test in market.
- You want complete exposure (2–6 ads) or balanced partial-exposure MaxDiff (7–100 ads) with bootstrap stability checks.
- You want post-approval visual attention evidence alongside structured verbatim feedback.

## Do not use it for

- Testing unfinished rough concepts, emails, pitches, or pricing pages (use [Content Simulator](../content-simulator/README.md) or [Ask the Panel](../ask-the-panel/README.md)).
- Generating net-new ads, buying media, or predicting live CTR, conversion, pipeline, revenue, or lift.
- Reading raw CRM or customer rows (route those through [Audience Data Lab](../audience-data-lab/README.md)).

## Inputs & outputs

- **Inputs:** Exact finished creatives, campaign context, a saved panel or provisional audience description, decision & success metric, and inspectable imagery where applicable. (Strategy notes and landing-page fragments are never silently turned into an ad roster.)
- **Outputs:** Frozen run plan & audience lock, validated synthetic feedback & attempt lineage (`raw-provider-returns.jsonl`, `rejected-attempts.jsonl`), deterministic screening/boundary/finalist records, post-approval attention evidence, and a self-contained offline HTML dashboard with CSV/JSON exports.

Synthetic executions are not people. The dashboard reports grounded profiles, synthetic executions, accepted feedback records, and model calls separately.

## Reference

- [Plain-language guide for marketers](../../docs/guides/marketer-guide.md)
- [Test ads](../../docs/guides/test-ads.md)
- [Test without audience research](../../docs/guides/build-an-audience-without-research.md)
- [Methods and capacity](../../docs/reference/methods-and-capacity.md)
- [Synthetic evidence and validity](../../docs/concepts/synthetic-evidence-and-validity.md)
- [Outputs and files](../../docs/reference/outputs-and-files.md)
- [Skill instructions](SKILL.md)

## Next step

Take your shortlist into a live campaign, then lock the prediction before launch with [Real-World Outcome Data Prep](../real-world-outcome-data-prep/README.md) ([guide](../../docs/guides/validate-with-real-results.md)).
