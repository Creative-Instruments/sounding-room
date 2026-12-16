# Real-World Outcome Data Prep

**SoundingRoom · Creative Instruments**

Check whether your synthetic panel's ad rankings hold up in the real world — cleanly and without hindsight bias. Before launch, Real-World Outcome Data Prep locks your Ad Testing Lab prediction and campaign plan. After the campaign finishes, it imports the original aggregate platform results export and packages everything for separate Real-World Outcome Validation.

## Example prompts

- **Before launch (preregister):** *"Lock our Ad Testing Lab shortlist, audience panel, success metric, and launch dates in Real-World Outcome Data Prep before we push these 4 ads live on LinkedIn."*
- **After campaign (import results):** *"Import this original LinkedIn Ads aggregate export against our locked pre-launch study plan and check whether the package is ready for Real-World Outcome Validation."*

## How the two-stage handoff works

1. **Before launch:** Records the panel's predicted ranking, exact creatives, audience panel, primary success metric, campaign dates, and comparison rules so nobody can move the goalposts after results arrive.
2. **After the campaign:** Imports the ad platform's original aggregate results file (totals by ad — never person-level rows), verifies creative alignment and timing integrity, and locks immutable copies of every accepted source file.

Data Prep stops before judging whether the panel was right. A separate **Real-World Outcome Validation** step runs the synthetic-versus-real comparison.

## Use it when

- Ads tested in [Ad Testing Lab](../audience-ad-testing-lab/README.md) will run in a live campaign and you want an honest test of the panel's ranking.
- You want to import original aggregate results from a supported social, search, or programmatic ad platform.
- You want a verified, audit-ready package for Real-World Outcome Validation (or downstream Experimental Real-World Panel Calibration).

## Do not use it for

- CRM, analytics, revenue, retention, or person-level data (use [Audience Data Lab](../audience-data-lab/README.md)).
- Scoring whether a panel was right, ranking ads by campaign performance, or editing audience profiles directly.

## Inputs & outputs

- **Inputs:** Before launch — saved Ad Testing Lab results and campaign plan. After launch — those locked files plus the original aggregate results export from your ad platform.
- **Outputs:**
  - Reviewable summary of the pre-launch prediction and campaign plan.
  - Locked, versioned copies of every accepted source file on each import.
  - Completeness and creative-matching verification reports.
  - Clear readiness status (ready for validation, missing details, post-hoc summary-only if results were viewed before preregistration, or failed integrity/privacy/platform checks).

## Reference

- [Prepare and validate with real results](../../docs/guides/validate-with-real-results.md)
- [Calibration and real-world validation](../../docs/concepts/calibration-and-real-world-validation.md)
- [Privacy and data boundaries](../../docs/reference/privacy-and-data-boundaries.md)
- [Outputs and files](../../docs/reference/outputs-and-files.md)
- [Skill instructions](SKILL.md)

## Next step

When Data Prep marks the bundle ready, hand the package to **Real-World Outcome Validation** to compare the saved prediction against live campaign results.
