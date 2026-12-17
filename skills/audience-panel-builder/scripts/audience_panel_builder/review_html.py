"""Dashboard-native HTML projection for an audience panel review."""

from __future__ import annotations

from html import escape
from typing import Any, Mapping

import sys
from pathlib import Path

from .common import require_url


def _h(value: Any) -> str:
    return escape(str(value), quote=True)


def _items(values: Any, empty: str) -> str:
    if not isinstance(values, list) or not values:
        return f'<li class="empty">{_h(empty)}</li>'
    return "".join(f"<li>{_h(value)}</li>" for value in values)


def _chips(values: Any, empty: str = "None documented") -> str:
    if not isinstance(values, list) or not values:
        return f'<span class="chip muted-chip">{_h(empty)}</span>'
    return "".join(f'<span class="chip">{_h(value)}</span>' for value in values)


def render_dashboard_panel_review_html(
    *,
    brief: Mapping[str, Any],
    panel: Mapping[str, Any],
    counts: Mapping[str, int | None],
    specificity: Mapping[str, Any],
    full_record_html: str,
    source_links: Mapping[str, str] | None = None,
) -> str:
    """Render the dashboard visual system around the complete record."""
    # The calibration sandbox imports panel contracts without presentation assets.
    skills = str(Path(__file__).resolve().parents[3])
    if skills not in sys.path:
        sys.path.insert(0, skills)
    import soundingroom_chrome as soundingroom

    research = panel["persona_research"]
    provisional = research["status"] == "provisional_no_research"
    coverage_width = {"strong": 100, "moderate": 72, "thin": 42, "empty": 0}
    coverage_labels = {
        "pain_points_challenges": "Pain Points & Challenges",
        "motivations_goals": "Motivations & Goals",
        "fears_objections": "Fears & Objections",
    }
    coverage_rows = "".join(
        f'<div class="coverage-row coverage-{_h(value)}"><div class="coverage-label"><span>{_h(coverage_labels.get(key, key.replace("_", " ").title()))}</span><strong>{_h(value)}</strong></div><div class="coverage-track"><span style="width:{coverage_width.get(str(value), 0)}%"></span></div></div>'
        for key, value in research["coverage"].items()
    )

    gaps = research["evidence_gaps"]
    gap_cards = (
        "".join(
            f'<article class="gap-card"><h3>{_h(gap["gap"])}</h3><p><strong>Impact</strong> · {_h(gap["impact_on_panel"])}</p><p><strong>Mitigation</strong> · {_h(gap["mitigation"])}</p></article>'
            for gap in gaps
        )
        if gaps
        else '<article class="gap-card"><h3>No documented evidence gaps</h3><p>The brief records no additional gap statements.</p></article>'
    )

    segment_overview = "".join(
        f'''<li><a href="#segment-{_h(segment["segment_id"])}">{_h(segment["name"])}</a>
          <span>{segment["study_weight"]:.0%} planning weight</span></li>'''
        for segment in panel["segments"]
    )
    segment_cards = "".join(
        f'''<article class="segment-card" id="segment-{_h(segment["segment_id"])}">
          <h3>{_h(segment["name"])}</h3><p>{_h(segment["description"])}</p>
          <div class="mini-grid">
            <div><h4>Primary needs</h4><ul>{_items(segment["primary_needs"], "Unknown")}</ul></div>
            <div><h4>Primary objections</h4><ul>{_items(segment["primary_objections"], "Unknown")}</ul></div>
            <div><h4>Creative implications</h4><ul>{_items(segment["creative_implications"], "Unknown")}</ul></div>
          </div>
          <div class="card-meta"><span>{_h(str(segment["origin"]).replace("_", " ").capitalize())}</span><span>{segment["study_weight"]:.0%} planning weight</span></div>
        </article>'''
        for segment in panel["segments"]
    )

    archetypes = {
        item["persona_archetype_id"]: item
        for item in panel["persona_archetypes"]
    }
    specificity_by_id = {
        row["persona_archetype_id"]: row for row in specificity["profiles"]
    }
    segment_names = {segment["segment_id"]: segment["name"] for segment in panel["segments"]}
    source_labels = {source["evidence_id"]: source["source_label"] for source in brief["evidence_sources"]}
    profile_cards: list[str] = []
    for profile in panel["grounded_context_profiles"]:
        archetype = archetypes[profile["persona_archetype_id"]]
        snapshot = profile["profile_snapshot"]
        triggers = snapshot.get("triggers", archetype.get("triggers")) or []
        objections = snapshot.get("objections") or snapshot["anxieties"]
        highlights = "".join(
            f'<div><dt>{label}</dt><dd>{_h(values[0] if values else "Unknown")}</dd></div>'
            for label, values in (
                ("Core goal", snapshot["motivations"]),
                ("Main objection", objections),
                ("Buying trigger", triggers),
            )
        )
        audit_row = specificity_by_id.get(profile["persona_archetype_id"], {})
        exception = audit_row.get("exception")
        exception_html = (
            f'<div class="exception"><strong>Evidence-specificity exception</strong><p>{_h(exception)}</p></div>'
            if exception
            else ""
        )
        provenance = "".join(
            f'<div class="provenance-row"><span>{_h(row["attribute"])}</span><span>{_h(row["value"])}</span><code>{_h(row["status"])}</code></div>'
            for row in profile["context_attribute_provenance"]
        )
        citations = " · ".join(
            f'<a href="#source-{_h(evidence_id)}">{_h(source_labels[evidence_id])}</a>'
            for evidence_id in archetype["evidence_ids"]
            if evidence_id in source_labels
        )
        source_summary = f'<p><strong>Sources</strong> · {citations}</p>' if citations else ""
        profile_cards.append(
            f'''<article class="profile-card">
              <header>
                <span class="profile-segment">{_h(segment_names[profile["segment_id"]])}</span>
                <h3>{_h(archetype["display_name"])}</h3>
                <p class="profile-role">{_h(snapshot["role_context"])}</p>
              </header>
              <dl class="profile-highlights">{highlights}</dl>
              {exception_html}
              <details><summary>Evidence and buying context</summary>
                {source_summary}
                <p><strong>Evidence strength</strong> · {_h(archetype["evidence_strength"])}</p>
                <p><strong>Buying situation</strong> · {_h(snapshot["decision_context"])}</p>
                <div class="profile-columns">
                  <div><h4>Motivations</h4><ul>{_items(snapshot["motivations"], "Unknown")}</ul></div>
                  <div><h4>Triggers</h4><ul>{_items(triggers, "Unknown")}</ul></div>
                  <div><h4>Objections</h4><ul>{_items(objections, "Unknown")}</ul></div>
                  <div><h4>Proof needs</h4><ul>{_items(snapshot["proof_needs"], "Unknown")}</ul></div>
                </div>
                <div class="inference"><strong>Inference boundary</strong><p>{_h(archetype["inference_boundary"])}</p></div>
                <div class="attributes"><h4>Attribute provenance</h4>{provenance}</div>
              </details>
            </article>'''
        )

    source_cards: list[str] = []
    for index, source in enumerate(brief["evidence_sources"]):
        raw_url = source["source_url"] or (source_links or {}).get(
            source["evidence_id"]
        )
        url = (
            require_url(raw_url, f"brief.evidence_sources[{index}].source_url")
            if raw_url not in (None, "")
            else None
        )
        source_heading = (
            f'<a href="{_h(url)}" target="_blank" rel="noreferrer">{_h(source["source_label"])}</a>'
            if url
            else f'{_h(source["source_label"])} <span class="missing-link">Link not recorded</span>'
        )
        source_url = (
            f'<a class="source-url" href="{_h(url)}" target="_blank" rel="noreferrer">{_h(url)}</a>'
            if url
            else '<span class="source-url missing-link">No direct URL recorded in the approved brief.</span>'
        )
        source_cards.append(
            f'''<article class="source-card" id="source-{_h(source["evidence_id"])}">
              <div class="source-top"><span class="source-type">{_h(str(source["type"]).replace("_", " "))}</span><span class="confidence confidence-{_h(source["confidence"])}">{_h(source["confidence"])} confidence</span></div>
              <h3>{source_heading}</h3>
              <div class="source-meta"><code>{_h(source["evidence_id"])}</code><span>{_h(source["date"])}</span><span>{_h(str(source["collection_method"]).replace("_", " "))}</span></div>
              <p class="source-limit"><strong>Limits</strong> · {_h(source["limits"])}</p>
              <div class="source-group"><strong>Usable for</strong><div class="chips">{_chips(source["usable_for"])}</div></div>
              <div class="source-group"><strong>Permitted uses</strong><div class="chips">{_chips(source["permitted_uses"])}</div></div>
              {source_url}
            </article>'''
        )
    source_directory = (
        "".join(source_cards)
        if source_cards
        else '<div class="empty-state"><strong>No research sources</strong><p>This provisional panel has no evidence records or source links.</p></div>'
    )

    status_label = (
        "Provisional · no research"
        if provisional
        else "Research approved"
    )
    sources = len(brief["evidence_sources"])
    findings = len(brief["findings"])
    hero_copy = (
        "No research sources or findings support these planning profiles. Unknown fields remain visibly unknown."
        if provisional
        else "Use the panel to stress-test creative hypotheses within its recorded boundaries."
    )
    planning_note = (
        "Profile allocations are provisional planning inputs, not evidence-backed prevalence."
        if provisional
        else "Weights show how the panel is allocated for a test. Population estimates require separate evidence."
    )
    source_count_label = "Research source" if sources == 1 else "Research sources"
    finding_count_label = "Finding" if findings == 1 else "Findings"
    coverage_copy = (
        "No research was supplied; all seven decision areas remain explicitly empty."
        if provisional
        else "What the approved research could support across seven decision areas."
    )
    segment_label = "Segment" if counts["audience_groups"] == 1 else "Segments"
    profile_label = "Planning profile" if provisional else "Grounded profile"
    if counts["reusable_profiles"] != 1:
        profile_label += "s"
    joiner = " and " if provisional else " · "
    count_summary = (
        f'{counts["audience_groups"]} {segment_label.lower()}{joiner}'
        f'{counts["reusable_profiles"]} {profile_label.lower()} · '
        f'{sources} {source_count_label.lower()} · {findings} {finding_count_label.lower()}'
    )
    body_class = "provisional" if provisional else "approved-research"

    scope = panel["audience_scope"]
    calibration = (
        "Calibration evidence is recorded. Its scope is listed in the appendix."
        if panel["calibration_history"]
        else "Human alignment and outcome prediction remain untested."
    )
    findings_cards = "".join(
        f'<article class="source-card" id="{_h(item["finding_id"])}">'
        f'<h3>{_h(item["category"].replace("_", " ").capitalize())}</h3>'
        f'<p>{_h(item["statement"])}</p><p class="source-meta">{_h(item["finding_id"])} · '
        f'{_h(item["confidence"])} confidence</p></article>'
        for item in brief["findings"]
    )
    scope_card = (
        f'<dl class="scope-list"><div><dt>Geography</dt><dd>{_h(scope["geography"])}</dd></div>'
        f'<div><dt>Buying context</dt><dd>{_h(scope["buying_context"])}</dd></div>'
        f'<div><dt>Exclusions</dt><dd>{_h(", ".join(scope["exclusions"]) or "None documented")}</dd></div></dl>'
    )

    css = """
:root { --ip-blue:#4A63F5; --ip-mint:#CCFBF1; --ip-mint-dark:#0a544d; --body:17px }
.shell { width:var(--frame); margin:auto; font:17px/1.62 var(--sans); font-variant-numeric:tabular-nums }
.shell :is(h1,h2,h3,h4,p,ul) { margin:0 }
.shell :is(h4,strong) { font-weight:700 }
.shell h3 { font-family:var(--display); font-size:var(--subhead); line-height:1.2; font-weight:400; margin-bottom:12px }
.shell p + p, .full-record :is(p,ul) { margin-top:8px }
.shell ul { padding-left:20px }
.shell li + li { margin-top:4px }
.shell a { color:var(--sage); text-underline-offset:4px }
.shell a:focus-visible { outline-color:var(--ip-blue) }
.page-head,.section-title,.record-intro { display:flex; align-items:end; justify-content:space-between; gap:32px; margin-bottom:20px }
.page-head { display:block; padding-top:32px; margin-bottom:24px }
.shell .page-head h1 { font-size:clamp(2rem,4vw,var(--title)); margin:8px 0 }
.page-head .page-context { max-width:75ch }
.page-context,.section-title p,.record-intro p { color:var(--slate); max-width:52ch; flex:0 1 42% }
.evidence-layout,.boundary-grid,.profile-columns,.mini-grid,.gap-grid,.profile-stack,.segment-overview { display:grid; gap:20px }
.evidence-layout { grid-template-columns:1fr 1fr }
.boundary-grid { grid-template-columns:1fr 1fr }
.gap-grid { grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr)) }
.shell :is(.panel-intro,.coverage-card,.gap-card,.segment-card,.profile-card,.boundary,.source-card,.record-card,.empty-state) { padding:24px }
.panel-intro { display:flex; flex-direction:column; align-items:start; gap:16px }
.shell .panel-counts { padding-block:12px; border-block:1px solid var(--line-strong); font-weight:600 }
.panel-roster,.segment-summary { margin-block:24px }
.panel-roster h2,.segment-summary h2 { margin-block-end:12px }
.shell .segment-overview { grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr)); gap:0; padding:0; list-style:none; border-block:1px solid var(--line) }
.segment-overview li { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:baseline; gap:4px 12px; margin:0; padding:12px }
.segment-overview li + li { margin:0; border-inline-start:1px solid var(--line) }
.segment-overview a { font-weight:600 }
.segment-overview span,.profile-role,.profile-card summary { color:var(--slate); font-size:var(--small) }
.profile-stack { grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr)); row-gap:48px; align-items:start }
.shell .profile-card { padding:16px 20px; border-block-start:2px solid var(--ink) }
.shell .profile-card h3 { font-size:1.75rem; margin:4px 0 }
.profile-segment { display:inline-block; color:var(--ip-mint-dark); background:var(--ip-mint); padding:4px 8px; font-size:var(--small); font-weight:600 }
.profile-highlights { display:grid; gap:8px; margin:12px 0; font-size:.9375rem; line-height:1.4 }
.profile-highlights div { display:grid; grid-template-columns:7rem minmax(0,1fr); gap:4px 8px }
.profile-highlights dt { font-weight:600 }
.profile-highlights dd { margin:0 }
.planning-note,.coverage-card p,.source-meta,.card-meta,.source-url,.missing-link,.record-count,.empty { font-size:var(--small); color:var(--slate) }
.coverage-card h2 { font-size:var(--subhead); margin-bottom:8px }
.coverage-row { margin-top:12px }
.coverage-label,.card-meta,.source-top,.source-meta,.chips { display:flex; justify-content:space-between; align-items:baseline; gap:8px 16px; flex-wrap:wrap }
.coverage-label { font-size:var(--small) }
.coverage-label strong { color:var(--ip-mint-dark) }
.coverage-track { height:4px; background:var(--surface-muted); margin-top:4px }
.coverage-track span { display:block; height:100%; background:var(--sage) }
.coverage-thin .coverage-track span { background:#a96813 }
.coverage-thin .coverage-label strong { color:#794907 }
.coverage-empty .coverage-track { background:#e2e3e7 }
.coverage-empty .coverage-label strong { color:var(--slate) }
.scope-list { display:grid;gap:10px;margin:0 }
.scope-list dt { font-weight:700 }
.scope-list dd { margin:0 }
.technical-appendix { padding:16px;border:1px solid var(--line) }
.technical-appendix .record-card code { overflow-wrap:break-word }
.full-record th { min-width:7rem }
.section { margin:48px 0 }
.section > h2 { margin-bottom:16px }
.shell :is(.source-grid,.segment-grid) > article { border:0; border-radius:0; border-block-start:1px solid var(--line); padding-inline:0; background:transparent }
.mini-grid,.profile-columns { grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr)); margin-top:16px; padding-block:16px; border-block:1px solid var(--line) }
.segment-card { container-type:inline-size }
@container (max-width:720px) { .mini-grid { grid-template-columns:1fr } }
.card-meta,.inference,.exception,.source-group,.source-url,.attributes { margin-top:16px }
.status,.source-type,.confidence,.chip { display:inline-block; background:var(--surface-muted); color:var(--slate); padding:4px 8px; border-radius:4px; font:600 var(--small)/1.4 var(--sans) }
.status,.confidence-high { background:var(--ip-mint); color:var(--ip-mint-dark) }
.confidence-medium { background:#fff1cc; color:#71470b }
.provisional .status { background:#fff1cc; color:#71470b }
.profile-card details,.provenance-row { padding-top:8px; border-top:1px solid var(--line) }
summary { cursor:pointer; font-weight:600 }
.provenance-row { display:grid; grid-template-columns:1fr 2fr 1fr; gap:16px; margin-top:12px; font-size:var(--small) }
.allowed h3 { color:var(--ip-mint-dark) }
.excluded h3 { color:var(--crimson) }
.source-top,.source-meta { margin-bottom:12px }
.source-meta,.chips { justify-content:start }
.chips { gap:8px; margin-top:8px }
.source-url { display:block }
code { font:var(--small)/1.5 var(--mono) }
.record-count { margin-top:8px; display:block }
.full-record h1 { display:none }
.full-record h2 { margin:32px 0 16px; padding-top:20px; border-top:1px solid var(--line) }
.full-record h3 { margin:24px 0 8px }
.full-record h4 { margin:16px 0 8px }
.full-record :is(p,li) { max-width:92ch }
.full-record aside { margin:16px 0; color:var(--slate) }
.table-wrap { overflow:auto; margin:16px 0 24px }
table { width:100%; min-width:760px; border-collapse:collapse }
th,td { padding:12px; text-align:left; vertical-align:top; border-bottom:1px solid var(--line); font-size:var(--small) }
@media(max-width:900px) {
  .evidence-layout,.boundary-grid,.profile-columns,.provenance-row { grid-template-columns:1fr }
  .page-head,.section-title,.record-intro { flex-direction:column; align-items:start; gap:12px }
  .page-head { padding-top:24px }
  .section { margin:32px 0 }
  .shell :is(.panel-intro,.coverage-card,.gap-card,.segment-card,.profile-card,.boundary,.source-card,.record-card,.empty-state) { padding:16px }
}
@media(max-width:600px) {
  .profile-stack { row-gap:16px }
  .shell .segment-overview { grid-template-columns:1fr }
  .segment-overview li + li { border-inline-start:0; border-block-start:1px solid var(--line) }
}
@media print {
  .shell { font-size:10pt }
  table { min-width:0; table-layout:fixed }
  th,td { font-size:8pt; padding:4px }
  .evidence-layout,.boundary-grid,.profile-stack { grid-template-columns:1fr }
  .coverage-card,.gap-card,.source-card,.profile-card,.boundary { break-inside:avoid }
  .profile-card details::details-content { content-visibility:visible }
}
"""

    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'"><title>{_h(panel["panel_name"])} panel review</title><style>{soundingroom.stylesheet()}{css}</style></head>
<body class="{body_class}">{soundingroom.masthead("02", "Audience Panel Builder")}<div class="shell">
<main>
  <header class="page-head"><span class="status">{_h(status_label)}</span><h1>{_h(panel["panel_name"])}</h1><p class="page-context">Synthetic (AI) audience panel · {_h(scope["category"])} · v{_h(panel["version"])}</p></header>
  <p class="panel-counts">{count_summary}</p>
  <section class="segment-summary"><h2>Audience segments</h2><ul class="segment-overview">{segment_overview}</ul></section>
  <section class="panel-roster"><h2>{"Planning profiles" if provisional else "Persona profiles"}</h2><div class="profile-stack">{"".join(profile_cards)}</div></section>
  <section class="section evidence-layout"><div class="panel-intro"><h2>Who this panel represents</h2><p>{_h(scope["audience"])}</p><p>{_h(hero_copy)}</p>{scope_card}<p class="planning-note"><strong>Calibration</strong> · {_h(calibration)}</p><p class="planning-note">{_h(planning_note)}</p></div><div class="coverage-card"><h2>Evidence coverage</h2><p>{_h(coverage_copy)}</p>{coverage_rows}</div></section>
  {f'<section class="section"><h2>Research findings</h2><div class="source-grid">{findings_cards}</div></section>' if findings_cards else ""}
  <section class="section"><div class="section-title"><div><h2>What the research could not establish</h2></div><p>Gaps remain visible so a plausible profile is never mistaken for observed prevalence or predicted response.</p></div><div class="gap-grid">{gap_cards}</div></section>
  <section class="section"><div class="section-title"><div><h2>The segments</h2></div><p>Each segment records why it exists, what it needs, what it resists, and what that means for creative.</p></div><div class="segment-grid">{segment_cards}</div></section>
  <section class="section"><div class="section-title"><div><h2>What this panel may and may not support</h2></div></div><div class="boundary-grid"><div class="boundary allowed"><h3>Allowed uses</h3><ul>{_items(panel["governance"]["allowed_uses"], "No allowed uses recorded")}</ul></div><div class="boundary excluded"><h3>Excluded uses</h3><ul>{_items(panel["governance"]["excluded_uses"], "No excluded uses recorded")}</ul></div></div></section>
  <section class="section" id="research-sources"><div class="section-title"><div><h2>Research sources</h2><span class="record-count">{sources} {"record" if sources == 1 else "records"}</span></div><p>Every approved source appears here with a direct link, evidence ID, permitted uses, and its documented limits.</p></div><div class="source-grid">{source_directory}</div></section>
  <details class="section technical-appendix"><summary>Technical Appendix · Full panel record</summary><div class="record-card full-record">{full_record_html}</div></details>
</main></div></body></html>'''
