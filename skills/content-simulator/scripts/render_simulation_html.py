#!/usr/bin/env python3
"""Self-contained, client-ready HTML readout renderer for SoundingRoom Content Simulator.

Zero external network fetches. Strict HTML escaping on all dynamic strings.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime
import csv
import hashlib
import html
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping, Sequence


_SKILLS = str(Path(__file__).resolve().parents[2])
if _SKILLS not in sys.path:
    sys.path.insert(0, _SKILLS)
import soundingroom_chrome as soundingroom  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from content_simulator_lib import (  # noqa: E402
    JOBS_SCHEMA_VERSION,
    MAX_ASSET_EMBED_BYTES,
    PLAN_SCHEMA_VERSION,
    PROFILE_REACTION_FIELDS,
    REACTION_QUALITY_MESSAGES,
    RESULTS_SCHEMA_VERSION,
    SIMULATED_REMINDER,
    SimulationError,
    image_media_type,
    parse_jsonl,
    read_document,
    read_json,
    read_saliency_png,
    sha256_bytes,
    read_text,
)

POLARITY_COLORS: dict[str, str] = {
    "primary_goal": "#125f53", "positive": "#5b9d8d",
    "neutral": "#ada99e", "negative": "#ac3544",
}

POLARITY_SHADES: dict[str, tuple[str, ...]] = {
    "primary_goal": ("#125f53", "#167869", "#35867d"),
    "positive": ("#5b9d8d", "#76b2a3", "#97c7b6"),
    "neutral": ("#ada99e", "#d1cbbf"),
    "negative": ("#cd7370", "#ac3544", "#862238"),
}


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


_NUMERIC_KEYS = frozenset({
    "n", "count", "mean", "pct", "share", "panel_size", "grounded_profile_count",
    "primary_goal_pct", "negative_pct", "positive_pct", "neutral_pct",
    "overall_dimension_mean", "winner_primary_goal_pct", "winner_delta_pts",
    "accepted_round1_records", "rejected_round1_records",
})


def _require_number(value: Any, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SimulationError(f"{label} must be a number.")


def _require_report_numbers(value: Any, label: str = "report") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if key in _NUMERIC_KEYS and item is not None:
                _require_number(item, f"{label}.{key}")
            if key in {"counts", "score_counts", "shares"} and isinstance(item, Mapping):
                for nested_key, nested in item.items():
                    if nested is not None:
                        _require_number(nested, f"{label}.{key}.{nested_key}")
            _require_report_numbers(item, f"{label}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _require_report_numbers(item, f"{label}[{index}]")


def _hashed_script_policy(html_doc: str) -> str:
    scripts = re.findall(r"<script>(.*?)</script>", html_doc, flags=re.S)
    if len(scripts) != 1:
        raise SimulationError("Readout must contain exactly one executable script.")
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode("utf-8")).digest()).decode("ascii")
    return html_doc.replace("script-src 'unsafe-inline'", f"script-src 'sha256-{digest}'", 1)


def _safe_json_for_script(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _fmt_delta(delta: float, suffix: str = " pts") -> str:
    if delta > 0:
        return f"+{delta:.1f}{suffix}"
    if delta < 0:
        return f"{delta:.1f}{suffix}"
    return f"0.0{suffix}"


def _delta_class(delta: float, invert: bool = False) -> str:
    val = -delta if invert else delta
    if val > 0.05:
        return "delta-pos"
    if val < -0.05:
        return "delta-neg"
    return "delta-flat"


def _assign_action_colors(actions: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    buckets: dict[str, int] = {}
    colors: dict[str, str] = {}
    for action in actions:
        pol = str(action.get("polarity", "neutral"))
        palette = POLARITY_SHADES.get(pol, ("#8d96ad",))
        idx = buckets.get(pol, 0)
        colors[action["id"]] = palette[idx % len(palette)]
        buckets[pol] = idx + 1
    return colors


def _render_stacked_svg_bar(
    distribution: Sequence[Mapping[str, Any]],
    action_colors: Mapping[str, str],
    aria_label: str,
) -> str:
    """Render an accessible inline SVG stacked 100% bar chart."""
    x = 0.0
    rects: list[str] = []
    for item in distribution:
        share = float(item.get("share", 0.0))
        if share <= 0:
            continue
        w = max(share * 100.0, 0.4)
        color = action_colors.get(item["id"], "#8d96ad")
        title_txt = _esc(f"{item['label']}: {item['pct']:.1f}% ({item['count']})")
        rects.append(
            f'<rect x="{x:.2f}" y="0" width="{w:.2f}" height="24" fill="{_esc(color)}">'
            f"<title>{title_txt}</title></rect>"
        )
        x += share * 100.0
    if not rects:
        rects.append('<rect x="0" y="0" width="100" height="24" fill="#d8dced"></rect>')
    return (
        f'<svg class="stacked-bar-svg" viewBox="0 0 100 24" preserveAspectRatio="none" '
        f'role="img" aria-label="{_esc(aria_label)}">'
        + "".join(rects)
        + "</svg>"
    )


def _embed_asset_data_uri(asset: Mapping[str, Any], run_dir: Path) -> str | None:
    raw_path = str(asset.get("path", "")).strip()
    if not raw_path:
        return None
    resolved_run = run_dir.resolve()
    path = Path(raw_path)
    if not path.is_absolute():
        path = resolved_run / path
    try:
        path = path.resolve()
    except OSError:
        return None
    if not path.is_relative_to(resolved_run) or not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_ASSET_EMBED_BYTES + 1)
    except OSError:
        return None
    mime = image_media_type(data)
    if mime is None or len(data) > MAX_ASSET_EMBED_BYTES:
        return None
    expected = str(asset.get("content_hash") or asset.get("media_sha256") or "").strip()
    if expected and sha256_bytes(data) != expected:
        return None
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _build_reactions_csv(results: Mapping[str, Any]) -> str:
    dims = results["channel"]["dimensions"]
    dim_ids = [d["id"] for d in dims]
    buf = io.StringIO()
    writer = csv.writer(buf)

    def safe_cell(value):
        if isinstance(value, str) and (
            value.startswith(("\t", "\r")) or value.lstrip().startswith(("=", "+", "-", "@"))
        ):
            return "'" + value
        return value

    header = [
        "panelist_id",
        "display_name",
        "segment_name",
        "variant_id",
        "variant_label",
        "scenario_id",
        "scenario_label",
        "action",
        "action_label",
        "action_polarity",
        "confidence",
        *[f"dim_{did}" for did in dim_ids],
        "reaction_summary",
        "artifact_text",
        "top_objection",
        "top_tip",
        "round2_action",
        "round2_shift",
    ]
    writer.writerow(header)
    for rx in results.get("reactions") or []:
        r2 = rx.get("round2") or {}
        cells = [
            rx.get("panelist_id", ""),
            rx.get("display_name", ""),
            rx.get("segment_name", ""),
            rx.get("variant_id", ""),
            rx.get("variant_label", ""),
            rx.get("scenario_id", ""),
            rx.get("scenario_label", ""),
            rx.get("action", ""),
            rx.get("action_label", ""),
            rx.get("action_polarity", ""),
            rx.get("confidence", ""),
            *[rx.get("dimensions", {}).get(did, "") for did in dim_ids],
            rx.get("reaction_summary", ""),
            rx.get("artifact_text", ""),
            rx.get("top_objection", ""),
            rx.get("top_tip", ""),
            r2.get("round2_action", ""),
            r2.get("deterministic_shift", ""),
        ]
        writer.writerow(map(safe_cell, cells))
    return buf.getvalue()


def _action_legend(actions, action_colors):
    items = "".join(
        f'<span class="legend-item"><i class="legend-swatch" style="background:{_esc(action_colors[action["id"]])}"></i>{_esc(action["label"])}</span>'
        for action in actions
    )
    return f'<div class="legend-bar" aria-label="Action colors">{items}</div>'


def _render_drivers(results, focus_cell, baseline_cell):
    comparison = baseline_cell is not None and baseline_cell is not focus_cell
    baseline_heading = f'<th class="num">{_esc(baseline_cell["variant_label"])} (baseline)</th>' if comparison else ""
    delta_heading = '<th class="num">Change</th>' if comparison else ""
    rows = []
    for dim in results["channel"]["dimensions"]:
        key = dim["id"]
        mean = focus_cell["dimension_means"][key]["mean"]
        baseline = ""
        delta = ""
        if comparison:
            base_mean = baseline_cell["dimension_means"][key]["mean"]
            baseline = f'<td class="num">{base_mean:.2f}</td>'
            shift = round(mean - base_mean, 2)
            delta = f'<td class="num {_delta_class(shift)}">{shift:+.2f}</td>'
        rows.append(f'<tr><th scope="row">{_esc(dim["label"])}</th>{baseline}'
                    f'<td class="num">{mean:.2f}</td>{delta}</tr>')
        rows.append(f'<tr class="scale-anchors"><td colspan="{4 if comparison else 2}">'
                    f'1 · {_esc(dim["low_anchor"])} &nbsp; 5 · {_esc(dim["high_anchor"])}</td></tr>')
    winner = " (winner)" if comparison else ""
    return f"""<article class="panel-card">
      <h3>Diagnostic Drivers</h3>
      <div class="table-wrap"><table class="data-table driver-table">
        <thead><tr><th scope="col">Score out of 5</th>{baseline_heading}
          <th class="num">{_esc(focus_cell['variant_label'])}{winner}</th>{delta_heading}</tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table></div>
    </article>"""


def _render_executive_summary_tab(
    results: Mapping[str, Any],
    plan: Mapping[str, Any],
    synthesis: Mapping[str, Any] | None,
    action_colors: Mapping[str, str],
    run_dir: Path,
) -> str:
    cells = results["cells"]
    vc = results.get("variant_comparison")
    base_sid = results["baseline_scenario_id"]
    winner_id = (vc or {}).get("winner_variant_id")
    incomplete = vc is not None and not winner_id
    focus_vid = winner_id or results["baseline_variant_id"]
    focus_cell = next(
        (c for c in cells if c["variant_id"] == focus_vid and c["scenario_id"] == base_sid),
        cells[0],
    )
    primary_labels = ", ".join(
        a["label"] for a in results["channel"]["actions"] if a["polarity"] == "primary_goal"
    )

    # Headline Callout Banner
    if incomplete:
        headline_text = "Variant comparison incomplete"
        takeaway_text = vc["winner_explanation"]
    elif synthesis and synthesis.get("executive_headline"):
        headline_text = str(synthesis["executive_headline"])
        takeaway_text = str(synthesis.get("executive_takeaway", ""))
    elif vc:
        if vc["winner_variant_id"] == vc["baseline_variant_id"]:
            headline_text = (
                f"{vc['winner_label']} led with {vc['winner_primary_goal_pct']:.1f}% "
                f"primary goal ({primary_labels})."
            )
        else:
            headline_text = (
                f"{vc['winner_label']} outperformed {vc['baseline_variant_label']} by "
                f"{_fmt_delta(vc['winner_delta_pts'])} ({vc['winner_primary_goal_pct']:.1f}% primary goal)."
            )
        takeaway_text = (
            f"Evaluated across {results['panel_summary']['panel_size']} panelists "
            f"({results['panel_summary']['grounded_profile_count']} grounded profiles) "
            f"in {results['channel']['label']}."
        )
    else:
        headline_text = (
            f"{focus_cell['variant_label']} achieved {focus_cell['primary_goal_pct']:.1f}% "
            f"primary goal ({primary_labels}) and {focus_cell['positive_pct']:.1f}% total positive engagement."
        )
        takeaway_text = (
            f"Negative/drop-off outcomes accounted for {focus_cell['negative_pct']:.1f}% "
            f"across {focus_cell['n']} simulated reactions."
        )

    baseline_cell = next((cell for cell in cells if cell["variant_id"] == results["baseline_variant_id"]
                          and cell["scenario_id"] == base_sid), None) if winner_id else None
    mean_delta = ""
    if baseline_cell is not None and baseline_cell is not focus_cell:
        change = focus_cell["overall_dimension_mean"] - baseline_cell["overall_dimension_mean"]
        mean_delta = f" · {change:+.2f} vs. baseline"
    positive_labels = ", ".join(
        a["label"] for a in results["channel"]["actions"] if a["polarity"] in {"primary_goal", "positive"}
    )

    def kpi_delta(metric, *, invert=False):
        if baseline_cell is None or baseline_cell is focus_cell:
            return "", None
        change = round(focus_cell[metric] - baseline_cell[metric], 1)
        tone = _delta_class(change, invert=invert)
        return f'<span class="{tone}">{_fmt_delta(change)} vs. baseline</span>', tone

    goal_delta, _ = kpi_delta("primary_goal_pct")
    positive_delta, _ = kpi_delta("positive_pct")
    negative_delta, negative_delta_tone = kpi_delta("negative_pct", invert=True)
    negative_tone = {
        None: "kpi-neg", "delta-neg": "kpi-neg", "delta-pos": "kpi-pos", "delta-flat": "kpi-neutral",
    }[negative_delta_tone]
    kpi_base = f"{'Winner · ' if winner_id else ''}n={focus_cell['n']}"

    # KPI Cards
    delta_badge = ""
    if winner_id and winner_id != vc["baseline_variant_id"]:
        d_cls = _delta_class(vc["winner_delta_pts"])
        delta_badge = f'<span class="pill {d_cls}">{_esc(_fmt_delta(vc["winner_delta_pts"]))} vs baseline</span>'

    kpi_html = f"""
    <section class="hero-callout">
      <h2 class="hero-headline">{_esc(headline_text)}</h2>
      <p class="hero-takeaway">{_esc(takeaway_text)}</p>
      {delta_badge}
    </section>

    <section class="kpi-grid" aria-label="Headline metrics">
      <article class="kpi-card kpi-primary">
        <div class="kpi-label">Primary Goal Rate</div>
        <div class="kpi-value">{focus_cell['primary_goal_pct']:.1f}%</div>
        <div class="kpi-sub">{kpi_base} · {focus_cell['primary_goal_count']} chose {_esc(primary_labels)}</div>
        {f'<div class="kpi-sub">{goal_delta}</div>' if goal_delta else ""}
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Total Positive Engagement</div>
        <div class="kpi-value">{focus_cell['positive_pct']:.1f}%</div>
        <div class="kpi-sub">{kpi_base} · {_esc(positive_labels)}</div>
        {f'<div class="kpi-sub">{positive_delta}</div>' if positive_delta else ""}
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Negative / Drop-Off</div>
        <div class="kpi-value {negative_tone}">{focus_cell['negative_pct']:.1f}%</div>
        <div class="kpi-sub">{kpi_base} · Neutral {focus_cell['neutral_pct']:.1f}%</div>
        {f'<div class="kpi-sub">{negative_delta}</div>' if negative_delta else ""}
      </article>
      <article class="kpi-card">
        <div class="kpi-label">Diagnostic Driver Mean</div>
        <div class="kpi-value">{focus_cell['overall_dimension_mean']:.2f}<span class="kpi-denom"> / 5</span></div>
        <div class="kpi-sub">{'Winner · ' if winner_id else ''}{_esc(focus_cell['variant_label'])} · n={focus_cell['n']}{mean_delta}</div>
      </article>
    </section>
    <p class="section-note">Simulated choices show directional intent. Measure conversion with a live test.</p>
    """

    # Variant Winner & Delta Cards (when A/B)
    variant_cards_html = ""
    if vc:
        cards = []
        for entry in vc["ranked_variants"]:
            is_winner = entry["variant_id"] == winner_id
            is_base = entry["is_baseline"]
            badges = []
            if is_winner:
                badges.append('<span class="pill pill-winner">Top Performer</span>')
            if is_base:
                badges.append('<span class="pill pill-muted">Baseline</span>')
            elif entry["delta_primary_goal_pts"] is not None:
                badges.append(
                    f'<span class="pill {_delta_class(entry["delta_primary_goal_pts"])}">'
                    f'{_esc(_fmt_delta(entry["delta_primary_goal_pts"]))} goal</span>'
                )
            cell_match = next(
                c for c in cells if c["variant_id"] == entry["variant_id"] and c["scenario_id"] == base_sid
            )
            bar_svg = _render_stacked_svg_bar(
                cell_match["action_distribution"],
                action_colors,
                f"Action distribution for {entry['variant_label']}",
            )
            rank = entry["rank"]
            rank_html = f'<div class="card-rank">#{rank}</div>' if rank is not None else ""
            cards.append(
                f"""
                <article class="panel-card {'card-winner' if is_winner else ''}">
                  <div class="card-top">
                    <div>
                      {rank_html}
                      <h3>{_esc(entry['variant_label'])}</h3>
                    </div>
                    <div class="badge-row">{"".join(badges)}</div>
                  </div>
                  <div class="metric-inline">
                    <span><strong>{entry['primary_goal_pct']:.1f}%</strong> primary goal</span>
                    <span><strong>{entry['positive_pct']:.1f}%</strong> positive</span>
                    <span><strong>{entry['negative_pct']:.1f}%</strong> negative</span>
                    <span><strong>{entry['overall_dimension_mean']:.2f}</strong> / 5 avg score</span>
                  </div>
                  {bar_svg}
                </article>
                """
            )
        variant_cards_html = f"""
        <section class="section-block">
          <div class="section-header">
            <h3>{"Variant Outcomes" if incomplete else "Variant Ranking &amp; Delta Callouts"}</h3>
            <span class="section-note">Baseline: {_esc(vc['baseline_variant_label'])}</span>
          </div>
          {_action_legend(results["channel"]["actions"], action_colors)}
          <div class="variant-grid">{"".join(cards)}</div>
        </section>
        """

    # Claims block if present
    claims_html = ""
    if focus_cell.get("claim_means"):
        c_rows = []
        for cinfo in focus_cell["claim_means"].values():
            c_rows.append(
                f"<tr><td>{_esc(cinfo['text'])}</td><td class='num'>{cinfo['mean']:.2f} / 5</td><td class='num'>{cinfo['count']}</td></tr>"
            )
        claims_html = f"""
        <section class="panel-card">
          <h3>Claim Believability Ratings</h3>
          <table class="data-table">
            <thead><tr><th>Claim</th><th class="num">Mean Score</th><th class="num">Ratings</th></tr></thead>
            <tbody>{"".join(c_rows)}</tbody>
          </table>
        </section>
        """

    # Revision Priorities & Synthesis Notes
    rev_items = []
    if synthesis and synthesis.get("recommended_edits"):
        for edit in synthesis["recommended_edits"]:
            prio = str(edit.get("priority", "medium")).lower()
            rev_items.append(
                f"""
                <li class="priority-item prio-{_esc(prio)}">
                  <div class="prio-head">
                    <span class="pill pill-prio-{_esc(prio)}">{_esc(prio.upper())}</span>
                    <strong>{_esc(edit.get('target', 'Revision'))}</strong>
                  </div>
                  <p>{_esc(edit.get('change', ''))}</p>
                  <div class="prio-impact">{_esc(edit.get('expected_impact', ''))}</div>
                </li>
                """
            )
    for item in results.get("revision_priorities") or []:
        prio = str(item.get("priority", "medium")).lower()
        metric = str(item["metric"])
        if metric.endswith(" / 5.0"):
            metric = metric.removesuffix(".0")
        rev_items.append(
            f"""
            <li class="priority-item prio-{_esc(prio)}">
              <div class="prio-head">
                <span class="pill pill-prio-{_esc(prio)}">{_esc(prio.upper())}</span>
                <strong>{_esc(item['label'])}</strong>
                <span class="prio-metric">{_esc(metric)}</span>
              </div>
              <p>{_esc(item['detail'])}</p>
            </li>
            """
        )

    synth_bullets_html = ""
    if synthesis and (synthesis.get("what_worked") or synthesis.get("where_it_stalled")):
        worked = "".join(f"<li>{_esc(x)}</li>" for x in (synthesis.get("what_worked") or []))
        stalled = "".join(f"<li>{_esc(x)}</li>" for x in (synthesis.get("where_it_stalled") or []))
        synth_bullets_html = f"""
        <section class="two-col">
          <article class="panel-card">
            <h3>What Worked</h3>
            <ul class="clean-list">{worked or '<li>See positive driver scores above.</li>'}</ul>
          </article>
          <article class="panel-card">
            <h3>Where It Stalled</h3>
            <ul class="clean-list">{stalled or '<li>See friction points and objections below.</li>'}</ul>
          </article>
        </section>
        """

    # Tested Content Previews
    attention_assets = {
        (entry["variant_id"], entry["asset_position"])
        for entry in (results.get("saliency") or {}).get("entries", [])
    }
    content_previews = []
    for var in plan["variants"]:
        img_tags = []
        for position, asset in enumerate(var.get("assets") or [], start=1):
            if (var["variant_id"], position) in attention_assets:
                img_tags.append(
                    '<a href="#tab-attention" data-open-attention>View image and attention heatmap</a>'
                )
                continue
            uri = _embed_asset_data_uri(asset, run_dir)
            if uri:
                img_tags.append(
                    f'<figure class="asset-figure"><img src="{_esc(uri)}" alt="{_esc(asset.get("caption") or asset["asset_id"])}">'
                    f'<figcaption>{_esc(asset.get("caption") or asset["asset_id"])}</figcaption></figure>'
                )
        pricing_line = (
            f'<div class="meta-line"><strong>Pricing / Offer:</strong> {_esc(var["pricing_summary"])}</div>'
            if var.get("pricing_summary")
            else ""
        )
        subj_line = (
            f'<div class="meta-line"><strong>Headline / Subject:</strong> {_esc(var["subject_or_headline"])}</div>'
            if var.get("subject_or_headline")
            else ""
        )
        cta_line = (
            f'<div class="meta-line"><strong>CTA:</strong> {_esc(var["cta"])}</div>'
            if var.get("cta")
            else ""
        )
        draft = f'<pre class="copy-block">{_esc(var["body"])}</pre>' if var.get("body") else ""
        content_previews.append(
            f"""
            <details class="content-preview tested-draft" open>
              <summary><strong>{_esc(var['label'])}</strong> {'<span class="pill pill-muted">Baseline</span>' if var.get('is_baseline') else ''}</summary>
              <div class="content-preview-body">
                {subj_line}
                {pricing_line}
                {draft}
                {cta_line}
                {''.join(img_tags)}
              </div>
            </details>
            """
        )

    return f"""
    {kpi_html}
    {_render_report_key(results, bool(attention_assets))}
    {variant_cards_html}
    {_render_side_by_side_preferences(results)}
    {synth_bullets_html}
    <section class="section-block">
      {_render_drivers(results, focus_cell, baseline_cell)}
      <article class="panel-card">
        <h3>Top Revision Priorities</h3>
        <ul class="priority-list">{"".join(rev_items) or '<li class="priority-item">No major friction flagged.</li>'}</ul>
      </article>
    </section>
    {claims_html}
    <section class="section-block">
      <div class="section-header">
        <h3>Tested Content &amp; Offers</h3>
        <span class="section-note">{len(plan['variants'])} {'variant' if len(plan['variants']) == 1 else 'variants'}</span>
      </div>
      {"".join(content_previews)}
    </section>
    """


def _render_side_by_side_preferences(results: Mapping[str, Any]) -> str:
    cards = []
    for scenario in results.get("side_by_side_preferences", []):
        if not scenario["n"]:
            continue
        counts = "".join(
            f"<li>{_esc(row['variant_label'])} · {row['count']} of {scenario['n']} "
            f"({row['share']:.1%})</li>"
            for row in scenario["variants"]
        )
        labels = {row["variant_id"]: row["variant_label"] for row in scenario["variants"]}
        quotes = "".join(
            f"<li>“{_esc(quote['preference_reason'])}” · "
            f"{_esc(labels[quote['preferred_variant_id']])}</li>"
            for quote in scenario["quotes"]
        )
        cards.append(f"""
          <article class="panel-card">
            <h4>{_esc(scenario['scenario_label'])}</h4>
            <ul class="clean-list">{counts}</ul>
            <ul class="clean-list">{quotes}</ul>
          </article>
        """)
    if not cards:
        return ""
    return f"""
      <section class="section-block">
        <div class="section-header"><h3>Side-by-Side Preferences</h3></div>
        <div class="variant-grid">{''.join(cards)}</div>
      </section>
    """


def _render_actions_tab(
    results: Mapping[str, Any],
    action_colors: Mapping[str, str],
) -> str:
    actions = results["channel"]["actions"]
    base_sid = results["baseline_scenario_id"]
    base_cells = [c for c in results["cells"] if c["scenario_id"] == base_sid]
    if not base_cells:
        base_cells = results["cells"]

    bar_rows = []
    for cell in base_cells:
        svg = _render_stacked_svg_bar(
            cell["action_distribution"],
            action_colors,
            f"Action breakdown for {cell['variant_label']}",
        )
        bar_rows.append(
            f"""
            <div class="bar-row-block">
              <div class="bar-row-head">
                <strong>{_esc(cell['variant_label'])}</strong>
                <span>{cell['primary_goal_pct']:.1f}% primary goal · n={cell['n']}</span>
              </div>
              {svg}
            </div>
            """
        )

    # Full action table comparing all baseline-scenario variants
    header_cells = "".join(
        f'<th class="num">{_esc(c["variant_label"])}</th>' for c in base_cells
    )
    vc = results.get("variant_comparison")
    show_delta_col = (
        vc is not None and len(base_cells) == 2
        and any(cell["variant_id"] == results["baseline_variant_id"] for cell in base_cells)
    )
    if show_delta_col:
        header_cells += '<th class="num">Delta vs Baseline</th>'

    body_rows = []
    base_lookup = {
        c["variant_id"]: {a["id"]: a for a in c["action_distribution"]}
        for c in base_cells
    }
    base_vid = results["baseline_variant_id"]
    other_vid = next((c["variant_id"] for c in base_cells if c["variant_id"] != base_vid), None)

    ranked = next((entry for entry in (vc or {}).get("ranked_variants", [])
                   if entry["variant_id"] == other_vid), {})
    transitions = (ranked.get("paired_shifts") or {}).get("transitions", [])
    goals = {action["id"] for action in actions if action["polarity"] == "primary_goal"}
    moved_to_goal = {move["from_action"] for move in transitions if move["to_action"] in goals}

    for action in actions:
        aid = action["id"]
        pol = action["polarity"]
        tds = []
        for c in base_cells:
            entry = base_lookup[c["variant_id"]][aid]
            tds.append(f'<td class="num"><strong>{entry["pct"]:.1f}%</strong> <span class="muted">({entry["count"]})</span></td>')
        if show_delta_col and other_vid:
            b_share = base_lookup[base_vid][aid]["share"]
            o_share = base_lookup[other_vid][aid]["share"]
            d_pts = round((o_share - b_share) * 100.0, 1)
            delta_style = _delta_class(d_pts, invert=pol == "negative")
            if d_pts < 0 and pol in {"positive", "neutral"} and (
                aid in moved_to_goal or not transitions
            ):
                delta_style = "delta-neutral"
            tds.append(
                f'<td class="num"><span class="pill {delta_style}">{_esc(_fmt_delta(d_pts))}</span></td>'
            )
        body_rows.append(
            f"""
            <tr>
              <td>
                <i class="legend-swatch" style="background:{_esc(action_colors[aid])}"></i>
                <strong>{_esc(action['label'])}</strong>
                <span class="pol-tag pol-{_esc(pol)}">{_esc(pol.replace('_', ' '))}</span>
              </td>
              {"".join(tds)}
            </tr>
            """
        )

    # Paired panelist shift callouts (if paired)
    paired_html = ""
    if vc:
        shift_cards = []
        for entry in vc["ranked_variants"]:
            ps = entry.get("paired_shifts")
            if not ps:
                continue
            shift_cards.append(
                f"""
                <article class="panel-card">
                  <h4>Paired Panelist Shifts: {_esc(vc['baseline_variant_label'])} &rarr; {_esc(entry['variant_label'])}</h4>
                  <div class="kpi-mini-grid">
                    <div><span class="mini-num {'delta-pos' if ps['upgraded_to_goal'] else ''}">{'+' if ps['upgraded_to_goal'] else ''}{ps['upgraded_to_goal']}</span><span class="mini-lbl">Upgraded to goal</span></div>
                    <div><span class="mini-num {'delta-neg' if ps['downgraded_from_goal'] else ''}">{-ps['downgraded_from_goal']}</span><span class="mini-lbl">Dropped from goal</span></div>
                    <div><span class="mini-num">{ps['improved_ladder']}</span><span class="mini-lbl">Moved up ladder</span></div>
                    <div><span class="mini-num">{ps['unchanged']}</span><span class="mini-lbl">Unchanged (of {ps['paired_n']})</span></div>
                  </div>
                </article>
                """
            )
        if shift_cards:
            paired_html = f'<section class="section-block"><div class="variant-grid">{"".join(shift_cards)}</div></section>'

    return f"""
    <section class="panel-card">
      <div class="section-header">
        <h3>Channel-Native Action Outcomes ({_esc(results['channel']['label'])})</h3>
        {_action_legend(actions, action_colors)}
      </div>
      {"".join(bar_rows)}
    </section>

    <section class="panel-card">
      <h3>Action-by-Action Distribution</h3>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr><th>Action Outcome</th>{header_cells}</tr>
          </thead>
          <tbody>{"".join(body_rows)}</tbody>
        </table>
      </div>
    </section>
    {paired_html}
    """


def _render_segment_tab(results: Mapping[str, Any]) -> str:
    segments = results["panel_summary"]["segments"]
    seg_options = ['<option value="all">All segments</option>'] + [
        f'<option value="{_esc(s["segment_id"])}">{_esc(s["name"])}</option>' for s in segments
    ]
    base_sid = results["baseline_scenario_id"]
    cells = [c for c in results["cells"] if c["scenario_id"] == base_sid] or results["cells"]

    rows = []
    for cell in cells:
        for sb in cell["segment_breakdown"]:
            bar_w = max(0.0, min(100.0, sb["primary_goal_pct"]))
            rows.append(
                f"""
                <tr class="segment-row" data-segment-id="{_esc(sb['segment_id'])}">
                  <td><strong>{_esc(sb['segment_name'])}</strong></td>
                  <td>{_esc(cell['variant_label'])}</td>
                  <td class="num">{sb['n']}</td>
                  <td class="num">
                    <div class="inline-bar-cell">
                      <span><strong>{sb['primary_goal_pct']:.1f}%</strong></span>
                      <div class="mini-track"><div class="mini-fill" style="width:{bar_w:.1f}%"></div></div>
                    </div>
                  </td>
                  <td class="num">{sb['positive_pct']:.1f}%</td>
                  <td class="num">{sb['negative_pct']:.1f}%</td>
                  <td class="num">{sb['overall_dimension_mean']:.2f} / 5</td>
                </tr>
                """
            )

    profile_rows = []
    focus_vid = (results.get("variant_comparison") or {}).get("winner_variant_id") or results["baseline_variant_id"]
    matching = [cell for cell in cells if cell["variant_id"] == focus_vid]
    focus_cell = next(
        (cell for cell in matching if cell["scenario_id"] == results["baseline_scenario_id"]),
        (matching or cells)[0],
    )
    for pb in focus_cell["profile_breakdown"]:
        profile_rows.append(
            f"""
            <tr class="segment-row" data-segment-id="{_esc(pb['segment_id'])}">
              <td><strong>{_esc(pb['display_name'])}</strong></td>
              <td>{_esc(pb['segment_name'])}</td>
              <td class="num">{pb['n']}</td>
              <td class="num">{pb['primary_goal_pct']:.1f}%</td>
              <td><span class="pill pill-muted">{_esc(pb['top_action_label'])}</span></td>
            </tr>
            """
        )

    return f"""
    <section class="panel-card">
      <div class="filter-bar">
        <h3>Segment Performance Matrix</h3>
        <label class="filter-control">
          <span>Filter segment</span>
          <select id="segment-tab-filter">{"".join(seg_options)}</select>
        </label>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Segment</th>
              <th>Variant</th>
              <th class="num">n</th>
              <th class="num">Primary Goal</th>
              <th class="num">Positive</th>
              <th class="num">Negative</th>
              <th class="num">Avg Driver</th>
            </tr>
          </thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="panel-card">
      <h3>Grounded Profile Breakdown — {_esc(focus_cell['variant_label'])}</h3>
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Grounded Profile</th>
              <th>Segment</th>
              <th class="num">n</th>
              <th class="num">Primary Goal</th>
              <th>Most Common Action</th>
            </tr>
          </thead>
          <tbody>{"".join(profile_rows)}</tbody>
        </table>
      </div>
    </section>
    """


def _render_what_if_and_ripple_tab(
    results: Mapping[str, Any],
    action_colors: Mapping[str, str],
) -> str:
    sections: list[str] = []

    what_ifs = results.get("what_if_comparisons") or []
    if what_ifs:
        cards = []
        for wi in what_ifs:
            if wi.get("comparison_status") == "incomplete":
                base, scenario = wi["coverage"]["baseline"], wi["coverage"]["scenario"]
                cards.append(f"""
                <article class="panel-card">
                  <div class="card-rank">What-If Scenario · {_esc(wi['variant_label'])}</div>
                  <h3>{_esc(wi['baseline_scenario_label'])} &rarr; {_esc(wi['scenario_label'])}</h3>
                  <p><strong>Scenario comparison incomplete.</strong> {_esc(wi['comparison_explanation'])}</p>
                  <p class="section-note">Baseline {base['accepted']}/{base['planned']} ·
                    What-If {scenario['accepted']}/{scenario['planned']} accepted responses</p>
                </article>
                """)
                continue
            override_chips = "".join(
                f'<span class="chip"><strong>{_esc(k)}:</strong> {_esc(v)}</span>'
                for k, v in (wi.get("context_overrides") or {}).items()
            )
            action_rows = "".join(
                f"""
                <tr>
                  <td>{_esc(ad['label'])}</td>
                  <td class="num">{ad['baseline_pct']:.1f}%</td>
                  <td class="num">{ad['comparison_pct']:.1f}%</td>
                  <td class="num"><span class="pill {_delta_class(ad['delta_pts'], invert=(ad['polarity']=='negative'))}">{_esc(_fmt_delta(ad['delta_pts']))}</span></td>
                </tr>
                """
                for ad in wi["action_deltas"]
            )
            ps = wi.get("paired_shifts")
            paired_note = ""
            if ps:
                paired_note = (
                    f'<p class="section-note">Frozen panel paired shift (n={ps["paired_n"]}): '
                    f'+{ps["upgraded_to_goal"]} upgraded to goal, -{ps["downgraded_from_goal"]} dropped from goal, '
                    f'{ps["unchanged"]} unchanged.</p>'
                )
            cards.append(
                f"""
                <article class="panel-card">
                  <div class="card-top">
                    <div>
                      <div class="card-rank">What-If Scenario · {_esc(wi['variant_label'])}</div>
                      <h3>{_esc(wi['baseline_scenario_label'])} &rarr; {_esc(wi['scenario_label'])}</h3>
                    </div>
                    <span class="pill {_delta_class(wi['delta_primary_goal_pts'])}">{_esc(_fmt_delta(wi['delta_primary_goal_pts']))} primary goal</span>
                  </div>
                  <p>{_esc(wi.get('scenario_description', ''))}</p>
                  <div class="chip-row">{override_chips}</div>
                  <div class="metric-inline">
                    <span>Baseline goal: <strong>{wi['baseline_primary_goal_pct']:.1f}%</strong></span>
                    <span>What-If goal: <strong>{wi['scenario_primary_goal_pct']:.1f}%</strong></span>
                    <span>Negative shift: <strong>{_esc(_fmt_delta(wi['delta_negative_pts']))}</strong></span>
                  </div>
                  {paired_note}
                  <div class="table-wrap">
                    <table class="data-table">
                      <thead><tr><th>Action</th><th class="num">Baseline</th><th class="num">What-If</th><th class="num">Shift</th></tr></thead>
                      <tbody>{action_rows}</tbody>
                    </table>
                  </div>
                </article>
                """
            )
        sections.append(
            f"""
            <section class="section-block">
              <div class="section-header">
                <h3>What-If Scenario Re-Runs</h3>
                <span class="section-note">Same content &amp; frozen panel; flipped context variables</span>
              </div>
              {"".join(cards)}
            </section>
            """
        )

    ripple = results.get("ripple_analysis")
    if ripple and ripple.get("cells"):
        r_cards = []
        status_labels = {
            "resilient": ("Resilient", "delta-pos"),
            "watch": ("Watch — Moderate Drift", "pill-prio-medium"),
            "pile_on_risk": ("Pile-On Risk", "delta-neg"),
        }
        for rcell in ripple["cells"]:
            s_lbl, s_cls = status_labels.get(rcell["resilience_status"], (rcell["resilience_status"], "pill-muted"))
            r1_svg = _render_stacked_svg_bar(rcell["round1_action_distribution"], action_colors, "Round 1 distribution")
            r2_svg = _render_stacked_svg_bar(rcell["round2_action_distribution"], action_colors, "Round 2 distribution")
            trans_rows = "".join(
                f"<tr><td>{_esc(t['round1_action'])}</td><td>&rarr; {_esc(t['round2_action'])}</td><td class='num'>{t['count']} ({t['pct']:.1f}%)</td></tr>"
                for t in rcell["transition_matrix"][:8]
            )
            seeds = rcell.get("seed_replies") or {}
            sup_html = "".join(
                f'<li><strong>{_esc(s["speaker_profile"])}:</strong> "{_esc(s["text"])}"</li>'
                for s in (seeds.get("supportive_replies") or [])
            )
            crit_html = "".join(
                f'<li><strong>{_esc(s["speaker_profile"])}:</strong> "{_esc(s["text"])}"</li>'
                for s in (seeds.get("critical_replies") or [])
            )
            quote_html = "".join(
                f"""
                <li class="quote-item">
                  <strong>{_esc(q['display_name'])}</strong> ({_esc(q['segment_name'])}) ·
                  <span class="muted">{_esc(q['round1_action'])} &rarr; {_esc(q['round2_action'])}</span>
                  <p>{_esc(q['social_influence_note'])}</p>
                </li>
                """
                for q in (rcell.get("top_shift_quotes") or [])[:5]
            )
            r_cards.append(
                f"""
                <article class="panel-card">
                  <div class="card-top">
                    <div>
                      <div class="card-rank">Round-2 Public Ripple · {_esc(rcell['scenario_label'])}</div>
                      <h3>{_esc(rcell['variant_label'])}</h3>
                    </div>
                    <span class="pill {s_cls}">{_esc(s_lbl)}</span>
                  </div>
                  <div class="kpi-mini-grid">
                    <div><span class="mini-num">{rcell['held_firm_count']} ({rcell['held_firm_rate']*100:.1f}%)</span><span class="mini-lbl">Held Firm</span></div>
                    <div><span class="mini-num delta-pos">{rcell['shifted_positive_count']} ({rcell['shifted_positive_rate']*100:.1f}%)</span><span class="mini-lbl">Shifted Positive</span></div>
                    <div><span class="mini-num delta-neg">{rcell['shifted_negative_count']} ({rcell['shifted_negative_rate']*100:.1f}%)</span><span class="mini-lbl">Shifted Negative</span></div>
                    <div><span class="mini-num delta-neg">{rcell['tipped_into_backlash_count']} ({rcell['tipped_into_backlash_rate']*100:.1f}%)</span><span class="mini-lbl">Tipped to Backlash</span></div>
                  </div>
                  <div class="bar-row-block">
                    <div class="bar-row-head"><strong>Round 1 (Isolated)</strong><span>{rcell['round1_primary_goal_rate']*100:.1f}% goal · {rcell['round1_negative_rate']*100:.1f}% negative</span></div>
                    {r1_svg}
                  </div>
                  <div class="bar-row-block">
                    <div class="bar-row-head"><strong>Round 2 (After Public Thread)</strong><span>{rcell['round2_primary_goal_rate']*100:.1f}% goal ({_esc(_fmt_delta(rcell['delta_primary_goal_pts']))}) · {rcell['round2_negative_rate']*100:.1f}% negative ({_esc(_fmt_delta(rcell['delta_negative_pts']))})</span></div>
                    {r2_svg}
                  </div>
                  <div class="two-col">
                    <div>
                      <h4>Supportive Replies Shown</h4>
                      <ul class="clean-list">{sup_html or '<li class="muted">None</li>'}</ul>
                    </div>
                    <div>
                      <h4>Critical Replies Shown</h4>
                      <ul class="clean-list">{crit_html or '<li class="muted">None</li>'}</ul>
                    </div>
                  </div>
                  <div class="two-col">
                    <div>
                      <h4>Round-1 &rarr; Round-2 Transitions</h4>
                      <table class="data-table">
                        <thead><tr><th>Round 1</th><th>Round 2</th><th class="num">Count</th></tr></thead>
                        <tbody>{trans_rows}</tbody>
                      </table>
                    </div>
                    <div>
                      <h4>What Moved Minds in Round 2</h4>
                      <ul class="clean-list">{quote_html or '<li class="muted">All panelists held firm.</li>'}</ul>
                    </div>
                  </div>
                </article>
                """
            )
        sections.append(
            f"""
            <section class="section-block">
              <div class="section-header">
                <h3>Round-2 Public Ripple Check</h3>
                <span class="section-note">Isolated Round-1 stance vs. exposure to top supportive &amp; critical replies</span>
              </div>
              {"".join(r_cards)}
            </section>
            """
        )

    return "".join(sections)


def _render_report_key(results, has_saliency: bool) -> str:
    sampling = (
        "<div><dt>Tail-prioritized sampling</dt><dd>Responses with a stated probability of 0.10 or less "
        "receive priority when available. Each job contributes one response.</dd></div>"
        if results.get("sampling_mode") == "verbalized_tail" else ""
    )
    what_if = """<div><dt>What-If Scenario Delta</dt><dd>Change in simulated outcomes when content is tested under different conditions.</dd></div>""" if results.get("what_if_comparisons") else ""
    ripple = """<div><dt>Public Ripple</dt><dd>Change in reactions after panelists see a sample of other panelists’ public replies.</dd></div>""" if (results.get("ripple_analysis") or {}).get("cells") else ""
    attention = """
      <div><dt>Post-Reaction Attention Heatmaps</dt>
        <dd>Show where a model predicts attention will cluster in each image. Heatmaps are added after panel reactions. Scores use only those reactions.</dd></div>
    """ if has_saliency else ""
    return f"""
    <details class="content-preview report-key">
      <summary>How to read this report</summary>
      <dl class="content-preview-body">
        <div><dt>Primary Goal %</dt><dd>Share of simulated reactions that chose one of the actions you set as the goal.</dd></div>
        <div><dt>Lift (pts)</dt><dd>Difference from the baseline in percentage points. Moving from 20% to 30% gives a lift of 10 points.</dd></div>
        <div><dt>Diagnostic Scores (1–5)</dt><dd>Average simulated ratings for qualities such as clarity and credibility. Higher scores are stronger.</dd></div>
        {what_if}{ripple}{sampling}
        {attention}
      </dl>
    </details>"""


def _verified_saliency_uri(entry, role, run_dir):
    if f"{role}_path" not in entry:
        raise SimulationError("Re-aggregate this run to verify its original and overlay image files.")
    image_path = Path(entry[f"{role}_path"])
    if not image_path.is_absolute():
        resolved_run = run_dir.resolve()
        image_path = (resolved_run / image_path).resolve()
        if not image_path.is_relative_to(resolved_run):
            raise SimulationError(f"Relative saliency {role} path must stay inside the run directory.")
    data, dimensions = read_saliency_png(image_path)
    if sha256_bytes(data) != entry[f"{role}_sha256"]:
        raise SimulationError(f"Saliency {role}_sha256 changed after aggregation.")
    if dimensions != (entry["width"], entry["height"]):
        raise SimulationError(f"Saliency {role} dimensions changed after aggregation.")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _format_report_date(value: str) -> str:
    stamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    return f"{stamp:%b} {stamp.day}, {stamp.year}"


def _render_attention_tab(entries, plan, generated_at, run_dir) -> str:
    date_label = _format_report_date(generated_at)
    variants = {variant["variant_id"]: variant for variant in plan["variants"]}
    cards = []
    for entry in entries:
        variant = variants[entry["variant_id"]]
        position = entry["asset_position"]
        caption = variant["assets"][position - 1].get("caption")
        label = variant["label"]
        if len(variant["assets"]) > 1:
            label = f"{label} · {caption or f'Image {position}'}"
        cards.append(f"""
          <article class="panel-card attention-card">
            <h3>{_esc(label)}</h3>
            <p><strong>Intended focal point</strong> · {_esc(entry["intended_attention_target"] or "Undeclared")}</p>
            <div class="attention-pair">
              <figure>
                <figcaption>Original</figcaption>
                <img src="{_verified_saliency_uri(entry, 'original', run_dir)}" alt="{_esc(label)} original image">
              </figure>
              <figure>
                <figcaption>Predicted attention</figcaption>
                <img src="{_verified_saliency_uri(entry, 'overlay', run_dir)}" alt="{_esc(label)} predicted attention overlay">
              </figure>
            </div>
          </article>""")
    return f"""
    <section id="tab-attention" class="tab-panel" hidden>
      <div class="attention-intro">
        <h2>Attention Heatmap</h2>
        <div class="attention-legend"><span>Less predicted attention</span><i aria-hidden="true"></i><span>More predicted attention</span></div>
        <p class="section-note">Use the cool-to-warm colors to see whether attention lands on the intended focal point.
          Added after panel reactions on {_esc(date_label)}. Scores use only the panel reactions.</p>
      </div>
      {"".join(cards)}
    </section>"""


def _shareable_plan(plan: Mapping[str, Any]) -> dict[str, Any]:
    keys = ("simulation_id", "title", "decision_question", "mode", "comparison_design")
    variant_keys = ("variant_id", "label", "is_baseline", "subject_or_headline", "body", "cta", "pricing_summary")
    return {
        "schema_version": "content-simulation-plan-summary-v1",
        **{key: plan[key] for key in keys},
        "variants": [
            {key: variant[key] for key in variant_keys if key in variant}
            for variant in plan["variants"]
        ],
        "scenarios": [
            {key: scenario[key] for key in ("scenario_id", "label", "is_baseline")}
            for scenario in plan["scenarios"]
        ],
    }


def _shareable_response_lookup(run_dir: Path) -> dict[str, Any]:
    rounds = {}
    for round_number, filename in ((1, "round1-jobs.json"), (2, "round2-ripple-jobs.json")):
        path = run_dir / filename
        if not path.exists():
            continue
        rounds[str(round_number)] = {
            job["job_id"]: {
                "variant_map": job["variant_map"],
                **({"claim_map": job["claim_map"]} if job.get("claim_map") else {}),
            }
            for job in read_document(path, JOBS_SCHEMA_VERSION)["jobs"] if "variant_map" in job
        }
    return {"schema_version": "content-simulation-response-lookup-v1", "rounds": rounds}


def _read_response_download(path: Path) -> str:
    if not path.exists():
        return ""
    text = read_text(path)
    rows = parse_jsonl(text, path)

    def scrub(value):
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items() if key not in PROFILE_REACTION_FIELDS}
        if isinstance(value, list):
            return [scrub(item) for item in value]
        return value

    shareable = [scrub(row) for row in rows]
    if shareable == rows:
        return text
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in shareable)


def render_simulation_html(
    run_dir: Path,
    output_path: Path | None = None,
) -> str:
    """Compile a self-contained HTML readout from a Content Simulator run directory."""
    results_path = run_dir / "simulation-results.json"
    plan_path = run_dir / "simulation-plan.json"
    if not results_path.exists():
        raise SimulationError(f"Missing {results_path}. Run aggregate_simulation.py first.")
    if not plan_path.exists():
        raise SimulationError(f"Missing {plan_path}. Run plan_simulation.py first.")

    results = read_document(results_path, RESULTS_SCHEMA_VERSION)
    plan = read_document(plan_path, PLAN_SCHEMA_VERSION)
    _require_report_numbers(results, "results")
    _require_report_numbers(plan, "plan")
    synthesis_path = run_dir / "synthesis.json"
    synthesis = read_json(synthesis_path) if synthesis_path.exists() else None

    r1_jsonl = _read_response_download(run_dir / "round1-responses.jsonl")
    r2_jsonl = _read_response_download(run_dir / "round2-responses.jsonl")
    response_lookup = _shareable_response_lookup(run_dir)

    actions = results["channel"]["actions"]
    action_colors = _assign_action_colors(actions)

    has_what_if_or_ripple = bool(results.get("what_if_comparisons")) or bool(
        (results.get("ripple_analysis") or {}).get("cells")
    )
    saliency_entries = (results.get("saliency") or {}).get("entries", [])

    tab_buttons = [
        '<button class="tab-button" role="tab" aria-selected="true" data-tab="summary">Executive Summary</button>',
        '<button class="tab-button" role="tab" aria-selected="false" data-tab="actions">Action Outcomes &amp; Shifts</button>',
        '<button class="tab-button" role="tab" aria-selected="false" data-tab="segments">Segment Breakdown</button>',
    ]
    if has_what_if_or_ripple:
        tab_buttons.append(
            '<button class="tab-button" role="tab" aria-selected="false" data-tab="whatif-ripple">What-If &amp; Ripple</button>'
        )
    if saliency_entries:
        tab_buttons.append(
            '<button class="tab-button" role="tab" aria-selected="false" data-tab="attention">Attention Heatmap</button>'
        )
    tab_buttons.extend(
        [
            '<button class="tab-button" role="tab" aria-selected="false" data-tab="reactions">Individual Reactions</button>',
            '<button class="tab-button" role="tab" aria-selected="false" data-tab="downloads">Downloads</button>',
        ]
    )

    summary_html = _render_executive_summary_tab(results, plan, synthesis, action_colors, run_dir)
    quality_messages = [
        REACTION_QUALITY_MESSAGES[code] for code in results.get("response_quality", {}).get("warnings", [])
        if code in REACTION_QUALITY_MESSAGES
    ]
    quality_alert = (
        '<aside class="quality-alert" aria-label="Reaction quality alert">'
        + "".join(f"<p>{_esc(message)}</p>" for message in quality_messages)
        + "</aside>"
    ) if quality_messages else ""
    actions_html = _render_actions_tab(results, action_colors)
    segments_html = _render_segment_tab(results)
    attention_html = (
        _render_attention_tab(saliency_entries, plan, results["saliency"]["generated_after_reactions_utc"], run_dir)
        if saliency_entries else ""
    )
    if saliency_entries:
        results = {**results, "saliency": {**results["saliency"], "entries": [
            {key: value for key, value in entry.items() if not key.endswith("_path")}
            for entry in saliency_entries
        ]}}
    whatif_ripple_html = (
        f'<section id="tab-whatif-ripple" class="tab-panel" hidden>{_render_what_if_and_ripple_tab(results, action_colors)}</section>'
        if has_what_if_or_ripple
        else ""
    )

    # Filter options for Individual Reactions tab
    var_opts = ['<option value="all">All variants</option>'] + [
        f'<option value="{_esc(v["variant_id"])}">{_esc(v["label"])}</option>' for v in plan["variants"]
    ]
    scenario_filter = ""
    if len(plan["scenarios"]) > 1:
        scen_opts = ['<option value="all">All scenarios</option>'] + [
            f'<option value="{_esc(s["scenario_id"])}">{_esc(s["label"])}</option>' for s in plan["scenarios"]
        ]
        scenario_filter = (
            '<label class="filter-control"><span>Scenario</span>'
            f'<select id="rx-scenario">{"".join(scen_opts)}</select></label>'
        )
    seg_opts = ['<option value="all">All segments</option>'] + [
        f'<option value="{_esc(s["segment_id"])}">{_esc(s["name"])}</option>' for s in results["panel_summary"]["segments"]
    ]
    act_opts = ['<option value="all">All actions</option>'] + [
        f'<option value="{_esc(a["id"])}">{_esc(a["label"])}</option>' for a in actions
    ]

    embedded_payload = {
        "results": results,
        "plan": _shareable_plan(plan),
        "reactions_csv": _build_reactions_csv(results),
        "response_lookup": response_lookup,
        "round1_jsonl": r1_jsonl,
        "round2_jsonl": r2_jsonl,
    }

    mode_label = {
        "single_diagnostic": "Single-Asset Diagnostic (N=1)",
        "ab_comparison": f"A/B & Multi-Variant ({len(plan['variants'])} variants)",
        "what_if": f"What-If Scenario Study ({len(plan['scenarios'])} scenarios)",
    }.get(results["mode"], results["mode"])

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' fill='%23111111'/%3E%3Ccircle cx='16' cy='16' r='6' fill='%2393b4ff'/%3E%3C/svg%3E">
  <title>SoundingRoom · Content Simulator — {_esc(results['title'])}</title>
  <style>
    :root {{
      --ledger-ink: #111111;
      --paper-blue: #ffffff;
      --trace-blue: #555568;
      --valid-teal: #0000ee;
      --line-strong: #93b4ff;
      --surface-muted: #f1f4ff;
      --line: #d8dced;
      --review-amber: #9b671f;
      --invalid-red: #b64d57;
      --surface: #ffffff;
      --shadow: 0 8px 24px rgba(17, 17, 17, 0.06);
      --sans: "Public Sans", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --display: "DM Serif Display", Georgia, serif;
      --mono: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--paper-blue);
      color: var(--ledger-ink);
      font-family: var(--sans);
      font-size: var(--body);
      line-height: 1.55;
      text-rendering: optimizeLegibility;
    }}
    button, select, input {{ font: inherit; }}
    :focus-visible {{ outline: 3px solid var(--valid-teal); outline-offset: 2px; }}
    .shell {{ width: min(100% - 2rem, 1360px); margin-inline: auto; }}

    /* Header */
    .study-header {{
      background: var(--ledger-ink);
      color: #ffffff;
      padding: 1.5rem 0 20px;
    }}
    .header-grid {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) minmax(260px, 0.38fr);
      gap: 2rem;
      align-items: center;
    }}
    @media (max-width: 860px) {{
      .header-grid {{ grid-template-columns: 1fr; gap: 1.25rem; }}
    }}
    h1 {{
      margin: 0;
      font-family: var(--display);
      font-size: clamp(1.9rem, 3.6vw, 2.85rem);
      font-weight: 400;
      line-height: 1.06;
      letter-spacing: -0.02em;
    }}
    .decision-q {{
      margin: 12px 0 0;
      color: #d6dbf0;
      font-size: 0.95rem;
      max-width: 760px;
    }}
    .study-meta {{
      margin: 0;
      padding: 0;
      border-top: 1px solid #444458;
    }}
    .study-meta div {{
      display: grid;
      grid-template-columns: 6.8rem minmax(0, 1fr);
      gap: 0.75rem;
      padding: 8px 0;
      border-bottom: 1px solid #333344;
    }}
    .study-meta dt {{
      color: var(--line-strong);
      font-size: var(--small);
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}
    .study-meta dd {{ margin: 0; font-weight: 600; font-size: var(--small); }}

    /* Tabs */
    .tab-wrap {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(255, 255, 255, 0.96);
      border-bottom: 1px solid var(--line);
      backdrop-filter: blur(10px);
    }}
    .tabs {{
      display: flex;
      gap: 4px;
      overflow-x: auto;
      padding-top: 8px;
    }}
    .tab-button {{
      flex: 0 0 auto;
      border: 0;
      background: transparent;
      color: var(--trace-blue);
      padding: 12px 16px 12px;
      font-size: var(--small);
      font-weight: 600;
      cursor: pointer;
      border-bottom: 3px solid transparent;
      transition: color 0.15s, border-color 0.15s;
    }}
    .tab-button:hover {{ color: var(--ledger-ink); }}
    .tab-button[aria-selected="true"] {{
      color: var(--valid-teal);
      border-bottom-color: var(--valid-teal);
    }}

    /* Main Content */
    main {{ padding: 1.75rem 0 3.5rem; }}
    .tab-panel[hidden] {{ display: none; }}

    .hero-callout {{
      background: var(--surface-muted);
      border: 1px solid var(--line);
      border-radius: 5px;
      padding: 20px 1.5rem;
      margin-bottom: 24px;
    }}
    .hero-headline {{
      margin: 0 0 8px;
      font-family: var(--display);
      font-size: clamp(1.35rem, 2.2vw, 1.85rem);
      font-weight: 400;
      line-height: 1.18;
    }}
    .hero-takeaway {{ margin: 0 0 12px; color: var(--trace-blue); max-width: 820px; }}

    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 1rem;
      margin-bottom: 1.5rem;
    }}
    @media (max-width: 860px) {{ .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
    @media (max-width: 520px) {{ .kpi-grid {{ grid-template-columns: 1fr; }} }}
    .kpi-card {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 16px 20px;
      box-shadow: var(--shadow);
    }}
    .kpi-primary {{ border-color: var(--line-strong); background: linear-gradient(180deg, #ffffff 0%, #f8faff 100%); }}
    .kpi-label {{ font-size: var(--small); font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--trace-blue); }}
    .kpi-value {{ font-family: var(--display); font-size: 2.15rem; line-height: 1.1; margin: 4px 0 0.25rem; color: var(--ledger-ink); }}
    .kpi-neg {{ color: var(--invalid-red); }}
    .kpi-pos {{ color: var(--valid-teal); }}
    .kpi-neutral {{ color: var(--ledger-ink); }}
    .quality-alert {{ border-block: 1px solid var(--line); padding: .5rem 0; margin-block: 1rem; break-inside: avoid; }}
    .quality-alert p {{ margin: .25rem 0; }}
    .kpi-denom {{ font-family: var(--sans); font-size: 1rem; color: var(--trace-blue); }}
    .kpi-sub {{ font-size: var(--small); color: var(--trace-blue); }}

    .section-block {{ margin-bottom: 28px; }}
    .section-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 0.75rem;
      margin-bottom: 12px;
    }}
    .section-header h3, .panel-card h3 {{ margin: 0 0 0.75rem; font-size: var(--body); font-weight: 700; }}
    .section-header h3 {{ margin-bottom: 0; }}
    .section-note {{ font-size: var(--small); color: var(--trace-blue); }}

    .panel-card {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 1.25rem 20px;
      margin-bottom: 20px;
      box-shadow: var(--shadow);
    }}
    .card-winner {{ border: 1.5px solid var(--valid-teal); }}
    .card-top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; margin-bottom: 12px; }}
    .card-rank {{ font-size: var(--small); font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: var(--trace-blue); }}
    .card-top h3 {{ margin: 4px 0 0; }}

    .variant-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(310px, 1fr));
      gap: 1rem;
    }}
    .two-col {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
      margin-bottom: 20px;
    }}
    @media (max-width: 860px) {{ .two-col {{ grid-template-columns: 1fr; }} }}

    .badge-row, .chip-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
    .pill {{
      display: inline-block;
      padding: 4px 8px;
      border-radius: 999px;
      font-size: var(--small);
      font-weight: 700;
      white-space: nowrap;
    }}
    .pill-winner {{ background: var(--valid-teal); color: #ffffff; }}
    .pill-muted {{ background: var(--surface-muted); color: var(--trace-blue); border: 1px solid var(--line); }}
    .delta-pos {{ background: #e8f1ff; color: var(--valid-teal); border: 1px solid var(--line-strong); }}
    .delta-neg {{ background: #fdecef; color: var(--invalid-red); border: 1px solid #ebb8be; }}
    .delta-flat {{ background: #f2f3f7; color: var(--trace-blue); border: 1px solid var(--line); }}
    .pill-prio-high {{ background: #fdecef; color: var(--invalid-red); }}
    .pill-prio-medium {{ background: #fbf3e4; color: var(--review-amber); }}
    .pill-prio-low {{ background: var(--surface-muted); color: var(--trace-blue); }}
    .chip {{
      display: inline-block;
      padding: 4px 8px;
      border-radius: 6px;
      background: var(--surface-muted);
      border: 1px solid var(--line);
      font-size: var(--small);
    }}

    .metric-inline {{
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      font-size: var(--small);
      color: var(--trace-blue);
      margin-bottom: 0.75rem;
    }}
    .metric-inline strong {{ color: var(--ledger-ink); }}

    /* SVG Stacked Bars */
    .stacked-bar-svg {{
      display: block;
      width: 100%;
      height: 22px;
      border-radius: 6px;
      overflow: hidden;
      background: var(--surface-muted);
    }}
    .bar-row-block {{ margin-bottom: 16px; }}
    .bar-row-head {{ display: flex; justify-content: space-between; font-size: var(--small); margin-bottom: 4px; gap: 0.5rem; }}
    .legend-bar {{ display: flex; flex-wrap: wrap; gap: 12px; font-size: var(--small); color: var(--trace-blue); }}
    .legend-item {{ display: inline-flex; align-items: center; gap: 4px; }}
    .legend-swatch {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; vertical-align: middle; margin-right: 0.25rem; }}

    /* Dimension Bars */
    .dim-list {{ display: flex; flex-direction: column; gap: 12px; }}
    .dim-meta {{ display: flex; justify-content: space-between; font-size: var(--small); margin-bottom: 4px; }}
    .dim-score {{ font-weight: 700; font-family: var(--sans); font-size: var(--small); }}
    .dim-track {{ height: 9px; background: var(--surface-muted); border-radius: 999px; overflow: hidden; }}
    .dim-fill {{ height: 100%; border-radius: 999px; }}
    .bar-strong {{ background: var(--valid-teal); }}
    .bar-mid {{ background: var(--review-amber); }}
    .bar-weak {{ background: var(--invalid-red); }}

    /* Lists */
    .priority-list, .clean-list {{ list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 12px; }}
    .priority-item + .priority-item {{
      border-top: 1px solid var(--line);
      padding-top: 12px;
    }}
    .prio-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; margin-bottom: 4px; }}
    .prio-metric {{ margin-left: auto; font-family: var(--sans); font-size: var(--small); color: var(--trace-blue); }}
    .priority-item p {{ margin: 0; font-size: var(--small); }}
    .prio-impact {{ margin-top: 4px; font-size: var(--small); color: var(--trace-blue); }}
    .clean-list li {{ padding-left: 16px; position: relative; font-size: 0.9rem; }}
    .clean-list li::before {{ content: "·"; position: absolute; left: 0; color: var(--valid-teal); font-weight: 700; }}

    /* Tables */
    .table-wrap {{ overflow-x: auto; }}
    .data-table {{ width: 100%; border-collapse: collapse; font-size: var(--small); }}
    .data-table th, .data-table td {{
      padding: 8px 12px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: middle;
    }}
    .data-table th {{
      font-size: var(--small);
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--trace-blue);
      background: var(--surface-muted);
    }}
    .data-table .num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
    .muted {{ color: var(--trace-blue); font-size: var(--small); }}
    .pol-tag {{ font-size: var(--small); text-transform: uppercase; margin-left: 8px; color: var(--trace-blue); }}

    .inline-bar-cell {{ display: inline-flex; align-items: center; gap: 0.5rem; justify-content: flex-end; }}
    .mini-track {{ width: 72px; height: 8px; background: var(--surface-muted); border-radius: 999px; overflow: hidden; }}
    .mini-fill {{ height: 100%; background: var(--valid-teal); border-radius: 999px; }}

    .kpi-mini-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 0.75rem;
      margin: 12px 0;
    }}
    @media (max-width: 640px) {{ .kpi-mini-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
    .kpi-mini-grid > div {{
      background: var(--surface-muted);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px 0.75rem;
    }}
    .mini-num {{ display: block; font-size: 1.1rem; font-weight: 700; padding: 0; border: 0; background: transparent; }}
    .mini-lbl {{ display: block; font-size: var(--small); color: var(--trace-blue); }}

    /* Content preview */
    .content-preview {{
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px 1rem;
      margin-bottom: 12px;
      background: var(--surface);
    }}
    .content-preview summary, .rx-detail summary {{ cursor:pointer }}
    .content-preview-body {{ margin-top: 12px; border-top: 1px solid var(--line); padding-top: 12px; }}
    .report-key summary {{ font-weight:600 }}
    .report-key dl > div + div {{ margin-top:.625rem }}
    .report-key dt {{ font-weight:600 }}
    .report-key dd {{ margin:0; color:var(--slate) }}
    .meta-line {{ margin-bottom: 8px; font-size: var(--small); }}
    .copy-block {{
      white-space: pre-wrap;
      font-family: var(--sans);
      background: var(--surface-muted);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 12px;
      margin: 0.5rem 0;
      font-size: var(--small);
    }}
    .asset-figure {{ margin: 0.75rem 0 0; }}
    .asset-figure img {{ max-width: 100%; height: auto; border: 1px solid var(--line); border-radius: 6px; }}
    .asset-figure figcaption {{ font-size: var(--small); color: var(--trace-blue); margin-top: 0.25rem; }}

    /* Filters & Individual Reactions */
    .filter-bar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-end;
      gap: 12px;
      margin-bottom: 1rem;
    }}
    .filter-grid {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }}
    .filter-control {{ display: flex; flex-direction: column; gap: 0.25rem; font-size: var(--small); color: var(--trace-blue); font-weight: 600; }}
    .filter-control select, .filter-control input {{
      padding: 8px 12px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #ffffff;
      color: var(--ledger-ink);
      font-size: var(--small);
    }}
    .reaction-list {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr)); gap:16px; align-items:start }}
    .reaction-card {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 16px 20px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .rx-head {{ flex-wrap:wrap; display:flex; justify-content:space-between; align-items:flex-start; gap:.5rem }}
    .rx-detail summary {{ color:var(--slate); font-size:var(--small); margin-bottom:.5rem }}
    .rx-detail :is(p,blockquote,.rx-notes) {{ white-space:pre-wrap }}
    .rx-name {{ font-weight: 700; font-size: 0.94rem; }}
    .rx-meta {{ font-size: var(--small); color: var(--trace-blue); }}
    .rx-artifact {{
      margin: 0;
      padding: 12px 12px;
      background: var(--surface-muted);
      border-left: 3px solid var(--line-strong);
      border-radius: 0 6px 6px 0;
      font-size: var(--small);
      font-style: italic;
    }}
    .rx-summary {{ margin: 0; font-size: var(--small); color: var(--ledger-ink); }}
    .rx-notes {{ font-size: var(--small); color: var(--trace-blue); display: flex; flex-direction: column; gap: 0.25rem; }}
    .rx-r2 {{
      margin-top: 4px;
      padding-top: 0.5rem;
      border-top: 1px dashed var(--line-strong);
      font-size: var(--small);
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 8px 16px;
      border: 1px solid var(--valid-teal);
      border-radius: 7px;
      background: var(--valid-teal);
      color: #ffffff;
      font-size: var(--small);
      font-weight: 600;
      cursor: pointer;
    }}
    .btn-secondary {{ background: #ffffff; color: var(--valid-teal); }}
    .download-grid {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin-top: 12px; }}
    .site-footer {{
      border-top: 1px solid var(--line);
      padding: 20px 0 2rem;
      font-size: var(--small);
      color: var(--trace-blue);
    }}
    {soundingroom.stylesheet()}
    body .study-meta, body .study-meta div {{border-color:var(--line)}}
    body .study-meta dt,body .decision-q {{color:var(--slate)}}
    body .study-meta dt {{font: 600 var(--small)/1.5 var(--sans)}}
    body .decision-q {{font-size:1.12rem}}
    body .stacked-bar-svg {{border-radius:2px}}
    body .delta-pos {{color:var(--sage)}}
    body .delta-neg {{color:var(--crimson)}}
    body .delta-neutral {{color:var(--slate)}}
    body .pill.delta-neutral {{background:var(--surface-muted);border:1px solid var(--line)}}
    .tab-panel > *, .variant-grid > * {{min-width:0}}
    .attention-legend {{display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; font-size:var(--small)}}
    .attention-legend i {{width:7rem; height:.7rem; background:linear-gradient(90deg,#2257b5,#20a59a,#e7c443,#c7383e)}}
    .driver-table thead th {{white-space:normal}}
    .driver-table .scale-anchors td {{font-size:var(--small);color:var(--slate);padding-top:0}}
    .reaction-context {{display:flex;flex-wrap:wrap;gap:.4rem;margin:.5rem 0}}
    .reaction-context .pill {{white-space:normal;max-width:100%}}
    #rx-print-count {{display:none}}
    .attention-details {{ display:flex; flex-wrap:wrap; gap:.75rem 2rem; margin:0 0 1rem }}
    .attention-details dt {{ color:var(--slate); font-size:var(--small) }}
    .attention-details dd {{ margin:0; font-weight:600 }}
    .attention-pair {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1rem }}
    .attention-pair figure {{ margin:0; border:1px solid var(--line); background:var(--surface-muted) }}
    .attention-pair figcaption {{
      display:flex; justify-content:space-between; flex-wrap:wrap; gap:.25rem .75rem;
      padding:.625rem .75rem; border-bottom:1px solid var(--line)
    }}
    .attention-pair code {{ color:var(--slate); font-size:var(--small) }}
    .attention-pair img {{ display:block; width:100%; height:auto; print-color-adjust:exact }}
    @media print {{
      .data-table th,.data-table td {{padding:4px;font-size:8pt;white-space:normal}}
      .data-table {{table-layout:fixed}}
      .kpi-card,.priority-item {{break-inside:avoid}}
      .attention-intro,.attention-card,.attention-pair {{break-inside:avoid}}
      .attention-intro {{break-after:avoid}}
      .attention-pair figcaption {{display:grid;gap:0}}
      .attention-pair img {{max-height:145mm;object-fit:contain}}
      #tab-reactions .filter-bar {{display:block!important}}
      #tab-reactions :is(.filter-grid,#rx-count-label) {{display:none}}
      #rx-print-count {{display:inline}}
    }}
    @media(max-width:640px) {{
      .variant-grid,.filter-bar {{display:grid;grid-template-columns:100%}}
      .filter-grid {{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}}
      body .filter-bar :is(select,input) {{width:100%;min-width:0}}
    }}
    @media screen and (max-width:640px) {{
      .attention-pair {{grid-template-columns:minmax(0,1fr)}}
    }}
  </style>
</head>
<body>
  {soundingroom.masthead("04", "Content Simulator")}
  <header class="study-header">
    <div class="shell header-grid">
      <div>
        <span class="sim-badge" title="{_esc(SIMULATED_REMINDER)}">Simulated audience readout</span>
        <h1>{_esc(results['title'])}</h1>
        {f'<p class="decision-q">{_esc(results["decision_question"])}</p>' if results.get("decision_question") else ""}
      </div>
      <dl class="study-meta">
        <div><dt>Channel</dt><dd>{_esc(results['channel']['label'])}</dd></div>
        <div><dt>Mode</dt><dd>{_esc(mode_label)}</dd></div>
        <div><dt>Audience</dt><dd>{_esc(results['panel_summary']['panel_name'])}</dd></div>
        <div><dt>Panel Size</dt><dd>{results['panel_summary']['panel_size']} panelists ({results['panel_summary']['grounded_profile_count']} profiles · {_esc(results['panel_summary']['preset'])})</dd></div>
      </dl>
    </div>
  </header>

  <nav class="tab-wrap" aria-label="Simulation readout sections">
    <div class="shell tabs" role="tablist">
      {"".join(tab_buttons)}
    </div>
  </nav>

  <main class="shell">
    <section id="tab-summary" class="tab-panel">{quality_alert}{summary_html}</section>
    <section id="tab-actions" class="tab-panel" hidden>{actions_html}</section>
    <section id="tab-segments" class="tab-panel" hidden>{segments_html}</section>
    {whatif_ripple_html}
    {attention_html}
    <section id="tab-reactions" class="tab-panel" hidden>
      <div class="panel-card">
        <div class="filter-bar">
          <div>
            <h3>Individual Simulated Reactions</h3>
            <span class="section-note" id="rx-count-label">Showing all reactions</span>
            <span class="section-note" id="rx-print-count">{len(results["reactions"])} panelist responses</span>
          </div>
          <div class="filter-grid">
            <label class="filter-control"><span>Variant</span><select id="rx-variant">{"".join(var_opts)}</select></label>
            {scenario_filter}
            <label class="filter-control"><span>Segment</span><select id="rx-segment">{"".join(seg_opts)}</select></label>
            <label class="filter-control"><span>Action</span><select id="rx-action">{"".join(act_opts)}</select></label>
            <label class="filter-control"><span>Search</span><input id="rx-search" type="search" placeholder="Filter quote or objection..."></label>
            <button class="btn btn-secondary" type="button" id="rx-toggle" aria-controls="rx-list">Collapse all</button>
          </div>
        </div>
        <div id="rx-list" class="reaction-list"></div>
      </div>
    </section>
    <section id="tab-downloads" class="tab-panel" hidden>
      <div class="panel-card">
        <h3>Source Exports &amp; Lineage</h3>
        <p class="section-note">All files below are embedded directly in this self-contained readout for offline archiving or downstream analysis.</p>
        <div class="download-grid">
          <button class="btn" type="button" data-dl="results">Download simulation-results.json</button>
          <button class="btn btn-secondary" type="button" data-dl="plan">Download simulation-plan-summary.json</button>
          <button class="btn btn-secondary" type="button" data-dl="csv">Download reactions.csv</button>
          <button class="btn btn-secondary" type="button" data-dl="r1">Download round1-responses.jsonl</button>
          {'<button class="btn btn-secondary" type="button" data-dl="lookup">Download response-lookup.json</button>' if any(response_lookup["rounds"].values()) else ''}
          {'<button class="btn btn-secondary" type="button" data-dl="r2">Download round2-responses.jsonl</button>' if r2_jsonl else ''}
        </div>
      </div>
    </section>
  </main>

  <footer class="shell site-footer">
    SoundingRoom · Content Simulator by Creative Instruments · Generated {_esc(_format_report_date(results["generated_at"]))}
  </footer>

  <script id="soundingroom-data" type="application/json">{_safe_json_for_script(embedded_payload)}</script>
  <script>
  (function() {{
    const payload = JSON.parse(document.getElementById("soundingroom-data").textContent);
    const results = payload.results;

    // Tab switching
    const tabs = Array.from(document.querySelectorAll(".tab-button"));
    const panels = Array.from(document.querySelectorAll(".tab-panel"));
    function activateTab(tabId) {{
      tabs.forEach(btn => {{
        const active = btn.dataset.tab === tabId;
        btn.setAttribute("aria-selected", active ? "true" : "false");
        btn.tabIndex = active ? 0 : -1;
      }});
      panels.forEach(panel => {{
        panel.hidden = panel.id !== "tab-" + tabId;
      }});
    }}
    tabs.forEach((btn, index) => {{
      const panel = document.getElementById("tab-" + btn.dataset.tab);
      btn.id = "control-" + btn.dataset.tab;
      btn.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", btn.id);
      panel.tabIndex = 0;
      btn.addEventListener("click", () => {{
        activateTab(btn.dataset.tab);
        btn.scrollIntoView({{block:"nearest",inline:"nearest"}});
      }});
      btn.addEventListener("keydown", event => {{
        const next = {{ArrowRight: (index + 1) % tabs.length,
          ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1}}[event.key];
        if (!Number.isInteger(next)) return;
        event.preventDefault();
        activateTab(tabs[next].dataset.tab);
        tabs[next].focus({{preventScroll:true}});
        tabs[next].scrollIntoView({{block:"nearest",inline:"nearest"}});
      }});
    }});
    activateTab("summary");
    document.querySelectorAll("[data-open-attention]").forEach(link => {{
      link.addEventListener("click", event => {{
        event.preventDefault();
        activateTab("attention");
        tabs.find(tab => tab.dataset.tab === "attention")?.focus();
      }});
    }});

    // Segment filter on Segment Breakdown tab
    const segFilter = document.getElementById("segment-tab-filter");
    if (segFilter) {{
      segFilter.addEventListener("change", () => {{
        const val = segFilter.value;
        document.querySelectorAll(".segment-row").forEach(row => {{
          row.style.display = (val === "all" || row.dataset.segmentId === val) ? "" : "none";
        }});
      }});
    }}

    // Individual reactions renderer (strict DOM textContent, zero innerHTML)
    const rxList = document.getElementById("rx-list");
    const rxCount = document.getElementById("rx-count-label");
    const fVar = document.getElementById("rx-variant");
    const fScen = document.getElementById("rx-scenario");
    const fSeg = document.getElementById("rx-segment");
    const fAct = document.getElementById("rx-action");
    const fSearch = document.getElementById("rx-search");
    const rxToggle = document.getElementById("rx-toggle");
    let reactionsExpanded = true;
    const panelistNumbers = new Map();
    for (const reaction of results.reactions || []) {{
      if (!panelistNumbers.has(reaction.panelist_id)) {{
        panelistNumbers.set(reaction.panelist_id, panelistNumbers.size + 1);
      }}
    }}

    function el(tag, cls, text) {{
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    }}

    function polClass(pol) {{
      if (pol === "primary_goal") return "pill pill-winner";
      if (pol === "positive") return "pill delta-pos";
      if (pol === "negative") return "pill delta-neg";
      return "pill pill-muted";
    }}

    function updateReactionToggle() {{
      const details = rxList.querySelectorAll(".rx-detail");
      rxToggle.disabled = details.length === 0;
      rxToggle.textContent = rxList.querySelector(".rx-detail[open]") ? "Collapse all" : "Expand all";
    }}

    rxToggle.addEventListener("click", () => {{
      reactionsExpanded = !rxList.querySelector(".rx-detail[open]");
      rxList.querySelectorAll(".rx-detail").forEach(detail => {{ detail.open = reactionsExpanded; }});
      updateReactionToggle();
    }});

    function renderReactions(forceAll = false) {{
      const q = (fSearch.value || "").trim().toLowerCase();
      const matched = (results.reactions || []).filter(rx => {{
        if (forceAll === true) return true;
        if (fVar.value !== "all" && rx.variant_id !== fVar.value) return false;
        if (fScen && fScen.value !== "all" && rx.scenario_id !== fScen.value) return false;
        if (fSeg.value !== "all" && rx.segment_id !== fSeg.value) return false;
        if (fAct.value !== "all" && rx.action !== fAct.value) return false;
        if (q) {{
          const hay = [rx.display_name, rx.segment_name, rx.artifact_text, rx.reaction_summary,
            rx.top_objection, rx.top_tip, rx.round2?.round2_artifact_text, rx.round2?.social_influence_note].join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      rxCount.textContent = "Showing " + matched.length + " of " + (results.reactions || []).length + " reactions";
      rxList.textContent = "";

      if (!matched.length) {{
        rxList.appendChild(el("p", "muted", "No reactions match the selected filters."));
        updateReactionToggle();
        return;
      }}

      matched.forEach(rx => {{
        const card = el("article", "reaction-card");
        const head = el("div", "rx-head");
        const who = el("div");
        who.appendChild(el("div", "rx-name", rx.display_name));
        const contextLabel = [`Panelist ${{panelistNumbers.get(rx.panelist_id)}}`, rx.segment_name, rx.variant_label];
        if (fScen) contextLabel.push(rx.scenario_label);
        who.appendChild(el("div", "rx-meta", contextLabel.join(" · ")));
        head.appendChild(who);
        head.appendChild(el("span", polClass(rx.action_polarity), rx.action_label));
        card.appendChild(head);

        const detail = el("details", "rx-detail");
        detail.open = forceAll === true || reactionsExpanded;
        detail.addEventListener("toggle", updateReactionToggle);
        detail.appendChild(el("summary", "", "Full reaction"));
        detail.appendChild(el("blockquote", "rx-artifact", "“" + rx.artifact_text + "”"));
        const context = el("div", "reaction-context");
        Object.values(rx.situational_modifiers || {{}}).forEach(value => {{
          const brief = String(value).split(" — ")[0]
            .replace("Can greenlight or take the first step solo", "Can act independently")
            .replace("Needs something easy to forward and defend to a co-founder, CFO, or peer", "Needs internal buy-in");
          const tag = el("span", "pill pill-muted", brief);
          tag.title = String(value);
          context.appendChild(tag);
        }});
        if (context.childElementCount) detail.appendChild(context);
        const firstSentence = rx.artifact_text.match(/^.*?[.!?](?=\\s|$)/)?.[0] || rx.artifact_text;
        const normalize = value => String(value).trim().replace(/[.!?]+$/, "").toLowerCase();
        if (normalize(firstSentence) !== normalize(rx.reaction_summary) &&
            normalize(rx.artifact_text) !== normalize(rx.reaction_summary)) {{
          detail.appendChild(el("p", "rx-summary", rx.reaction_summary));
        }}

        const notes = el("div", "rx-notes");
        if (rx.top_objection) notes.appendChild(el("div", "", "Objection: " + rx.top_objection));
        if (rx.top_tip) notes.appendChild(el("div", "", "Tip: " + rx.top_tip));
        if (notes.childElementCount) detail.appendChild(notes);

        if (rx.round2) {{
          const r2 = el("div", "rx-r2");
          const shift = rx.round2.deterministic_shift.replaceAll("_", " ");
          r2.appendChild(el("strong", "", "Public Ripple · " + rx.round2.round2_action_label + " · " + shift));
          if (rx.round2.round2_artifact_text) {{
            r2.appendChild(el("blockquote", "rx-artifact", "“" + rx.round2.round2_artifact_text + "”"));
          }}
          if (rx.round2.social_influence_note) {{
            r2.appendChild(el("p", "rx-summary", rx.round2.social_influence_note));
          }}
          detail.appendChild(r2);
        }}
        card.appendChild(detail);
        rxList.appendChild(card);
      }});
      updateReactionToggle();
    }}

    [fVar, fScen, fSeg, fAct].forEach(sel => sel && sel.addEventListener("change", renderReactions));
    if (fSearch) fSearch.addEventListener("input", renderReactions);
    renderReactions();

    let closedForPrint = [];
    let screenReactions = null;
    window.addEventListener("beforeprint", () => {{
      if (screenReactions === null) {{
        screenReactions = {{nodes: Array.from(rxList.childNodes), count: rxCount.textContent}};
        renderReactions(true);
      }}
      closedForPrint = Array.from(document.querySelectorAll(".tested-draft:not([open])"));
      closedForPrint.forEach(detail => {{ detail.open = true; }});
    }});
    window.addEventListener("afterprint", () => {{
      closedForPrint.forEach(detail => {{ detail.open = false; }});
      closedForPrint = [];
      if (screenReactions !== null) {{
        rxList.replaceChildren(...screenReactions.nodes);
        rxCount.textContent = screenReactions.count;
        screenReactions = null;
        updateReactionToggle();
      }}
    }});

    // Offline Blob downloads
    function triggerDownload(filename, content, mime) {{
      const blob = new Blob([content], {{ type: mime }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }}

    document.querySelectorAll("[data-dl]").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const kind = btn.dataset.dl;
        if (kind === "results") triggerDownload("simulation-results.json", JSON.stringify(payload.results, null, 2), "application/json");
        else if (kind === "plan") triggerDownload("simulation-plan-summary.json", JSON.stringify(payload.plan, null, 2), "application/json");
        else if (kind === "csv") triggerDownload("reactions.csv", payload.reactions_csv, "text/csv;charset=utf-8");
        else if (kind === "lookup") triggerDownload("response-lookup.json", JSON.stringify(payload.response_lookup, null, 2), "application/json");
        else if (kind === "r1") triggerDownload("round1-responses.jsonl", payload.round1_jsonl, "application/x-ndjson");
        else if (kind === "r2") triggerDownload("round2-responses.jsonl", payload.round2_jsonl, "application/x-ndjson");
      }});
    }});
  }})();
  </script>
</body>
</html>
"""

    html_doc = _hashed_script_policy(html_doc)
    target = output_path or (run_dir / "simulation-readout.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_doc, encoding="utf-8")
    return html_doc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render a self-contained HTML readout for SoundingRoom Content Simulator."
    )
    parser.add_argument("--run-dir", type=Path, required=True, help="Run directory containing simulation-results.json")
    parser.add_argument("--output", type=Path, help="Output HTML file path (defaults to <run-dir>/simulation-readout.html)")
    args = parser.parse_args(argv)

    try:
        out_path = args.output or (args.run_dir / "simulation-readout.html")
        render_simulation_html(args.run_dir, output_path=out_path)
        print(f"Rendered SoundingRoom Content Simulator HTML readout -> {out_path}")
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError, StopIteration) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
