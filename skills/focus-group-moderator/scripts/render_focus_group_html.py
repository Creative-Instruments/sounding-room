#!/usr/bin/env python3
"""Compile a standalone SoundingRoom HTML report with CSV and JSON downloads."""

import argparse
from base64 import b64encode
from collections import Counter
import csv
from hashlib import sha256
from html import escape
from io import StringIO
import json
from pathlib import Path
from string import Template

from focus_group_lib import SKILLS, STANCES, SUMMARY_VERSION, mapping, read_json, stance_split_count, write_text

import sys

sys.path.insert(0, str(SKILLS))
import soundingroom_chrome as soundingroom

LABELS = {
    "held_firm": "Held their view",
    "persuaded_by_evidence": "Persuaded by evidence",
    "social_conformance": "Publicly conformed",
    "critical": "Critical", "mixed": "Mixed", "supportive": "Supportive",
    "calibrated_skeptic": "Practical skeptic", "measured_contributor": "Measured contributor",
    "quiet_observer": "Quiet observer", "dominant_driver": "Dominant driver",
    "unspoken": "No public stance",
}

STYLES = """
body { margin:0; color:var(--ink); background:var(--paper) }
.fg-header { padding-block:28px 14px }
.fg-header p { margin:8px 0; max-width:68ch }
.fg-note,.fg-meta,.fg-caption { color:var(--slate) }
.fg-meta,.fg-caption { font-size:.9rem }
[hidden] { display:none !important }
body .fg-tabs { margin:0; padding-inline:4px; gap:32px }
.fg-tabs button { min-height:46px; cursor:pointer }
.fg-pane { padding-block:24px }
.fg-pane h2 { margin:0 0 16px }
h3 { font-size:1.375rem; line-height:1.25 }
.fg-pane h3 { margin:24px 0 8px }
.fg-pane h4 { margin:16px 0 4px }
.fg-verdict { max-width:90ch; font-size:var(--subhead); margin:0 0 12px }
.fg-balance-note { max-width:78ch; margin:0 0 16px; padding:.5rem .75rem; border-inline-start:2px solid var(--line-strong); color:var(--slate); font-size:var(--small) }
.fg-metrics { grid-area:metrics; display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); margin:0; border-block:1px solid var(--line-strong) }
.fg-metric { padding:.65rem 1rem .65rem 0 }
.fg-metric + .fg-metric { border-inline-start:1px solid var(--line); padding-inline-start:1rem }
.fg-metric dt { font-weight:600; line-height:1.3 }
.fg-metric dd { margin:8px 0 0 }
.fg-metric strong { display:block; font:400 var(--heading)/1 var(--display) }
.fg-debrief-layout { display:grid; grid-template-columns:minmax(0,3fr) minmax(0,2fr); gap:0 32px; grid-template-areas:"metrics metrics" "stances context" }
.fg-overview { grid-area:stances }
.fg-context { grid-area:context }
.fg-context h3,.fg-overview h3 { margin-top:12px }
.fg-roster { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px 12px; margin:0; padding:0; list-style:none; font-size:.88rem }
.fg-roster strong,.fg-roster span { display:block }
.fg-context p { margin:0 }
.fg-table { width:100%; border-collapse:collapse; font-size:.9rem }
.fg-table th,.fg-table td { padding:8px 12px; border-block-end:1px solid var(--line); text-align:left; vertical-align:top }
.fg-table tbody th { background:transparent; color:var(--ink); font-weight:600; overflow-wrap:normal }
.fg-guide { margin:8px 0; padding-inline-start:20px }
.fg-guide li { margin:8px 0 }
.fg-stimulus { max-width:72ch; padding-inline-start:1rem; border-inline-start:3px solid var(--line-strong); white-space:pre-wrap }
.fg-list { max-width:80ch; margin:8px 0; padding-inline-start:20px }
.fg-list li { margin:12px 0 }
.fg-source,.fg-download { color:var(--rust); text-underline-offset:3px }
.fg-key { margin:2rem 0 0; border-block-start:1px solid var(--line); padding-top:1rem }
.fg-key summary { cursor:pointer; font-weight:600 }
.fg-key p { max-width:78ch }
.fg-filters { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,2fr); gap:1rem }
.fg-filters label { display:grid; gap:4px; font-weight:600; min-width:0 }
.fg-filters :is(select,input) { width:100%; min-height:44px; padding:.5rem; font:inherit; border:1px solid var(--line-strong); border-radius:0; background:var(--surface); color:var(--ink) }
.fg-probe { padding:.75rem 1rem; margin:.5rem 0; background:var(--surface-muted) }
.fg-turn,.fg-reaction,.fg-person { padding:1rem 0; border-block-end:1px solid var(--line); scroll-margin-block:1rem }
.fg-turn header,.fg-reaction header { display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 12px }
.fg-tag { display:inline-block; padding:0 8px; border:1px solid var(--line-strong); font-size:.82rem; line-height:1.4 }
.fg-pair { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:24px; margin:12px 0 0 }
.fg-pair div + div { border-inline-start:1px solid var(--line); padding-inline-start:1rem }
.fg-pair dt { font-weight:600; font-size:.9rem }
.fg-pair dd { margin:.25rem 0 0; white-space:pre-wrap }
.fg-journey { margin:8px 0 }
.fg-journey span { display:inline-block }
.fg-history { padding-inline-start:20px }
.fg-history li { margin:12px 0 }
.fg-share { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 1rem }
.fg-share meter { width:min(220px,100%); height:.8rem; appearance:none }
.fg-share meter::-webkit-meter-optimum-value { background:var(--rust) }
.fg-downloads { max-width:65ch; padding:0 }
.fg-downloads div { border-block-end:1px solid var(--line); padding:1rem 0 }
.fg-downloads dd { margin:4px 0 0 }
.fg-print { padding:.55rem .8rem; border:1px solid var(--line-strong); background:var(--surface); color:var(--ink); font:inherit; cursor:pointer }
@media(max-width:740px) {
  .sr-rail { min-height:68px }
  .fg-header { padding-block:12px 8px }
  body .fg-header h1 { font-size:2rem; margin-block:8px }
  .fg-header p { margin-block:6px; font-size:var(--small); line-height:1.4 }
  .fg-pane { padding-block:24px }
  #debrief { padding-block-start:16px }
  #debrief h2 { margin-block-end:8px }
  .fg-verdict { font-size:var(--body); line-height:1.4 }
  body .fg-tabs { flex-wrap:wrap; gap:0 1rem; overflow:visible }
  body .fg-tabs [role=tab],body .fg-tabs [role=tab]:hover { min-height:44px; padding-block:12px }
  .fg-metrics,.fg-filters { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .fg-metric { padding:.5rem }
  .fg-metric + .fg-metric { padding-inline-start:.5rem }
  .fg-metric:first-child,.fg-metric:nth-child(3) { padding-inline-start:0 }
  .fg-metric dt { font-size:var(--small) }
  .fg-metric dd { margin-block-start:4px }
  .fg-metric strong { font-size:1.5rem }
  .fg-metric .fg-caption { display:block; margin-block-start:4px; font-size:var(--small); line-height:1.3 }
  .fg-metric:nth-child(3) { border-inline-start:0 }
  .fg-metric:nth-child(n+3) { border-block-start:1px solid var(--line) }
  .fg-filters label:last-child { grid-column:1/-1 }
  .fg-debrief-layout { grid-template-columns:minmax(0,1fr); grid-template-areas:"metrics" "context" "stances"; gap:12px }
  .fg-pair { grid-template-columns:1fr }
  .fg-table th,.fg-table td { padding-inline:8px }
  .fg-pair div + div { padding-inline-start:0; padding-block-start:8px; border-inline-start:0; border-block-start:1px solid var(--line) }
}
@media print {
  @page { margin:15mm }
  body main { width:100% }
  .fg-header { padding-block:12px 8px }
  .fg-header p { margin:4px 0 }
  .fg-pane h2 { margin-block-end:8px; font-size:20pt }
  .fg-pane h3 { margin-block:12px 4px; font-size:14pt }
  .fg-verdict { font-size:13pt; margin-block-end:8px }
  .fg-overview,.fg-context { break-inside:avoid }
  .fg-metrics { margin-block:12px }
  .fg-table { font-size:9pt }
  .fg-table th,.fg-table td { padding:4px 6px }
  .fg-table th[scope=row] { overflow-wrap:normal }
  .fg-tabs,.fg-filter-ui,#downloads { display:none !important }
  .fg-pane { padding-block:12px }
  .fg-pane[hidden]:not(#downloads),.fg-topic[hidden],.fg-round[hidden],.fg-turn[hidden] { display:block !important }
  .fg-history .fg-pair { display:none }
  .fg-turn,.fg-reaction,.fg-probe,.fg-metric { break-inside:avoid }
  .fg-pair { grid-template-columns:minmax(0,1fr) minmax(0,1fr) }
  .fg-pair div + div { padding-inline-start:1rem; padding-block-start:0; border-inline-start:1px solid var(--line); border-block-start:0 }
}
"""

SCRIPT = r"""
const tabs = Array.from(document.querySelectorAll('[role=tab]'));
const topic = document.querySelector('#filter-topic');
const participant = document.querySelector('#filter-participant');
const query = document.querySelector('#filter-search');
function activate(selected, focus = false) {
  for (const tab of tabs) {
    const current = tab === selected;
    tab.setAttribute('aria-selected', String(current));
    tab.tabIndex = current ? 0 : -1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !current;
  }
  if (focus) selected.focus();
}
for (const tab of tabs) {
  tab.addEventListener('click', () => activate(tab));
  tab.addEventListener('keydown', event => {
    const index = tabs.indexOf(tab);
    const targets = {Home: 0, End: tabs.length - 1, ArrowLeft: index - 1, ArrowRight: index + 1};
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    activate(tabs[(targets[event.key] + tabs.length) % tabs.length], true);
  });
}
function filter() {
  let visible = 0;
  const needles = query.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  for (const group of document.querySelectorAll('.fg-topic')) {
    let topicMatches = 0;
    for (const round of group.querySelectorAll('.fg-round')) {
      let roundMatches = 0;
      for (const turn of round.querySelectorAll('.fg-turn')) {
        const searchable = (turn.textContent + ' ' + round.querySelector('.fg-probe').textContent +
          ' ' + group.dataset.title).toLocaleLowerCase();
        const match = (!topic.value || group.dataset.topic === topic.value) &&
          (!participant.value || turn.dataset.participant === participant.value) &&
          needles.every(term => searchable.includes(term));
        turn.hidden = !match;
        if (match) roundMatches++;
      }
      round.hidden = !roundMatches;
      topicMatches += roundMatches;
    }
    group.hidden = !topicMatches;
    visible += topicMatches;
  }
  document.querySelector('#filter-status').textContent = visible ?
    `${visible} participant turn${visible === 1 ? '' : 's'} shown` : 'No turns match these filters.';
}
for (const control of [topic, participant, query]) control.addEventListener('input', filter);
document.addEventListener('click', event => {
  const link = event.target.closest('a.fg-source');
  if (!link) return;
  const target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
  if (!target) return;
  event.preventDefault();
  activate(document.getElementById('tab-transcript'));
  topic.value = participant.value = query.value = '';
  filter();
  target.focus();
  target.scrollIntoView({block: 'nearest'});
});
const summary = document.querySelector('#report-data').textContent;
const csv = JSON.parse(document.querySelector('#transcript-data').textContent);
for (const [id, value, type] of [
  ['download-csv', '\ufeff' + csv, 'text/csv;charset=utf-8'],
  ['download-json', JSON.stringify(JSON.parse(summary), null, 2) + '\n', 'application/json']
]) {
  const url = URL.createObjectURL(new Blob([value], {type}));
  document.getElementById(id).href = url;
}
activate(tabs[0]);
filter();
const printButton = document.getElementById('print-report');
printButton.hidden = false;
printButton.addEventListener('click', () => window.print());
"""

DOCUMENT = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'sha256-$script_hash'; base-uri 'none'; form-action 'none'">
<title>$title · SoundingRoom</title>
<style>$css</style>
</head>
<body>
$masthead
<header class="fg-header">
  <h1>$title</h1>
  <p>$decision</p>
  <p class="fg-note">Simulated $mode with $panel.</p>
</header>
<main>
  <nav class="fg-tabs" aria-label="Report sections" role="tablist">$tabs</nav>
  $panes
</main>
<script type="application/json" id="report-data">$json_data</script>
<script type="application/json" id="transcript-data">$csv_data</script>
<script>$script</script>
</body>
</html>
""")


def text(value):
    return escape(str(value), quote=True)


_NUMERIC_KEYS = frozenset({"count", "n", "round", "percent", "words"})


def number(value, label="value"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    return value


def require_summary_numbers(value, label="summary"):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _NUMERIC_KEYS and item is not None:
                number(item, f"{label}.{key}")
            require_summary_numbers(item, f"{label}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            require_summary_numbers(item, f"{label}[{index}]")


def percentage(metric):
    value = metric["percent"]
    return "—" if value is None else f"{value:.1f}".removesuffix(".0") + "%"


def display_rate(metric):
    return f'{metric["count"]} of {metric["n"]} ({percentage(metric)})'


def source_link(identifier, label):
    return f'<a class="fg-source" href="#{text(identifier)}">{text(label)}</a>'


def metric_card(label, value, denominator):
    return (f'<div class="fg-metric"><dt>{text(label)}</dt><dd><strong>{text(value)}</strong>'
            f'<span class="fg-caption">{text(denominator)}</span></dd></div>')


def findings(rows, locations):
    items = []
    for row in rows:
        refs = " · ".join(source_link(identifier, locations[identifier]) for identifier in row["turn_ids"])
        items.append(f'<li><strong>{text(row["title"])}</strong> {text(row["detail"])} '
                     f'<div class="fg-meta">{refs}</div></li>')
    return '<ul class="fg-list">' + "".join(items) + '</ul>'


def room_balance_note(speaking_time, people):
    shares = speaking_time["participants"]
    identifier = max(people, key=lambda seat: shares[seat]["word_share"]["count"])
    share = shares[identifier]["word_share"]
    if share["count"] * 5 <= share["n"] * 2:
        return ""
    amount = percentage(share) if share["percent"] > 40 else "just over 40%"
    name = text(people[identifier]["display_name"])
    return (
        f'<p class="fg-balance-note"><strong>Room balance note</strong> '
        f'{name} accounted for {amount} of words spoken. '
        'Check “What went unsaid” for concerns from quieter participants.</p>'
    )


def executive(summary, people, locations, divergence_detail):
    count = summary["participant_count"]
    divergence = summary["private_public_divergence"]
    collapse = summary["disagreement_collapse"]
    pushbacks = summary["peer_pushback"]
    group = summary["mode"] == "focus_group"
    spoken = sum(row["spoken_turns"] for row in summary["speaking_time"]["participants"].values())
    balance_note = room_balance_note(summary["speaking_time"], people) if group else ""
    cards = "".join((
        metric_card("Participants", count,
                    f"{count} simulated {'personas' if group else 'persona'} · {count} of {count} invited"),
        metric_card("Disagreement collapse", percentage(collapse),
                    f'{collapse["count"]} of {collapse["n"]} initial dissenters yielded to peer pressure.'
                    if collapse["n"] else
                    ("No initial dissenters" if group else "One-on-one interview")),
        metric_card("Private vs. public divergence", percentage(divergence), divergence_detail),
        metric_card("Peer pushback moments", len(pushbacks) if group else "—",
                    f'{len(pushbacks)} direct challenges in {spoken} spoken turns'
                    if group else "One-on-one interview"),
    ))
    private_counts = Counter(person["final_private_stance"] for person in people.values())
    stance_rows = []
    for stance in (*STANCES, "unspoken"):
        baseline = summary["stances"]["baseline"].get(stance)
        final = summary["stances"]["final"][stance]
        if stance != "unspoken" or final["count"]:
            private = {"count": private_counts[stance], "n": count,
                       "percent": round(100 * private_counts[stance] / count, 1)}
            stance_rows.append(f'<tr><th scope="row">{LABELS[stance]}</th>'
                               f'<td>{display_rate(baseline) if baseline else "—"}</td><td>{display_rate(final)}</td>'
                               f'<td>{display_rate(private) if stance != "unspoken" else "—"}</td></tr>')
    guide = "".join(f'<li><strong>{text(row["title"])}</strong><br>{text(row["question"])}</li>'
                    for row in summary["discussion_guide"])
    stimulus = (f'<div><h3>Proposal shown</h3><p class="fg-stimulus">{text(summary["stimulus"])}</p></div>'
                if summary["stimulus"] else "")
    roster = "".join(
        f'<li><strong>{text(person["display_name"])}</strong><span>{text(role(person))}</span>'
        f'<span class="fg-meta">{LABELS[person["disposition"]]}</span></li>'
        for person in people.values()
    )
    debrief = summary["debrief"]
    if debrief:
        verdict = text(debrief["verdict"])
        takeaways = (f'<h3>Top themes</h3>{findings(debrief["themes"], locations)}'
                     f'<h3>Recommended next moves</h3>{findings(debrief["next_moves"], locations)}')
    else:
        outcomes = summary["trajectories"]
        verdict = (f'{outcomes["held_firm"]["count"]} of {count} participants showed no recorded public shift. '
                   f'{outcomes["persuaded_by_evidence"]["count"]} changed their stance and cited new evidence.')
        takeaways = ""
    moments = []
    for row in pushbacks:
        challenger = people[row["participant_id"]]["display_name"]
        target = people[row["responding_to"]]["display_name"]
        moments.append(f'<li>{source_link(row["turn_id"], f"{challenger} challenged {target}")} '
                       f'<span class="fg-meta">· {text(locations[row["turn_id"]])}</span></li>')
    for row in summary["evidence_persuasion"]:
        name = people[row["participant_id"]]["display_name"]
        source_id = row["source_turn_id"]
        source = ("Proposal shown" if source_id == "stimulus" else source_link(source_id, locations[source_id]))
        moments.append(f'<li>{source_link(row["turn_id"], f"{name} changed their view")} after hearing '
                       f'<q>{text(row["quote"])}</q>. {text(row["reasoning"])} <span class="fg-meta">{source}</span></li>')
    turning_points = '<h3>Pushback and persuasion</h3><ul class="fg-list">' + "".join(moments) + '</ul>' if moments else ""
    warnings = summary["language_quality"]["warnings"]
    quality = ('<h3>Check repeated language</h3><ul class="fg-list">' +
               "".join(f'<li>{text(warning)}</li>' for warning in warnings) + '</ul>') if warnings else ""
    boundary = text(summary["panel"]["claim_boundary"])
    target = summary["stance_target"]
    target_line = f'<p class="fg-caption">Stance toward {text(target)}</p>' if target != summary["stimulus"].strip() else ""
    return f"""
      <p class="fg-verdict">{verdict}</p>
      {balance_note}
      <div class="fg-debrief-layout">
        <dl class="fg-metrics">{cards}</dl>
        <div class="fg-context">{stimulus}<div><h3>Who was in the room</h3><ul class="fg-roster">{roster}</ul></div></div>
        <div class="fg-overview"><h3>Before and after discussion</h3>{target_line}
          <table class="fg-table"><thead><tr><th scope="col">Stance</th><th scope="col">Before discussion (private)</th>
          <th scope="col">Final public stance</th><th scope="col">Final private stance</th></tr></thead><tbody>{''.join(stance_rows)}</tbody></table>
        </div>
      </div>
      <h3>Discussion guide</h3><ol class="fg-guide">{guide}</ol>
      {takeaways}{turning_points}{quality}
      <details class="fg-key"><summary>How to read this report</summary>
        <p>Round 0 records each simulated participant’s private view before the discussion. The final public stance comes from their last spoken turn. A pass adds a private reaction and leaves the public stance unchanged.</p>
        <p>Disagreement collapse counts initially critical or mixed participants whose public stance moved toward the final majority among their peers while they privately retained a different view under social pressure. Divergence counts every spoken turn or pass with a reported gap between private reaction and room discussion.</p>
        <p>Private reactions are written for the simulated persona. Use the reactions to decide what to test with people. The percentages describe this session. {boundary}</p>
      </details>
"""


def role(person):
    values = dict.fromkeys(value for value in (person["segment_name"], person["role"]) if value)
    return " · ".join(values)


def turn_heading(person, turn):
    stance = LABELS.get(turn["stance_now"], "Passed")
    divergence = ""
    if turn["willingness_to_speak"] == "pass":
        divergence = "Held back (silent)"
    elif turn["dissonance"] != "none":
        divergence = ("Agreed aloud, disagreed privately" if turn["stance_now"] == "supportive"
                      and turn["private_stance_now"] != "supportive" else "Held back a concern")
    badge = f'<span class="fg-tag">{divergence}</span>' if divergence else ""
    return (f'<strong>{text(person["display_name"])}</strong><span class="fg-meta">{text(role(person))}</span>'
            f'<span class="fg-tag">{LABELS[person["disposition"]]}</span><span class="fg-tag">{stance}</span>{badge}')


def paired_reaction(turn):
    spoken = text(turn["public_utterance"]) if turn["public_utterance"] else "<em>Stayed silent</em>"
    return (f'<dl class="fg-pair"><div><dt>Said aloud</dt><dd>{spoken}</dd></div>'
            f'<div><dt>Thought privately</dt><dd>{text(turn["private_thought"])}</dd></div></dl>')


def topic_transcript(summary, people):
    topics = summary["discussion_guide"]
    topic_options = "".join(f'<option value="{text(row["topic_id"])}">{text(row["title"])}</option>' for row in topics)
    person_options = "".join(f'<option value="{text(key)}">{text(person["display_name"])}</option>'
                             for key, person in people.items())
    filters = f"""
    <div class="fg-filter-ui">
      <div class="fg-filters">
        <label>Topic<select id="filter-topic"><option value="">All topics</option>{topic_options}</select></label>
        <label>Participant<select id="filter-participant"><option value="">All participants</option>{person_options}</select></label>
        <label>Search transcript<input type="search" id="filter-search"></label>
      </div>
      <p class="fg-meta" id="filter-status" role="status"></p>
    </div>
"""
    result = [filters]
    for topic in topics:
        identifier, title = topic["topic_id"], topic["title"]
        result.append(f'<section class="fg-topic" data-topic="{text(identifier)}" data-title="{text(title)}"><h3>{text(title)}</h3>')
        for round_ in summary["rounds"]:
            if round_["topic_id"] != identifier:
                continue
            result.append(f'<section class="fg-round"><h4>Round {round_["round"]}</h4>'
                          f'<p id="{text(round_["moderator_id"])}" class="fg-probe" tabindex="-1">'
                          f'<strong>Moderator</strong><br>{text(round_["moderator"])}</p>')
            for turn in round_["turns"]:
                person = people[turn["participant_id"]]
                peer = people.get(turn["responding_to"])
                reply = f'<p class="fg-meta">In reply to {text(peer["display_name"])}</p>' if peer else ""
                result.append(f'<article class="fg-turn" id="{text(turn["turn_id"])}" tabindex="-1" '
                              f'data-participant="{text(turn["participant_id"])}"><header>{turn_heading(person, turn)}</header>'
                              f'{reply}{paired_reaction(turn)}</article>')
            result.append('</section>')
        result.append('</section>')
    return "".join(result)


def private_reactions(summary, people, turns, locations, divergence_detail):
    unsaid = [turn for turn in turns.values()
              if turn["dissonance"] != "none" or turn["willingness_to_speak"] == "pass"]
    extra_passes = (" Also shown are silent passes without recorded dissonance."
                    if len(unsaid) > summary["private_public_divergence"]["count"] else "")
    result = [f'<p class="fg-note">Showing {divergence_detail}{extra_passes}</p>']
    for turn in unsaid:
        person = people[turn["participant_id"]]
        result.append(f'<article class="fg-reaction"><header>{turn_heading(person, turn)}</header>'
                      f'<div class="fg-meta">{source_link(turn["turn_id"], locations[turn["turn_id"]])}'
                      f'</div>{paired_reaction(turn)}</article>')
    rows = []
    for trajectory, metric in summary["trajectories"].items():
        names = ", ".join(person["display_name"] for person in people.values() if person["trajectory"] == trajectory)
        rows.append(f'<tr><th scope="row">{LABELS[trajectory]}</th><td>{display_rate(metric)}</td><td>{text(names or "—")}</td></tr>')
    result.append('<h3>How stances changed</h3><table class="fg-table"><thead><tr><th scope="col">Trajectory</th>'
                  '<th scope="col">Participants</th><th scope="col">Names</th></tr></thead><tbody>'
                  + "".join(rows) + '</tbody></table>')
    return "".join(result)


def journeys(summary, people, turns, locations):
    even_share = percentage({"percent": 100 / len(people)})
    result = [f'<p class="fg-caption">{even_share} = even split of words spoken.</p>']
    for identifier, person in people.items():
        baseline = person["baseline"]
        floor = summary["speaking_time"]["participants"][identifier]
        share = floor["word_share"]
        meter = (f'<meter min="0" max="{share["n"]}" value="{share["count"]}" aria-label="Share of words spoken"></meter>'
                 if share["n"] else "")
        history = []
        for turn_id in person["turn_ids"]:
            row = turns[turn_id]
            history.append(f'<li>{source_link(turn_id, locations[turn_id])}{paired_reaction(row)}</li>')
        pressure = (f'<p><strong>Reported social pressure</strong> {text(person["social_pressure"])}</p>'
                    if person["social_pressure"] else "")
        reversion = person.get("private_reverted_after")
        reversion_note = (
            f'<p>Privately changed their view again while passing at {source_link(reversion, locations[reversion])}.</p>'
            if reversion else ""
        )
        passes = f'{floor["passes"]} pass' if floor["passes"] == 1 else f'{floor["passes"]} passes'
        result.append(f"""
          <article class="fg-person">
            <h3>{text(person["display_name"])}</h3>
            <p class="fg-meta">{text(role(person))} · {LABELS[person["disposition"]]}</p>
            <p class="fg-journey"><span>Before discussion (private) <strong>{LABELS[baseline["stance"]]}</strong></span> →
            <span>Final public stance <strong>{LABELS[person["final_stance"] or "unspoken"]}</strong></span></p>
            <p><strong>{LABELS[person["trajectory"]]}</strong> · Final private stance {LABELS[person["final_private_stance"]]}</p>
            <p><strong>Initial reaction</strong> {text(baseline["private_baseline_note"])}
            <span class="fg-meta">Initial stance confidence: {baseline["confidence"]}/100.</span></p>
            <p><strong>Initial objection</strong> {text(baseline["top_objection"])}</p>
            {pressure}{reversion_note}
            <div class="fg-share">{meter}<span>{percentage(share)} of words spoken</span>
              <span class="fg-meta">{share["count"]} of {share["n"]} words · {floor["spoken_turns"]} spoken · {passes}</span></div>
            <ol class="fg-history">{''.join(history)}</ol>
          </article>
""")
    rows = []
    style_counts = Counter(person["disposition"] for person in people.values())
    for name, counts in summary["speaking_time"]["dispositions"].items():
        rows.append(f'<tr><th scope="row">{LABELS[name]} (n={style_counts[name]})</th><td>{counts["spoken_turns"]}</td><td>{counts["passes"]}</td>'
                    f'<td>{display_rate(counts["word_share"]) if counts["words"] else "0 words"}</td></tr>')
    result.append('<h3>Floor share by speaking style</h3><table class="fg-table"><thead>'
                  '<tr><th scope="col">Speaking style</th><th scope="col">Spoken</th>'
                  '<th scope="col">Passes</th><th scope="col">Word share</th></tr></thead><tbody>'
                  + "".join(rows) + '</tbody></table>')
    return "".join(result)


def csv_cell(value):
    # Quoting a CSV field does not stop spreadsheet programs from evaluating a formula.
    probe = value.lstrip()
    return "'" + value if value.startswith(("\t", "\r", "\n")) or probe[:1] in {"=", "+", "-", "@"} else value


def transcript_csv(summary, people, titles):
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["Discussion topic", "Round", "Speaker", "Segment or role", "Speaking style",
                     "Response", "Public stance", "Said aloud", "Thought privately", "Dissonance", "In reply to",
                     "Participant words (session)", "Total participant words (session)", "Participant word share (%)"])
    shares = summary["speaking_time"]["participants"]
    for round_ in summary["rounds"]:
        topic = csv_cell(titles[round_["topic_id"]])
        writer.writerow([topic, csv_cell(str(number(round_["round"], "round"))), "Moderator", "", "", "Asked", "",
                         csv_cell(round_["moderator"]), "", "", "", "", "", ""])
        for turn in round_["turns"]:
            person = people[turn["participant_id"]]
            peer = people.get(turn["responding_to"])
            share = shares[turn["participant_id"]]["word_share"]
            writer.writerow([
                topic, csv_cell(str(number(round_["round"], "round"))), csv_cell(person["display_name"]), csv_cell(role(person)),
                LABELS[person["disposition"]], "Spoke" if turn["public_utterance"] else "Passed",
                LABELS.get(turn["stance_now"], ""), csv_cell(turn["public_utterance"] or ""),
                csv_cell(turn["private_thought"]), turn["dissonance"].capitalize(),
                csv_cell(peer["display_name"]) if peer else "",
                csv_cell(str(number(share["count"], "count"))),
                csv_cell(str(number(share["n"], "n"))),
                "" if share["percent"] is None else csv_cell(str(number(share["percent"], "percent"))),
            ])
    return stream.getvalue()


def safe_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")


def render(summary):
    summary = mapping(summary, "summary")
    if summary.get("schema_version") != SUMMARY_VERSION:
        raise ValueError(f"expected {SUMMARY_VERSION}")
    require_summary_numbers(summary)
    people = {row["participant_id"]: row for row in summary["participants"]}
    titles = {row["topic_id"]: row["title"] for row in summary["discussion_guide"]}
    turns, locations = {}, {}
    for round_ in summary["rounds"]:
        place = f'{titles[round_["topic_id"]]} · Round {round_["round"]}'
        locations[round_["moderator_id"]] = f"Moderator · {place}"
        for turn in round_["turns"]:
            turns[turn["turn_id"]] = turn
            locations[turn["turn_id"]] = f'{people[turn["participant_id"]]["display_name"]} · {place}'
    divergence = summary["private_public_divergence"]
    splits = summary["stance_splits"]["count"] if "stance_splits" in summary else stance_split_count(turns.values())
    split_label = "stance split" if splits == 1 else "stance splits"
    divergence_detail = (f'{divergence["count"]} of {divergence["n"]} turns with withheld private context'
                         f' · {splits} {split_label} (public ≠ private).')
    downloads = """
      <dl class="fg-downloads">
        <div><dt><a class="fg-download" id="download-csv" download="focus-group-transcript.csv">Download transcript CSV</a></dt>
        <dd>Every question, spoken response, pass, and simulated private reaction in discussion order, with session word totals and shares by participant.</dd></div>
        <div><dt><a class="fg-download" id="download-json" download="focus-group-summary.json">Download full summary JSON</a></dt>
        <dd>The discussion guide, transcript, participant journeys, and summary metrics.</dd></div>
      </dl>
      <button class="fg-print" id="print-report" type="button" hidden>Print / Save PDF</button>
"""
    panels = (
        ("debrief", "Debrief", "Executive debrief", executive(summary, people, locations, divergence_detail)),
        ("transcript", "Room transcript", "Full room transcript", topic_transcript(summary, people)),
        ("private", "What went unsaid", "What they thought but wouldn’t say out loud",
         private_reactions(summary, people, turns, locations, divergence_detail)),
        ("journeys", "Participant journeys", "Participant journeys and floor share", journeys(summary, people, turns, locations)),
        ("downloads", "Downloads", "Downloads", downloads),
    )
    tabs, panes = [], []
    for index, (identifier, label, heading, content) in enumerate(panels):
        selected = "true" if index == 0 else "false"
        tabs.append(f'<button type="button" role="tab" id="tab-{identifier}" aria-controls="{identifier}" '
                    f'aria-selected="{selected}" tabindex="{0 if index == 0 else -1}">{text(label)}</button>')
        panes.append(f'<section role="tabpanel" class="fg-pane" id="{identifier}" aria-labelledby="tab-{identifier}" tabindex="0">'
                     f'<h2>{text(heading)}</h2>{content}</section>')
    return DOCUMENT.substitute(
        title=text(summary["title"]), decision=text(summary["decision"]), panel=text(summary["panel"]["name"]),
        mode="focus group" if summary["mode"] == "focus_group" else "one-on-one interview",
        css=soundingroom.stylesheet() + STYLES, masthead=soundingroom.masthead("10", "Focus Group Moderator"),
        tabs="".join(tabs), panes="".join(panes), json_data=safe_json(summary),
        csv_data=safe_json(transcript_csv(summary, people, titles)),
        script=SCRIPT, script_hash=b64encode(sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.summary.resolve() == args.out.resolve():
            raise ValueError("output must be separate from inputs")
        write_text(args.out, render(read_json(args.summary)))
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
