#!/usr/bin/env python3
"""Render a standalone SoundingRoom Crisis Simulator HTML report."""

import argparse
import base64
import csv
from hashlib import sha256
from html import escape
import io
import json
from pathlib import Path
import sys


_SKILLS = str(Path(__file__).resolve().parents[2])
if _SKILLS not in sys.path:
    sys.path.insert(0, _SKILLS)
import soundingroom_chrome as soundingroom  # noqa: E402

import crisis_game_master as crisis

TABS = (
    ("brief", "Executive Brief"),
    ("matrix", "Stakeholder Matrix"),
    ("statements", "Statement Showdown & Screenshot-Dunk Flags"),
    ("wave", "Second-Wave Ripple & Press Q&As"),
    ("timeline", "Escalation Timeline"),
    ("individual-responses", "Individual Responses"),
    ("downloads", "Downloads"),
)
GROUP_LABELS = {
    "affected_customers": "Affected customers",
    "skeptical_journalists": "Skeptical journalists",
    "vocal_critics": "Vocal critics",
    "loyal_advocates": "Loyal advocates",
    "employees_internal": "Employees",
    "partners_or_regulators": "Partners or regulators",
}
FLAG_LABELS = {"evasive_pr": "Evasive corporate PR", "screenshot_dunk": "Screenshot-dunk risk"}
SIGNAL_LABELS = {"criticism": "Criticism", "quote_post": "Quote-post", "press_question": "Press question"}
STAGE_LABELS = ("Baseline", "After response", "Second-wave ripple")
ACTION_LABELS = dict(zip(crisis.ACTIONS, (
    "Escalate publicly", "Churn or boycott", "Wait skeptically", "Ask tough questions",
    "Stay neutral or reassured", "Defend the brand",
)))
READOUT_KEY = """
<details class="report-key">
<summary>How to read this report</summary>
<dl>
<div><dt>3 rehearsal stages</dt><dd><strong>Stage 1 · Baseline</strong> is when stakeholders first hear
about the incident, <strong>Stage 2 · After response</strong> is when they read your draft if it's
addressed to them, and <strong>Stage 3 · Second-wave ripple</strong> is when they see early press and social reactions.</dd></div>
<div><dt>Baseline vs. after response (%)</dt><dd>These percentages show the share of the same recipients
who would escalate publicly, leave, or boycott before and after reading each draft, so a negative change means less backlash.</dd></div>
<div><dt>Screenshot-dunk flags</dt><dd>These are exact phrases from your draft that panelists said
they would screenshot, mock, or use against you publicly.</dd></div>
</dl>
</details>"""
STYLES = """
:root {
  --ledger-ink: #111111; --paper-blue: #ffffff; --trace-blue: #555568;
  --valid-teal: #0000ee; --line-strong: #93b4ff; --surface-muted: #f1f4ff;
  --line: #d8dced; --review-amber: #9b671f; --invalid-red: #b64d57;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper-blue); color: var(--ledger-ink);
       font: 1rem/1.55 "Public Sans", system-ui, sans-serif; }
header, main, footer { width: min(76rem, calc(100% - 3rem)); margin-inline: auto; }
.byline, .meta, .muted, caption, small { color: var(--trace-blue); }
.hero { padding: 2rem 0 2.25rem; }
.eyebrow { display: block; margin: 0 0 8px; font-size: .78rem; font-weight: 700;
           text-transform: uppercase; letter-spacing: .09em; color: var(--trace-blue); }
h1, h2, h3 { line-height: 1.11; margin: 0 0 12px; overflow-wrap: anywhere; }
h1, h2 { font-family: "DM Serif Display", Georgia, serif; font-weight: 400; }
h1 { font-size: clamp(2.7rem, 7vw, 6rem); letter-spacing: -.015em; max-width: 21ch; }
h2 { font-size: clamp(1.9rem, 4vw, 3.05rem); letter-spacing: -.02em; }
h3 { font-size: 1.25rem; }
p { margin: 0 0 1rem; }
.meta { display: flex; flex-wrap: wrap; gap: 8px 1rem; align-items: center; }
.badge { background: var(--surface-muted); border: 1px solid var(--line);
         border-radius: 999px; padding: .25rem .75rem; font-size: .82rem; }
.engine { font-size: .88rem; }
nav { display: flex; gap: .5rem; flex-wrap: wrap; border-block: 1px solid var(--line-strong);
      padding: 8px 0; }
nav a { text-decoration: none; color: var(--trace-blue); padding: 8px 12px;
        border-radius: .2rem; font-size: .88rem; font-weight: 600; }
nav a[aria-selected=true], nav a:hover { color: var(--valid-teal); background: var(--surface-muted); }
:focus-visible { outline: 2px solid var(--valid-teal); outline-offset: 3px; }
section { padding: 24px 0; }
[hidden] { display: none !important; }
.lede { font-size: clamp(1.03rem, 2vw, 1.23rem); max-width: 72ch; white-space: pre-wrap; }
.grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,17rem),1fr));
        gap: 1rem; margin: 16px 0 28px; }
.card { padding: 1.25rem; background: var(--surface-muted); border-top: 2px solid var(--line-strong);
        overflow-wrap: anywhere; }
.kpi { font: 2.35rem/1.16 "DM Serif Display", Georgia, serif; display: block; }
.lower { color: var(--valid-teal); }
.higher { color: var(--invalid-red); }
.dry { color: var(--review-amber); font-weight: 700; margin-top: 8px; }
.row { padding: 12px 0; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
.row p:last-child, .card p:last-child { margin-bottom: 0; }
.flatlist { list-style: none; padding-left: 0; margin: .5rem 0 1.5rem; }
.count { font-weight: 700; }
.bar { width: 7rem; height: .5rem; margin-right: .5rem; vertical-align: .1rem; }
.bar rect:first-child { fill: var(--line); }
.bar rect:last-child { fill: var(--invalid-red); }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; margin-bottom: 1rem; text-align: left; }
th, td { padding: 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: .85rem; background: var(--surface-muted); }
select, input[type=search] { color: inherit; background: var(--paper-blue); border: 1px solid var(--line-strong);
         border-radius: .25rem; padding: 8px 12px; font: inherit; }
label { display: inline-flex; align-items: center; flex-wrap: wrap; gap: .5rem; margin-bottom: 1rem; }
.meter-line { display: block; white-space: nowrap; }
.branch { margin-top: 24px; }
.flag { color: var(--review-amber); }
.flag q { color: var(--ledger-ink); white-space: pre-wrap; }
.report-key { border-block: 1px solid var(--line); padding-block: 16px; margin-bottom: 24px; }
.report-key dl, .report-key dd { margin: 0; }
.report-key dl > div + div { margin-top: 8px; }
.report-key dt { font-weight: 700; }
.verbatim { white-space: pre-wrap; overflow-wrap: anywhere; }
.draft-copy { margin-bottom: 20px; }
.draft-copy mark { background: color-mix(in srgb, var(--signal-red) 24%, var(--paper));
                   color: var(--ink); print-color-adjust: exact; }
.draft-flags { margin-bottom: 0; }
.draft-flags li + li { margin-top: 4px; }
.response-controls { display: flex; flex-wrap: wrap; align-items: end; gap: 12px 20px; }
.response-controls label { display: flex; flex-direction: column; align-items: start; margin: 0; min-width: 0; }
.response-controls input { max-width: 100%; min-height: 42px; }
.response-controls select { width: 100%; }
#response-status { margin: 12px 0; }
.response-card + .response-card { margin-top: 12px; }
.response-card .meta { margin-bottom: 12px; }
.response-card .verbatim + .verbatim { margin-top: 12px; }
details { margin-top: .5rem; }
summary { cursor: pointer; color: var(--valid-teal); }
a { color: var(--valid-teal); }
footer { border-top: 1px solid var(--line-strong); padding: 20px 0 2rem; font-size: .84rem; }
footer pre { font: .875rem/1.4 var(--mono); }
@media(max-width: 37rem) {
  header, main, footer { width: calc(100% - 1.5rem); }
  th, td { padding: 8px; }
  nav a { flex: 1 1 9rem; }
}
@media print {
  nav, label, #downloads, .response-controls, #response-status { display: none !important; }
  section[hidden] { display: block !important; }
  section { padding: 1rem 0; }
  .hero { padding: 1rem 0; }
  .row, .card, tr { break-inside: avoid; }
  #individual-responses .response-card[hidden], #matrix tr[hidden] { display: revert !important; }
  .report-key, .response-card, .draft-card { break-inside: auto; }
  body .response-card, body .draft-card { padding: 12px; }
  body .response-card blockquote { break-inside: auto; font-size: 12pt; }
  .draft-grid { display: block; }
  .draft-card + .draft-card { margin-top: 12px; }
}
"""
SCRIPT = """
const tabs = Array.from(document.querySelectorAll('nav a'));
const panels = tabs.map(tab => document.getElementById(tab.hash.slice(1)));
const nav = document.querySelector('nav');
nav.setAttribute('role', 'tablist');
function show(index, focus = false) {
  tabs.forEach((tab, i) => {
    tab.setAttribute('aria-selected', String(i === index));
    tab.tabIndex = i === index ? 0 : -1;
    panels[i].hidden = i !== index;
  });
  if (focus) tabs[index].focus();
}
tabs.forEach((tab, index) => {
  tab.id = 'tab-' + index;
  tab.setAttribute('role', 'tab');
  tab.setAttribute('aria-controls', panels[index].id);
  panels[index].setAttribute('role', 'tabpanel');
  panels[index].setAttribute('aria-labelledby', tab.id);
  panels[index].tabIndex = 0;
  tab.addEventListener('click', event => {
    event.preventDefault();
    show(index, true);
  });
  tab.addEventListener('keydown', event => {
    const offsets = {ArrowRight: 1, ArrowLeft: -1};
    let next;
    if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = tabs.length - 1;
    else if (event.key in offsets) next = (index + offsets[event.key] + tabs.length) % tabs.length;
    else return;
    event.preventDefault();
    show(next, true);
  });
});
show(Math.max(0, panels.findIndex(panel => '#' + panel.id === window.location.hash)));
const filter = document.getElementById('stakeholder-filter');
const rows = Array.from(document.querySelectorAll('[data-stakeholder]'));
filter.parentElement.hidden = false;
filter.addEventListener('change', () => {
  let count = 0;
  rows.forEach(row => {
    row.hidden = Boolean(filter.value && filter.value !== row.dataset.stakeholder);
    if (!row.hidden) count += 1;
  });
  document.getElementById('filter-status').textContent = count + ' rows';
});
const stageFilter = document.getElementById('response-stage');
if (stageFilter) {
  const groupFilter = document.getElementById('response-group');
  const draftFilter = document.getElementById('response-draft');
  const search = document.getElementById('response-search');
  const status = document.getElementById('response-status');
  const cards = Array.from(document.querySelectorAll('.response-card'), card => ({
    card, text: card.textContent.toLocaleLowerCase()
  }));
  function filterResponses() {
    const stage = stageFilter.value;
    const baselineOnly = stage === '1';
    draftFilter.parentElement.hidden = baselineOnly;
    if (baselineOnly) draftFilter.value = '';
    const query = search.value.trim().toLocaleLowerCase();
    let count = 0;
    for (const {card, text} of cards) {
      card.hidden = Boolean(
        (stage && card.dataset.stage !== stage) ||
        (groupFilter.value && card.dataset.group !== groupFilter.value) ||
        (draftFilter.value && card.dataset.draft !== draftFilter.value) ||
        (query && !text.includes(query))
      );
      if (!card.hidden) count += 1;
    }
    status.textContent = count
      ? count + ' of ' + cards.length + ' responses shown'
      : 'No responses match these filters.';
  }
  for (const select of [stageFilter, groupFilter, draftFilter]) {
    select.addEventListener('change', filterResponses);
  }
  search.addEventListener('input', filterResponses);
  document.querySelector('.response-controls').hidden = false;
  filterResponses();
}
"""


def h(value):
    return escape(str(value), quote=True)


_NUMERIC_KEYS = frozenset({
    "respondents", "elevated", "count", "stakeholders",
    "planned_calls", "response_delta_pp", "second_wave_delta_pp", "stage",
})


def number(value, label="value"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    return value


def require_report_numbers(value, label="report"):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _NUMERIC_KEYS and item is not None:
                number(item, f"{label}.{key}")
            if key == "exposed" and item is not None and not isinstance(item, bool):
                number(item, f"{label}.{key}")
            if key in {"stances", "actions", "groups", "group_counts"} and isinstance(item, dict):
                for nested_key, nested in item.items():
                    if nested is not None and not isinstance(nested, (dict, list)):
                        number(nested, f"{label}.{key}.{nested_key}")
            require_report_numbers(item, f"{label}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            require_report_numbers(item, f"{label}[{index}]")


def spreadsheet_value(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else text


def group_name(group):
    return GROUP_LABELS.get(group, group.replace("_", " ").replace("-", " ").capitalize())


def stage_name(stage):
    return STAGE_LABELS[stage - 1]


def percent(summary):
    return round(crisis.rate(summary))


def risk_count(summary):
    return f'{summary["elevated"]} of {summary["respondents"]} ({percent(summary)}%)'


def risk_meter(summary):
    amount = percent(summary)
    return (f'<span class="meter-line" style="--risk:{amount * .22:.1f}%"><svg class="bar" viewBox="0 0 100 8" aria-hidden="true" '
            f'focusable="false"><rect width="100" height="8" rx="4"/>'
            f'<rect width="{amount}" height="8" rx="4"/></svg>'
            f'{risk_count(summary)}</span>')


def delta(value, before, after):
    style = "higher" if value > 0 else ("lower" if value < 0 else "")
    unit = f"{risk_count(before)} → {risk_count(after)}"
    if min(before["respondents"], after["respondents"]) >= 20:
        unit = f"{value:+.1f} pp · {unit}"
    width = min(abs(value), 100) / 2
    start = 50 - width if value < 0 else 50
    return (f'<span class="{style}">{unit}<svg class="change" viewBox="0 0 100 12" aria-hidden="true">'
            f'<path d="M0 6H100 M50 0V12" stroke="#aaa69d"/>'
            f'<rect x="{start}" y="2" width="{width}" height="8" fill="currentColor"/></svg></span>')


def ranks(entries, empty, denominator=None, label="panelist"):
    if not entries:
        return f'<p class="muted">{empty}</p>'
    items = []
    for row in entries[:8]:
        count = row["count"]
        base = f" of {denominator}" if denominator is not None else ""
        noun = label if count == 1 and denominator in {None, 1} else f"{label}s"
        items.append(f'<li class="row">{h(row["text"])} <small>· {count}{base} {noun}</small></li>')
    return f'<ul class="flatlist">{"".join(items)}</ul>'


def group_counts(groups):
    return " · ".join(f"{h(group_name(group))} ({count})" for group, count in groups.items())


def audience_label(audience):
    if audience == "public":
        return "Public"
    return ", ".join(group_name(group) for group in audience)


def remaining_risks(report, variants):
    cards = []
    for variant in variants:
        groups = []
        for row in report["matrix"]:
            if row["stage"] != 3 or row["variant_id"] != variant["id"]:
                continue
            cautious = {name: count for name, count in row["stances"].items()
                        if name in {"negative", "mixed"} and count}
            if cautious:
                detail = ", ".join(
                    f"{count} {'skeptical' if name == 'negative' and row['group'] == 'skeptical_journalists' else name}"
                    for name, count in cautious.items()
                )
                group = "journalists" if row["group"] == "skeptical_journalists" else group_name(row["group"]).lower()
                groups.append(f'<li>{sum(cautious.values())} of {row["respondents"]} {h(group)} · {h(detail)}</li>')
        questions = "".join(f'<li>{h(item["question"])}</li>' for item in variant["questions"][:3])
        stance_list = f'<h4>Still skeptical or mixed</h4><ul>{"".join(groups)}</ul>' if groups else ""
        questions_list = f'<h4>Top unanswered questions</h4><ul>{questions}</ul>' if questions else ""
        if stance_list or questions_list:
            cards.append(
                f'<article class="card"><h3>{h(variant["label"])}</h3>'
                f'<p>Second wave · {risk_count(variant["second_wave"])} elevated</p>'
                f'{stance_list}{questions_list}</article>'
            )
    return f'<h3>Risks still open after the second wave</h3><div class="grid">{"".join(cards)}</div>' if cards else ""


def executive(report):
    baseline = report["baseline"]
    variants = report["variants"]
    plan = report["plan"]
    comparable = len({frozenset(d["audience"]) if isinstance(d["audience"], list) else "public"
                      for d in variants}) == 1
    leaders = variants
    if len(variants) > 1 and comparable:
        minimum = min(v["response_delta_pp"] for v in variants)
        leaders = [v for v in variants if v["response_delta_pp"] == minimum]
        top = [v["label"] for v in leaders]
        lead = leaders[0]
        before, after = risk_count(lead["baseline"]), risk_count(lead["response"])
        names = ", ".join(top)
        if minimum < 0:
            insight = f"{names} cut elevated backlash from {before} to {after}."
        elif minimum > 0:
            insight = f"{names} had the smallest increase in elevated backlash, from {before} to {after}."
        else:
            insight = f"Elevated backlash held steady after {names}, at {after}."
    elif len(variants) > 1:
        insight = "The drafts have different recipients. Compare each with its own incident baseline."
    else:
        only = variants[0]
        insight = f'{only["label"]} shifted elevated reactions from {risk_count(only["baseline"])} to {risk_count(only["response"])}.'
    return f"""
<h2>Executive Brief</h2>
<h3>What happened</h3>
<p class="lede">{h(report["public_incident"])}</p>
<div class="grid brief-summary">
 <div class="card"><span class="eyebrow">Incident breaks</span>
 <strong>{risk_count(baseline)}</strong><p>Elevated reactions</p></div>
 <div class="card"><span class="eyebrow">Panel</span><strong>{plan["stakeholders"]} panelists</strong>
 <p>{len(report.get("reactions", [])) or plan["planned_calls"]} reactions across 3 stages · {len(variants)} {'draft' if len(variants) == 1 else 'drafts'} tested</p></div>
 <div class="card"><span class="eyebrow">Response test</span><p>{h(insight)}</p></div>
</div>
{remaining_risks(report, leaders)}
{READOUT_KEY}
<p class="muted">Elevated reactions include public escalation and churn or boycott.</p>
<div class="grid">
 <div><h3>Headlines at first exposure</h3>{ranks(baseline["headlines"], "No journalist headlines recorded.", plan["group_counts"].get("skeptical_journalists"), "journalist")}</div>
 <div><h3>Likely pile-on angles</h3>{ranks(baseline["pile_on_angles"], "No pile-on angles recorded.")}</div>
</div>"""


def matrix(report, labels):
    options = "".join(
        f'<option value="{h(group)}">{h(group_name(group))}</option>'
        for group in sorted(report["plan"]["group_counts"])
    )

    def distribution(counts, action_labels=False):
        return "<br>".join(
            f'{h(ACTION_LABELS[key] if action_labels else key.replace("_", " ").capitalize())} <strong>{value}</strong>'
            for key, value in counts.items() if value
        )

    rows = "".join(
        f'<tr data-stakeholder="{h(row["group"])}"><td>{h(group_name(row["group"]))}</td>'
        f'<td>{h(stage_name(row["stage"]))}<br><small>{h(labels[row["variant_id"]])}</small></td>'
        f'<td>{row["respondents"]}</td><td>{row["exposed"] if row["stage"] != 1 else "—"}</td>'
        f'<td>{risk_meter(row)}</td><td>{distribution(row["stances"])}</td>'
        f'<td>{distribution(row["actions"], action_labels=True)}</td></tr>'
        for row in report["matrix"]
    )
    return f"""
<h2>Stakeholder Matrix</h2>
<label hidden>Stakeholder group
<select id="stakeholder-filter"><option value="">All groups</option>{options}</select>
<span id="filter-status" role="status"></span></label>
<div class="table-wrap" role="region" aria-label="Stakeholder results" tabindex="0">
<table><thead><tr><th scope="col">Stakeholder group</th><th scope="col">Stage and draft</th>
<th scope="col">Panelists</th><th scope="col">Saw draft</th><th scope="col">Elevated</th>
<th scope="col">Stance</th><th scope="col">Action</th></tr></thead><tbody>{rows}</tbody></table></div>"""


def statements(report):
    rows, flags = [], []
    for variant in report["variants"]:
        audience = audience_label(variant["audience"])
        rows.append(
            f'<tr><td><strong>{h(variant["label"])}</strong><br><small>'
            f'{h(variant["kind"].replace("_", " ").capitalize())} · {h(audience)}</small></td>'
            f'<td>{risk_meter(variant["baseline"])}</td><td>{risk_meter(variant["response"])}</td>'
            f'<td>{delta(variant["response_delta_pp"], variant["baseline"], variant["response"])}</td><td>{risk_meter(variant["second_wave"])}</td>'
            f'<td>{delta(variant["second_wave_delta_pp"], variant["response"], variant["second_wave"])}</td></tr>'
        )
        flagged = []
        for row in variant["flags"]:
            reasons = "".join(f'<li>{h(reason)}</li>' for reason in row["reasons"])
            flagged.append(
                f'<li class="row flag"><q>{h(row["line"])}</q>'
                f'<p>{h(FLAG_LABELS[row["kind"]])} · {row["count"]} panelists<br>'
                f'<small>{group_counts(row["groups"])}</small></p>'
                f'<ul class="draft-flags">{reasons}</ul></li>'
            )
        listing = ('<ul class="flatlist">' + "".join(flagged) + '</ul>' if flagged else
                   '<p class="muted">0 risky phrases flagged for screenshot-dunk backlash in this draft.</p>')
        draft = next((variant[field] for field in ("text", "body", "statement")
                      if isinstance(variant.get(field), str) and variant[field].strip()), "")
        copy = (f'<p class="draft-copy verbatim">{mark_phrases(draft, variant["flags"])}</p>' if draft else
                '<p class="muted">This saved report has no draft text.</p>')
        flags.append(
            f'<article class="card draft-card"><h3>{h(variant["label"])}</h3>'
            f'<p class="muted">{h(audience)}</p>{copy}{listing}</article>'
        )
    return f"""
<h2>Statement Showdown &amp; Screenshot-Dunk Flags</h2>
<p>Each comparison follows the same recipients from the incident through the second wave.</p>
<div class="table-wrap" role="region" aria-label="Paired statement results" tabindex="0">
<table><thead><tr><th scope="col">Draft and recipients</th><th scope="col">Baseline (%)</th><th scope="col">After response (%)</th>
<th scope="col">Response change</th><th scope="col">Second wave (%)</th><th scope="col">Second wave vs. After response</th>
</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<div class="grid draft-grid">{''.join(flags)}</div>"""


def mark_phrases(draft, flags):
    spans = []
    for phrase in {row["line"] for row in flags if row["line"]}:
        start = draft.find(phrase)
        while start != -1:
            spans.append((start, start + len(phrase)))
            start = draft.find(phrase, start + 1)
    ranges = []
    for start, end in sorted(spans):
        if ranges and start < ranges[-1][1]:
            previous_start, previous_end = ranges[-1]
            ranges[-1] = (previous_start, max(end, previous_end))
        else:
            ranges.append((start, end))
    parts, cursor = [], 0
    for start, end in ranges:
        parts.extend((h(draft[cursor:start]), f'<mark>{h(draft[start:end])}</mark>'))
        cursor = end
    return "".join(parts) + h(draft[cursor:])


def wave(report):
    branches = []
    for variant in report["variants"]:
        signals = [
            {"text": f'{SIGNAL_LABELS[signal["kind"]]} · {signal["text"]}', "count": signal["count"]}
            for signal in variant["public_ripple"]
        ]
        questions = []
        for item in variant["questions"]:
            answers = "".join(f"<li>{h(answer)}</li>" for answer in item["answers_to_prepare"])
            prep = f'<div class="answer-prep"><strong>Answer to prepare</strong><ul>{answers}</ul></div>' if answers else ""
            groups = set(item["groups"])
            if item["press_count"]:
                source = "Press question"
            elif groups == {"affected_customers"}:
                source = "Customer question"
            elif groups == {"employees_internal"}:
                source = "Employee question"
            else:
                source = "Stakeholder question"
            questions.append(
                f'<li class="row"><strong>{h(item["question"])}</strong><br>'
                f'<small>{source}</small>{prep}</li>'
            )
        listing = ('<ol class="flatlist">' + "".join(questions) + '</ol>' if questions else
                   '<p class="muted">No follow-up questions recorded.</p>')
        branches.append(f"""
<article class="branch"><h3>{h(variant["label"])}</h3><div class="grid">
<div><span class="eyebrow">Early coverage and posts panelists saw</span>
{ranks(signals, "Panelists saw no early coverage or posts in this rehearsal.")}</div>
<div><span class="eyebrow">Questions to prepare for</span>{listing}</div>
</div></article>""")
    return f'<h2>Second-Wave Ripple &amp; Press Q&amp;As</h2>{"".join(branches)}'


def timeline(report, labels):
    cards = []
    for stage in (1, 2, 3):
        rows = "".join(
            f'<div class="row"><strong>{h(labels[row["variant_id"]])}</strong>{risk_meter(row)}</div>'
            for row in report["timeline"] if row["stage"] == stage
        )
        cards.append(f'<article class="card"><span class="eyebrow">Stage {stage}</span>'
                     f'<h3>{h(stage_name(stage))}</h3>{rows}</article>')
    return f'<h2>Escalation Timeline</h2><p>Elevated reactions across the full panel.</p><div class="grid">{"".join(cards)}</div>'


def response_card(row, baseline, labels):
    draft = row["variant_id"]
    stage = row["stage"]
    group = row["group"]
    name = row.get("display_name") or row["stakeholder_id"]
    posture = f'{row["stance"].capitalize()} · {ACTION_LABELS[row["action"]]}'
    previous = baseline.get(row["stakeholder_id"]) if stage != 1 else None
    shift = ""
    if previous:
        before = f'{previous["stance"].capitalize()} · {ACTION_LABELS[previous["action"]]}'
        shift = "Unchanged from baseline" if posture == before else f"Changed from baseline ({before})"
    draft_badge = f'<span class="badge">{h(labels[draft])}</span>' if draft is not None else ""
    exposure = '<span class="badge">Draft not shown to this stakeholder</span>' if draft and not row["exposed"] else ""
    headline = row.get("headline")
    post = row.get("quote_post")
    post_label = "Public post" if row.get("share_publicly") is True else "Potential public post"
    public_text = (
        (f'<p class="verbatim"><strong>Journalist headline</strong><br>{h(headline)}</p>' if headline else "")
        + (f'<p class="verbatim"><strong>{post_label}</strong><br>{h(post)}</p>' if post and post.strip() != row["rationale"].strip() else "")
    )
    flags = "".join(
        f'<li class="verbatim"><q>{h(flag["line"])}</q><br>{h(flag["reason"])}</li>'
        for flag in row.get("flags", [])
    )
    flagged = f'<p><strong>Flagged draft phrases</strong></p><ul class="draft-flags">{flags}</ul>' if flags else ""
    change = f'<br><small>{h(shift)}</small>' if shift else ""
    return f"""
<article class="card response-card" data-stage="{stage}" data-group="{h(group)}" data-draft="{h(draft or '')}">
<h3>{h(name)}</h3>
<div class="meta"><span class="badge">{h(group_name(group))}</span>
<span class="badge">Stage {stage} · {stage_name(stage)}</span>{draft_badge}{exposure}</div>
<p><strong>{h(posture)}</strong>{change}</p>
<blockquote class="verbatim">{h(row["rationale"])}</blockquote>
{public_text}{flagged}
</article>"""


def individual_responses(report, labels):
    rows = report.get("reactions", [])
    heading = "<h2>Individual Responses</h2>"
    if not rows:
        return heading + '<p class="muted">This saved report has no individual stakeholder responses.</p>'

    def options(choices):
        return "".join(f'<option value="{h(value)}">{h(label)}</option>' for value, label in choices)

    stages = options((stage, f"Stage {stage} · {stage_name(stage)}") for stage in (1, 2, 3))
    groups = options((group, group_name(group)) for group in sorted({row["group"] for row in rows}))
    drafts = options((draft, label) for draft, label in labels.items() if draft is not None)
    baseline = {row["stakeholder_id"]: row for row in rows if row["stage"] == 1}
    cards = "".join(response_card(row, baseline, labels) for row in rows)
    return f"""
{heading}
<div class="response-controls" hidden>
<label>Stage<select id="response-stage"><option value="">All stages</option>{stages}</select></label>
<label>Stakeholder group<select id="response-group"><option value="">All groups</option>{groups}</select></label>
<label>Statement draft<select id="response-draft"><option value="">All drafts</option>{drafts}</select></label>
<label>Search responses<input type="search" id="response-search"></label>
</div>
<p id="response-status" role="status"></p>
{cards}"""


def data_url(data, media_type):
    content = base64.b64encode(data.encode("utf-8")).decode("ascii")
    return f"data:{media_type};base64,{content}"


def spreadsheet_text(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


def downloads(report, labels):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["Stage", "Draft", "Stakeholder group", "Panelists", "Saw draft", "Elevated",
                     *crisis.STANCES, *crisis.ACTIONS])
    for row in report["matrix"]:
        writer.writerow([
            row["stage"], spreadsheet_text(labels[row["variant_id"]]), spreadsheet_text(row["group"]),
            spreadsheet_value(row["respondents"]), spreadsheet_value(row["exposed"]),
            spreadsheet_value(row["elevated"]),
            *(spreadsheet_value(row["stances"][stance]) for stance in crisis.STANCES),
            *(spreadsheet_value(row["actions"][action]) for action in crisis.ACTIONS),
        ])
    json_url = data_url(json.dumps(report, ensure_ascii=False, indent=2), "application/json")
    csv_url = data_url(stream.getvalue(), "text/csv")
    return f"""
<h2>Downloads</h2>
<ul class="flatlist">
<li class="row"><a download="crisis-run.json" href="{json_url}">Crisis run JSON</a></li>
<li class="row"><a download="stakeholder-matrix.csv" href="{csv_url}">Stakeholder matrix CSV</a></li>
</ul>"""


def render(report):
    if report.get("schema_version") != "crisis-run-v1":
        raise ValueError("Expected a crisis-run-v1 report")
    if report.get("engine") not in (crisis.ENGINE_NATIVE, crisis.ENGINE_CONCORDIA):
        raise ValueError("Unknown crisis engine")
    require_report_numbers(report)
    labels = {None: "Incident baseline", **{v["id"]: v["label"] for v in report["variants"]}}
    tabs = "".join(f'<a href="#{key}">{h(label)}</a>' for key, label in TABS)
    sections = (executive(report), matrix(report, labels), statements(report),
                wave(report), timeline(report, labels), individual_responses(report, labels), downloads(report, labels))
    panels = "".join(f'<section id="{key}">{body}</section>' for (key, _), body in zip(TABS, sections))
    fixture = '<p class="dry">Dry-run fixture · Provider calls skipped</p>' if report["dry_run"] else ""
    organization = report["organization"]
    byline = "" if report["title"].casefold().startswith(organization.casefold()) else (
        f'<span class="byline">{h(organization)}</span>'
    )
    script_hash = base64.b64encode(sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; font-src data:; base-uri 'none'; form-action 'none'">
<title>{h(report["title"])} | SoundingRoom</title>
<style>{STYLES}{soundingroom.stylesheet()}
body .kpi {{font-size:var(--title)}}
#brief .brief-summary .card:last-child {{background:var(--ink);color:var(--paper)}}
#brief .brief-summary .card:last-child .eyebrow {{color:var(--signal-red)}}
.meter-line {{padding:8px;background:color-mix(in srgb,var(--crimson) var(--risk),transparent)}}
.change {{display:block;width:100px;height:12px;margin:4px 0}}
.table-wrap table {{min-width:920px;overflow-wrap:normal}}
body .engine,small {{font-size:var(--small)}}
@media print {{
  .table-wrap table {{min-width:0;font-size:8pt}}
  th,td {{padding:6px;overflow-wrap:anywhere}}
  .bar,.change {{width:40px;max-width:100%;margin-right:0}}
  .meter-line {{white-space:normal;padding:4px}}
}}</style></head>
<body>{soundingroom.masthead("05", "Crisis Simulator")}<header>
<div class="hero"><h1>{h(report["title"])}</h1>
<div class="meta">{byline}<span class="badge" title="Simulated audience readout">{h(crisis.REMINDER)}</span>
</div>{fixture}</div>
<nav aria-label="Report sections">{tabs}</nav></header>
<main>{panels}</main>
<footer>SoundingRoom by Creative Instruments</footer>
<script>{SCRIPT}</script></body></html>
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        if Path(args.input).resolve() == Path(args.output).resolve():
            raise ValueError("Output must be separate from the crisis-run JSON")
        report = crisis.read_json(args.input)
        Path(args.output).write_text(render(report), encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, IndexError, ZeroDivisionError) as exc:
        print(f"Crisis Simulator: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
