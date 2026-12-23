#!/usr/bin/env python3
"""Render a self-contained SoundingRoom Ask the Panel readout."""

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from string import Template

import sys

_SKILLS = str(Path(__file__).resolve().parents[2])
if _SKILLS not in sys.path:
    sys.path.insert(0, _SKILLS)
import soundingroom_chrome as soundingroom  # noqa: E402

from aggregate_roundtable import REACTION_QUALITY_MESSAGES
from panel_io import mapping, read_json, write_text

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SCORING_CUTOFF = "Agree 7–10 · Neutral 4–6 · Disagree 0–3"
INTERVIEW_KEY = """<details class="report-key">
<summary>How to read this report</summary>
<p>Read the 1-on-1 transcript for the panelist’s reasoning and follow-up questions. The interview is a simulated perspective.</p>
</details>"""
READOUT_KEY = """
<details class="report-key">
<summary>How to read this report</summary>
<dl>
<div><dt>Consensus</dt><dd>These are themes where a majority of responding panelists shared the same reaction.</dd></div>
<div><dt>Segment fault lines</dt><dd>These show where audience segments split sharply on their overall reaction or a specific claim.</dd></div>
<div><dt>Stance distribution</dt><dd>This shows how many responses were supportive, mixed, or critical.</dd></div>
{claims_key}
<div><dt>Individual voices and 1-on-1 transcripts</dt><dd>Read each panelist's full response and reasoning, plus the conversations from any follow-up interviews.</dd></div>
</dl>
</details>"""
STYLES = """
.quality-alert { border-block: 1px solid var(--line); padding: .5rem 0; margin-block: 1rem; break-inside: avoid; }
.quality-alert p { margin: .25rem 0; }
.report-key { border-block: 1px solid var(--line); padding-block: 16px; margin-bottom: 24px; }
.report-key dl, .report-key dd { margin: 0; }
.report-key dl > div + div { margin-top: 8px; }
.report-key dt { font-weight: 700; }
.voice-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin-bottom: 12px; }
.voice-meta { color: var(--slate); font-size: var(--small); }
.voice-card h4 { margin-top: 16px; }
.voice-card .ratings { margin-bottom: 0; }
.critique-badge, .score-badge { border:1px solid var(--line);border-radius:4px;padding:.1rem .4rem;font-size:var(--small);display:inline-block }
.critique-badge.critical { color:var(--negative); background:var(--negative-tint); border-color:transparent }
.critique-badge.supportive { color:var(--positive); background:var(--positive-tint); border-color:transparent }
.critique-badge.mixed { color:var(--caution); background:var(--surface-muted); border-color:transparent }
.executive-verdict { font-size:1.125rem;margin-bottom:1rem }
.download-actions { display:flex;gap:.75rem;flex-wrap:wrap }
@media print {
  .voice-controls, #voice-status, #downloads, .pane [data-empty],
  .scope[data-scope]:not([data-scope=""]) { display: none !important; }
  .scope[data-scope=""], .pane [data-segment][hidden] { display: block !important; }
  body .voice-card { break-inside: auto; padding: 12px; }
  body .voice-card blockquote { break-inside: auto; font-size: 12pt; }
}
"""
VOICE_FILTER = """
(() => {
  const stance = document.getElementById('voice-stance');
  if (!stance) return;
  const segment = document.getElementById('segment-filter');
  const cards = [...document.querySelectorAll('.voice-card')];
  const status = document.getElementById('voice-status');
  function filterVoices() {
    let count = 0;
    for (const card of cards) {
      card.hidden = Boolean(
        (stance.value && card.dataset.stance !== stance.value) ||
        (segment.value && card.dataset.segment !== segment.value)
      );
      if (!card.hidden) count += 1;
    }
    status.textContent = count
      ? count + ' of ' + cards.length + ' responses shown'
      : 'No panelists match these filters.';
  }
  segment.addEventListener('change', filterVoices);
  stance.addEventListener('change', filterVoices);
  stance.parentElement.hidden = false;
  filterVoices();
})();
"""


def text(value):
    return escape(str(value), quote=True)


_NUMERIC_KEYS = frozenset({
    "n", "count", "mentions", "mean", "completed_calls", "planned_calls",
})


def number(value, label="value"):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    return value


def require_summary_numbers(value, label="summary"):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _NUMERIC_KEYS and item is not None:
                number(item, f"{label}.{key}")
            if key in {"counts", "score_counts", "shares"} and isinstance(item, dict):
                for nested_key, nested in item.items():
                    if nested is not None:
                        number(nested, f"{label}.{key}.{nested_key}")
            require_summary_numbers(item, f"{label}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            require_summary_numbers(item, f"{label}[{index}]")


def distribution_chart(distribution, summary=""):
    if not distribution["n"]:
        return '<p class="note">No responses in this view (n=0).</p>'
    pieces, legend = [], []
    for index, (category, share) in enumerate(distribution["shares"].items()):
        percent = 100 * share
        count = distribution["counts"][category]
        pieces.append(f'<span class="tone-{index}" style="--piece:{percent:.6f}%"></span>')
        denominator = f"{count} of {distribution['n']}" if distribution["n"] < 20 else f"{count} ({percent:.0f}%)"
        legend.append(f"<li>{text(category.title())} {denominator}</li>")
    return (
        f'<p class="note">n={distribution["n"]}{summary}</p>'
        '<div class="stack" aria-hidden="true">' + "".join(pieces) + "</div>"
        '<ul class="key">' + "".join(legend) + "</ul>"
    )


def score_histogram(claim):
    if claim.get("mean") is None:
        return ""
    scores = "".join(
        f'<li><span>{int(score)}</span><span class="score-track" aria-hidden="true">'
        f'<b style="--piece:{100 * count / claim["n"]:.6f}%"></b></span><span>{count}</span></li>'
        for score, count in claim["score_counts"].items()
    )
    return (
        f'<p class="stats">{SCORING_CUTOFF}</p>'
        +
        f'<details class="details"><summary>Score counts from 0 to 10</summary>'
        f'<ul class="scores" aria-label="Scores and counts">{scores}</ul></details>'
    )


def claim_cards(claims, *, nested=False):
    row_class = "claim-row" if nested else "card"
    cards = []
    for claim in claims:
        score = f' · Avg {claim["mean"]:.1f}/10' if claim.get("mean") is not None else ""
        cards.append(
            f'<article class="{row_class}"><h4 class="prose">{text(claim["text"])}</h4>'
            f'{distribution_chart(claim, score)}{score_histogram(claim)}</article>'
        )
    return "".join(cards)


def quotes(rows, panelists):
    if not rows:
        return '<p class="note">No objections were recorded in this view.</p>'
    entries = []
    stances = {row["job_id"]: row["stance"] for row in panelists}
    severity = {"critical": 0, "mixed": 1, "supportive": 2}

    def stance(row):
        return row.get("stance") or stances.get(row["job_id"], "")

    for row in sorted(rows, key=lambda row: severity.get(stance(row), 3)):
        label = stance(row)
        badge = f'<span class="critique-badge {text(label)}">{text(label.title())}</span>' if label else ""
        entries.append(
            f'<li>{badge}<blockquote>{text(row["quote"])}</blockquote>'
            f'<span class="attribution">{text(row["display_name"])} · '
            f'{text(row["segment_name"])}</span></li>'
        )
    return '<ul class="quote-list">' + "".join(entries) + "</ul>"


def theme_cards(themes, total):
    entries = []
    for theme in themes:
        label = "Resonated" if theme["direction"] == "resonates" else "Raised concern"
        sources = "".join(
            f'<li><q>{text(row["quote"])}</q> · {text(row["display_name"])} · '
            f'{text(row["segment_name"])}</li>'
            for row in theme["evidence"]
        )
        entries.append(
            f'<article class="card"><span class="eyebrow">{label} · '
            f'{theme["mentions"]} of {total} responses</span><h3>{text(theme["label"])}</h3>'
            f'<details class="details"><summary>Panelist quotes</summary>'
            f'<ul class="theme-evidence">{sources}</ul></details></article>'
        )
    return "".join(entries)


def segment_base(count, total):
    noun = "panelist" if count == 1 else "panelists"
    return f"{count} {noun} ({count / total:.0%} of panel)" if total else f"{count} {noun}"


def scope_block(group, segment_id, overview, panelists=(), total=0):
    if not overview:
        consensus = theme_cards(group["consensus"], group["stance"]["n"])
        other = theme_cards(group["other_themes"], group["stance"]["n"])
        no_majority = '<p class="note">No theme drew the same reaction from a majority in this view.</p>'
        more = f'<div class="gap"><h3>Other themes</h3>{other}</div>' if other else ""
        body = f'<h3>Consensus</h3>{consensus or no_majority}{more}'
    else:
        claims = claim_cards(group["claims"])
        claims_section = f'<div class="gap"><h3>Claim ratings</h3>{claims}</div>' if claims else ""
        stance_title = "Segment stance" if segment_id else "Overall stance"
        body = (
            f'<article class="card"><h3>{stance_title}</h3>{distribution_chart(group["stance"])}</article>'
            f'{claims_section}<div class="gap"><h3>Sharpest objections</h3>{quotes(group["objections"], panelists)}</div>'
        )
    segment_title = (
        f'<p class="eyebrow">{text(group["segment_name"])} · {segment_base(group["stance"]["n"], total)}</p>'
        if segment_id else ""
    )
    hidden = " hidden" if segment_id else ""
    return f'<div class="scope" data-scope="{text(segment_id)}"{hidden}>{segment_title}{body}</div>'


def fault_line_cards(lines, segments):
    if sum(bool(segment["stance"]["n"]) for segment in segments) < 2:
        return '<p class="note">At least two segments with responses are needed for a comparison.</p>'
    if not lines:
        return '<p class="note">No stance or claim split was observed between responding segments.</p>'
    entries = []
    for line in lines:
        splits = "".join(
            f'<div class="gap"><h4>{text(segment["segment_name"])} · '
            f'{segment["n"]} responses</h4>{distribution_chart(segment)}</div>'
            for segment in line["segments"]
        )
        entries.append(
            f'<article class="card"><h4 class="prose">{text(line["label"])}</h4>{splits}</article>'
        )
    return "".join(entries)


def segment_cards(segments, total):
    return "".join(
        f'<article class="card" data-segment="{text(row["segment_id"])}">'
        f'<h3>{text(row["segment_name"])}</h3>'
        f'<span class="eyebrow">{segment_base(row["stance"]["n"], total)}</span>'
        f'{distribution_chart(row["stance"])}{claim_cards(row["claims"], nested=True)}</article>'
        for row in segments
    )


def normalized_quote(value):
    return " ".join(str(value or "").casefold().strip('“”" ').split()).rstrip(".!? ")


def panelist_cards(panelists, claims):
    labels = {claim["claim_id"]: claim["text"] for claim in claims}
    entries = []
    for row in panelists:
        ratings = []
        for rating in row["ratings"]:
            label = f'{rating["score"]}/10' if "score" in rating else rating["agreement"].title()
            repeated = {normalized_quote(row["reaction"]), normalized_quote(row["objection"]), ""}
            why = f'<br>{text(rating["why"])}' if normalized_quote(rating["why"]) not in repeated else ""
            ratings.append(
                f'<li class="prose"><strong>{text(labels[rating["claim_id"]])}</strong> '
                f'<span class="score-badge">{text(label)}</span>{why}</li>'
            )
        reasoning = (
            '<h4>Claim ratings and reasoning</h4>'
            '<ul class="ratings">' + "".join(ratings) + '</ul>' if ratings else ""
        )
        objection = (
            f'<p class="prose"><strong>Objection</strong><br>{text(row["objection"])}</p>'
            if row["objection"] else ""
        )
        role = f' · {text(row["role_context"])}' if row.get("role_context") else ""
        entries.append(
            f'<article class="card voice-card" data-segment="{text(row["segment_id"])}" '
            f'data-stance="{text(row["stance"])}">'
            f'<h3>{text(row["display_name"])}</h3>'
            f'<p class="voice-meta">{text(row["segment_name"])}{role} · '
            f'{text(row["stance"].title())}</p>'
            f'<blockquote class="prose">{text(row["reaction"])}</blockquote>{objection}{reasoning}</article>'
        )
    return "".join(entries)


def follow_up_cards(follow_ups, panelists):
    entries = []
    by_job = {item["job_id"]: item for item in panelists}
    for row in follow_ups:
        source = by_job.get(row.get("job_id"), {})
        role = row.get("role_context") or source.get("role_context")
        role_line = f'<p class="voice-meta">{text(role)}</p>' if role else ""
        stance = row.get("stance") or source.get("stance")
        badge = f'<span class="critique-badge {text(stance)}">{text(stance.title())}</span>' if stance else ""
        turns = "".join(
            f'<li><p class="prose"><strong>{text(turn["question"])}</strong></p>'
            f'<p class="prose">{text(turn["answer"])}</p></li>'
            for turn in row["turns"]
        )
        entries.append(
            f'<article class="card" data-segment="{text(row["segment_id"])}">'
            f'<span class="eyebrow">{text(row["segment_name"])}</span>'
            f'<h3>{text(row["display_name"])}</h3>{role_line}{badge}<ol class="transcript">{turns}</ol></article>'
        )
    return "".join(entries)


def executive_verdict(summary, segment=None):
    group = segment or summary
    stance = group["stance"]
    counts = stance["counts"]
    title = f'{segment["segment_name"]} verdict' if segment else "Executive Verdict & Segment Split"
    overview = ", ".join(f"{count} {name}" for name, count in counts.items() if count)
    verdict = f"The {stance['n']} panelist responses were {overview}." if overview else "No panelists responded."
    if segment is None and summary["fault_lines"]:
        lines = summary["fault_lines"]
        leading = next((line for line in lines if line["kind"] == "stance"), lines[0])
        topic, category = (
            ("overall reaction", "supportive") if leading["kind"] == "stance"
            else (f'“{leading["label"]}”', "agree")
        )
        splits = [
            f"{item['segment_name']} ({item['counts'][category]} of {item['n']} {category})"
            for item in leading["segments"] if item["n"]
        ]
        verdict += f" The clearest segment difference on {topic} was {' versus '.join(splits)}."
    elif group["consensus"]:
        verdict += f' The most common theme was “{group["consensus"][0]["label"]}”.'
    sid = segment["segment_id"] if segment else ""
    return (
        f'<div class="card scope verdict-scope" data-scope="{text(sid)}"{" hidden" if sid else ""}>'
        f'<h3>{text(title)}</h3><p class="executive-verdict">{text(verdict)}</p></div>'
    )


def readout_panes(summary):
    content = summary["request"]["content"]
    stimulus = (
        f'<div class="context"><h3>What the audience saw</h3>'
        f'<p class="prose">{text(content)}</p></div>' if content else ""
    )
    segments = summary["segments"]
    if summary["mode"] == "interview":
        speakers = ", ".join(dict.fromkeys(row["display_name"] for row in summary["follow_ups"]))
        intro = f'<p><strong>Interviewed</strong> {text(speakers)}</p>'
        panes = [("overview", "Executive Summary", intro + stimulus + INTERVIEW_KEY)]
    else:
        panelists = summary["panelists"]
        total = summary["stance"]["n"]
        verdicts = [executive_verdict(summary)]
        overview = [scope_block(summary, "", True, panelists)]
        consensus = [scope_block(summary, "", False)]
        for segment in segments:
            verdicts.append(executive_verdict(summary, segment))
            overview.append(scope_block(segment, segment["segment_id"], True, panelists, total))
            consensus.append(scope_block(segment, segment["segment_id"], False, total=total))
        fault_lines = (
            '<div class="gap"><h3>Fault lines across segments</h3>'
            + fault_line_cards(summary["fault_lines"], segments) + "</div>"
        )
        panels = panelist_cards(summary["panelists"], summary["request"]["claims"])
        stances = "".join(
            f'<option value="{text(stance)}">{text(stance.title())}</option>'
            for stance in summary["stance"]["counts"]
        )
        voice_controls = (
            '<div class="voice-controls" hidden><label for="voice-stance">Filter by stance</label>'
            f'<select id="voice-stance"><option value="">All stances</option>{stances}</select></div>'
            '<p class="note" id="voice-status" role="status"></p>'
        )
        voices = voice_controls + panels if panels else '<p class="note">No panelists responded.</p>'
        claims_key = "<div><dt>Claim ratings</dt><dd>How panelists rated the claims you asked about.</dd></div>" if summary["claims"] else ""
        reading_key = READOUT_KEY.format(claims_key=claims_key)
        quality_messages = [
            REACTION_QUALITY_MESSAGES[code] for code in summary.get("response_quality", {}).get("warnings", [])
            if code in REACTION_QUALITY_MESSAGES
        ]
        quality_alert = (
            '<aside class="quality-alert" aria-label="Reaction quality alert">'
            + "".join(f"<p>{text(message)}</p>" for message in quality_messages)
            + "</aside>"
        ) if quality_messages else ""
        if summary.get("sampling_mode") == "verbalized_tail":
            quality_alert += (
                '<p class="note">Tail-prioritized sampling gives priority to responses with a stated '
                'probability of 0.10 or less when available. Each job contributes one response.</p>'
            )
        panes = [
            ("overview", "Executive Summary", quality_alert + '<div aria-live="polite">' + "".join(verdicts) + "</div>" + reading_key + stimulus + "".join(overview)),
            ("consensus", "Consensus & Fault Lines", "".join(consensus) + fault_lines),
            ("segments", "Segment Breakdown", f'<div data-filter-list>{segment_cards(segments, total)}</div>'),
            ("panelists", "Individual Voices", voices),
        ]
    if summary["follow_ups"]:
        cards = follow_up_cards(summary["follow_ups"], summary["panelists"])
        empty = '<p class="note" data-empty hidden>No follow-ups in this segment.</p>'
        panes.append(("follow-ups", "1-on-1 Follow-Ups", f'<div data-filter-list>{empty}{cards}</div>'))
    export = (
        '<p class="note">Download the complete readout with individual responses and any transcripts.</p>'
        '<div class="download-actions"><button type="button" class="button" id="download" hidden>Download JSON</button>'
        '<button type="button" class="button" id="download-csv" hidden>Download responses CSV</button></div>'
        '<noscript>Enable JavaScript to download the files.</noscript>'
    )
    return [*panes, ("downloads", "Downloads", export)]


def render(summary):
    summary = mapping(summary, "summary")
    if summary.get("schema_version") != "ask-the-panel-summary-v1":
        raise ValueError("expected ask-the-panel-summary-v1")
    require_summary_numbers(summary)
    label = "Audience defined for this test" if summary["panel_source"] == "provisional" else "Saved audience panel"
    if summary["panel_name"] == "Provisional audience":
        label = "Audience defined for this test"
    panel_name = summary["panel_name"] if summary["panel_name"] != "Provisional audience" else label
    caption = panel_name if panel_name == label else f"{panel_name} · {label}"
    if summary["mode"] == "roundtable":
        caption += f' · {summary["completed_calls"]} panelist responses'
        if summary["completed_calls"] < summary["planned_calls"]:
            caption += f' of {summary["planned_calls"]} planned'
    options = "".join(
        f'<option value="{text(row["segment_id"])}">{text(row["segment_name"])}</option>'
        for row in summary["segments"]
    )
    tabs, sections = [], []
    for identifier, title, content in readout_panes(summary):
        tabs.append(
            f'<button type="button" role="tab" id="tab-{identifier}" aria-controls="{identifier}">'
            f'{text(title)}</button>'
        )
        sections.append(
            f'<section class="pane" id="{identifier}" aria-labelledby="tab-{identifier}" tabindex="0">'
            f'<h2>{text(title)}</h2>{content}</section>'
        )
    # HTML's script data parser recognizes end tags regardless of JSON quoting.
    raw_json = json.dumps(summary, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    script = (ASSETS / "readout.js").read_text(encoding="utf-8")
    script += VOICE_FILTER
    return Template((ASSETS / "readout.html").read_text(encoding="utf-8")).substitute(
        question=text(summary["request"]["question"]),
        panel_caption=text(caption),
        segment_options=options,
        tabs="".join(tabs),
        sections="".join(sections),
        raw_json=raw_json,
        script=script,
        script_hash=b64encode(sha256(script.encode("utf-8")).digest()).decode("ascii"),
        studio=soundingroom.stylesheet() + STYLES,
        masthead=soundingroom.masthead("03", "Ask the Panel"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.out.resolve() == args.summary.resolve():
            raise ValueError("output must be separate from inputs")
        write_text(args.out, render(read_json(args.summary)))
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")

    print(f"Readout: {args.out}")


if __name__ == "__main__":
    main()
