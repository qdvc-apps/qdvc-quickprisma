"""Generates 05-final-result/report.html (fate table + PRISMA flow diagram)."""

from __future__ import annotations

import html
import json

from .html_ui import CSS as BASE_CSS

EXTRA_CSS = r"""
.tabs {
  display: flex; gap: 6px; padding: 0 26px; background: var(--card);
  border-bottom: 1px solid var(--rule-strong); position: sticky; top: 0; z-index: 30;
}
.tabs button {
  border: 0; background: none; padding: 14px 4px 11px; margin-right: 22px;
  font-family: var(--mono); font-size: 11.5px; letter-spacing: .16em;
  text-transform: uppercase; color: var(--ink-faint); border-bottom: 3px solid transparent;
}
.tabs button[aria-selected="true"] { color: var(--ink); border-bottom-color: var(--ink); }
.panel-page { padding: 24px 26px 80px; }
.panel-page[hidden] { display: none; }
.banner {
  border: 1px solid var(--rule-strong); border-left: 4px solid var(--ink);
  background: var(--card); padding: 12px 14px; margin-bottom: 20px; font-size: 13.5px;
}
.filters { display: flex; gap: 10px; align-items: center; margin-bottom: 14px; flex-wrap: wrap; }
.filters input[type="search"], .filters select {
  border: 1px solid var(--rule-strong); background: var(--card);
  border-radius: 3px; padding: 7px 9px;
}
table.fate { width: 100%; border-collapse: collapse; background: var(--card); font-size: 13px; }
table.fate th {
  position: sticky; top: 46px; background: var(--paper); text-align: left;
  font-family: var(--mono); font-size: 10.5px; letter-spacing: .1em; text-transform: uppercase;
  color: var(--ink-soft); padding: 9px 10px; border-bottom: 1px solid var(--rule-strong);
}
table.fate td { padding: 9px 10px; border-bottom: 1px solid var(--rule); vertical-align: top; }
table.fate tr.hidden { display: none; }
table.fate tr[data-fate="duplicate"] td { color: var(--ink-faint); }
.pill {
  display: inline-block; font-family: var(--mono); font-size: 10.5px; letter-spacing: .08em;
  text-transform: uppercase; padding: 2px 6px; border-radius: 2px; border: 1px solid var(--rule-strong);
  white-space: nowrap;
}
.pill.included { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
.pill.excluded, .pill.duplicate { color: var(--ink-soft); }
.pill.pending { border-style: dashed; }
.truncate { display: block; max-width: 46ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* ---------- PRISMA ---------- */
.prisma { max-width: 1080px; margin: 0 auto; }
.stage { display: grid; grid-template-columns: 30px 1fr; gap: 14px; }
.stage.bridge .rail-spacer { border: 0; background: none; }
.stage-label {
  border: 1px solid var(--rule-strong); background: var(--card);
  display: flex; align-items: center; justify-content: center;
}
.stage-label span {
  writing-mode: vertical-rl; transform: rotate(180deg);
  font-family: var(--mono); font-size: 10.5px; letter-spacing: .2em;
  text-transform: uppercase; color: var(--ink-soft);
}
.flow-row { display: grid; grid-template-columns: 1fr 58px 1fr; align-items: center; }
.flow-row.single { grid-template-columns: 1fr 58px 1fr; }
.box {
  border: 1px solid var(--ink); background: var(--card); padding: 12px 14px;
  font-size: 13.5px; line-height: 1.4;
}
.box h4 { margin: 0 0 6px; font-size: 13.5px; font-weight: 600; }
.box ul { margin: 4px 0 0; padding-left: 16px; }
.box ul.sources { list-style: none; padding-left: 0; }
.box li.group { margin-top: 6px; font-weight: 600; }
.box li.group > ul { font-weight: 400; margin-top: 2px; }
.box li.none { color: var(--ink-faint); font-style: italic; }
.box li { margin-bottom: 2px; }
.box .n { font-family: var(--mono); }
.box.soft { border-style: dashed; color: var(--ink-soft); }
.down { display: flex; justify-content: center; padding: 4px 0; }
.spacer-cell { }
.reason-line { display: flex; justify-content: space-between; gap: 12px; }
.chart-tools { display: flex; justify-content: flex-end; gap: 10px; margin: 0 auto 18px; max-width: 1080px; }
@media print {
  .tabs, .chart-tools, .filters, .toolbar { display: none !important; }
  body { background: #fff; }
  .panel-page { padding: 0; }
  #tab-flow { display: none !important; }
  #tab-prisma { display: block !important; }
}
"""

ARROW_DOWN = ('<svg width="14" height="30" viewBox="0 0 14 30" aria-hidden="true">'
              '<path d="M7 0 V22" stroke="#16191c" stroke-width="1.4" fill="none"/>'
              '<path d="M2.5 21 L7 29 L11.5 21 Z" fill="#16191c"/></svg>')
ARROW_RIGHT = ('<svg width="58" height="14" viewBox="0 0 58 14" aria-hidden="true">'
               '<path d="M0 7 H48" stroke="#16191c" stroke-width="1.4" fill="none"/>'
               '<path d="M47 2.5 L56 7 L47 11.5 Z" fill="#16191c"/></svg>')

JS = r"""
const rows = [...document.querySelectorAll("table.fate tbody tr")];
function applyFilters() {
  const needle = document.getElementById("fate-search").value.trim().toLowerCase();
  const fate = document.getElementById("fate-filter").value;
  let visible = 0;
  rows.forEach(row => {
    let show = fate === "all" || row.dataset.fate === fate;
    if (show && needle) show = row.dataset.haystack.includes(needle);
    row.classList.toggle("hidden", !show);
    if (show) visible += 1;
  });
  document.getElementById("fate-count").textContent =
    `${visible} of ${rows.length} rows`;
}
document.getElementById("fate-search").addEventListener("input", applyFilters);
document.getElementById("fate-filter").addEventListener("change", applyFilters);
applyFilters();

const tabs = [...document.querySelectorAll(".tabs button")];
tabs.forEach(tab => tab.addEventListener("click", () => {
  tabs.forEach(other => {
    const selected = other === tab;
    other.setAttribute("aria-selected", String(selected));
    document.getElementById(other.dataset.panel).hidden = !selected;
  });
}));

document.getElementById("download-fate").addEventListener("click", () => {
  const data = JSON.parse(document.getElementById("qp-fate").textContent);
  const columns = Object.keys(data[0] || {});
  const cell = value => {
    const text = String(value == null ? "" : value);
    return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  };
  const csv = [columns.join(",")]
    .concat(data.map(row => columns.map(column => cell(row[column])).join(",")))
    .join("\n") + "\n";
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "prisma-flow-table.csv";
  document.body.append(link); link.click(); link.remove();
});
document.getElementById("print-chart").addEventListener("click", () => window.print());
"""

FATE_COLUMNS = [
    ("source_group", "Source"),
    ("source_file", "Search source"),
    ("original_key", "Original key"),
    ("normalised_key", "Normalised key"),
    ("record", "Record"),
    ("prescreening", "Prescreening"),
    ("screening", "Screening"),
    ("classification", "Type"),
    ("quotes", "Quotes"),
    ("fate_label", "Outcome"),
]


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count == 1 else (plural or singular + "s")


def _box_sources(stats: dict) -> str:
    """One identification box, with each source file counted separately."""
    groups = [(stats["databases_label"], stats["databases_files"], stats["databases_total"]),
              (stats["other_label"], stats["other_files"], stats["other_total"])]
    blocks = []
    for label, per_file, total in groups:
        items = "".join(
            f'<li>{html.escape(name)}: <span class="n">n = {count}</span></li>'
            for name, count in per_file) or '<li class="none">no files</li>'
        blocks.append(f'<li class="group">{html.escape(label)} '
                      f'(<span class="n">n = {total}</span>)<ul>{items}</ul></li>')
    total = stats["databases_total"] + stats["other_total"]
    return (f'<div class="box"><h4>Records identified '
            f'(<span class="n">n = {total}</span>)</h4>'
            f'<ul class="sources">{"".join(blocks)}</ul></div>')


def _reason_box(title: str, total: int, reasons: list[tuple[str, int]],
                soft: bool = False) -> str:
    lines = "".join(
        f'<li><span class="reason-line"><span>{html.escape(reason)}</span>'
        f'<span class="n">n = {count}</span></span></li>'
        for reason, count in reasons)
    body = f"<ul>{lines}</ul>" if lines else ""
    css = "box soft" if soft else "box"
    return (f'<div class="{css}"><h4>{html.escape(title)} '
            f'(<span class="n">n = {total}</span>)</h4>{body}</div>')


def _row(main: str, side: str = "") -> str:
    side_cell = f'<div class="arrow">{ARROW_RIGHT}</div><div>{side}</div>' if side \
        else '<div class="spacer-cell"></div><div class="spacer-cell"></div>'
    return f'<div class="flow-row">{main}{side_cell}</div>'


def _down() -> str:
    return f'<div class="flow-row"><div class="down">{ARROW_DOWN}</div>' \
           f'<div class="spacer-cell"></div><div class="spacer-cell"></div></div>'


def _bridge() -> str:
    """A between-stage arrow, wrapped in the stage grid.

    Without the empty rail the arrow would centre on the full chart width while
    the arrows inside a stage centre on the narrower stage body, leaving the
    arrowheads on two different vertical lines.
    """
    return ('<div class="stage bridge"><div class="rail-spacer"></div>'
            f'<div class="stage-body">{_down()}</div></div>')


def build_prisma_html(stats: dict) -> str:
    duplicates_box = _reason_box("Records removed before screening",
                                 stats["duplicates"],
                                 [("Duplicate records removed", stats["duplicates"])])
    identification = ('<div class="stage"><div class="stage-label"><span>Identification'
                      '</span></div><div class="stage-body">'
                      f'{_row(_box_sources(stats), duplicates_box)}</div></div>')

    screening_rows = _row(
        f'<div class="box"><h4>Records screened '
        f'(<span class="n">n = {stats["screened"]}</span>)</h4></div>',
        _reason_box("Records excluded", stats["prescreen_excluded"],
                    stats["prescreen_reasons"]))
    screening_rows += _down()
    screening_rows += _row(
        f'<div class="box"><h4>Reports sought for retrieval '
        f'(<span class="n">n = {stats["sought"]}</span>)</h4></div>',
        _reason_box("Reports not retrieved", stats["not_retrieved"],
                    [("Full-text could not be retrieved", stats["not_retrieved"])]))
    screening_rows += _down()
    screening_rows += _row(
        f'<div class="box"><h4>Reports assessed for eligibility '
        f'(<span class="n">n = {stats["assessed"]}</span>)</h4></div>',
        _reason_box("Reports excluded", stats["screen_excluded"],
                    stats["screen_reasons"]))
    screening = ('<div class="stage"><div class="stage-label"><span>Screening</span>'
                 f'</div><div class="stage-body">{screening_rows}</div></div>')

    classification_items = "".join(
        f'<li>{html.escape(name.capitalize())}: <span class="n">n = {count}</span></li>'
        for name, count in stats["classifications"])
    if stats["unclassified"]:
        classification_items += ('<li>Not yet classified: <span class="n">'
                                 f'n = {stats["unclassified"]}</span></li>')
    included_box = (f'<div class="box"><h4>Studies included in review '
                    f'(<span class="n">n = {stats["included"]}</span>)</h4>'
                    + (f"<ul>{classification_items}</ul>" if classification_items else "")
                    + "</div>")
    included = ('<div class="stage"><div class="stage-label"><span>Included</span>'
                f'</div><div class="stage-body">{_row(included_box)}</div></div>')

    return ('<div class="prisma">' + identification + _bridge() + screening
            + _bridge() + included + '</div>')


def render_report(review_title: str, generated: str, stats: dict,
                  fate_rows: list[dict], warnings: list[str]) -> str:
    header_cells = "".join(f'<th scope="col">{html.escape(label)}</th>'
                           for _, label in FATE_COLUMNS)
    body_rows = []
    for row in fate_rows:
        haystack = " ".join(str(value) for value in row.values()).lower()
        cells = []
        for name, _ in FATE_COLUMNS:
            value = row.get(name, "")
            if name == "fate_label":
                cells.append(f'<td><span class="pill {row["fate"]}">'
                             f'{html.escape(str(value))}</span></td>')
            elif name in ("record", "prescreening", "screening"):
                cells.append(f'<td><span class="truncate" title="{html.escape(str(value))}">'
                             f'{html.escape(str(value))}</span></td>')
            elif name == "source_file":
                cells.append(f'<td title="{html.escape(str(row.get("source_filename", "")))}">'
                             f'{html.escape(str(value))}</td>')
            elif name in ("original_key", "normalised_key"):
                cells.append(f'<td class="mono">{html.escape(str(value))}</td>')
            else:
                cells.append(f"<td>{html.escape(str(value))}</td>")
        body_rows.append(f'<tr data-fate="{row["fate"]}" '
                         f'data-haystack="{html.escape(haystack, quote=True)}">'
                         + "".join(cells) + "</tr>")

    banner = ""
    if warnings:
        items = "".join(f"<li>{html.escape(text)}</li>" for text in warnings)
        banner = f'<div class="banner"><strong>Worth a look before you publish these numbers</strong><ul>{items}</ul></div>'

    fate_json = json.dumps(fate_rows, ensure_ascii=False).replace("<", "\\u003c")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PRISMA report · {html.escape(review_title)}</title>
<style>{BASE_CSS}{EXTRA_CSS}</style>
</head>
<body>
<nav class="tabs" role="tablist">
  <button type="button" role="tab" data-panel="tab-flow" aria-selected="true">Every record</button>
  <button type="button" role="tab" data-panel="tab-prisma" aria-selected="false">PRISMA chart</button>
</nav>

<section class="panel-page" id="tab-flow" role="tabpanel">
  {banner}
  <div class="filters">
    <select id="fate-filter" aria-label="Filter by outcome">
      <option value="all">All outcomes</option>
      <option value="included">Included in review</option>
      <option value="excluded">Excluded</option>
      <option value="duplicate">Duplicate</option>
      <option value="pending">Awaiting a decision</option>
    </select>
    <input id="fate-search" type="search" placeholder="Search any column" aria-label="Search the table">
    <span class="mono" id="fate-count"></span>
    <button class="btn" type="button" id="download-fate">Download table (CSV)</button>
  </div>
  <table class="fate">
    <thead><tr>{header_cells}</tr></thead>
    <tbody>{"".join(body_rows)}</tbody>
  </table>
</section>

<section class="panel-page" id="tab-prisma" role="tabpanel" hidden>
  <div class="chart-tools">
    <span class="brand-title">{html.escape(review_title)} · generated {html.escape(generated)}</span>
    <button class="btn" type="button" id="print-chart">Print chart</button>
  </div>
  {build_prisma_html(stats)}
</section>

<script id="qp-fate" type="application/json">{fate_json}</script>
<script>{JS}</script>
</body>
</html>
"""
