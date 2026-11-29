"""Generates the offline single-page screening interfaces.

One template serves both PRESCREENING and SCREENING; the differences are driven
by the embedded config block (labels, CSV filename, classification and quotes).
"""

from __future__ import annotations

import html
import json

CSS = r"""
:root {
  --ink: #16191c;
  --ink-soft: #5c656c;
  --ink-faint: #8d9599;
  --paper: #eef1ed;
  --card: #ffffff;
  --rule: #d2d8d2;
  --rule-strong: #b4bcb5;
  --accent: #1c5c4a;
  --accent-soft: #e4ece7;
  --focus: #0f3d31;
  --sans: "Helvetica Neue", Helvetica, Arial, sans-serif;
  --serif: "Iowan Old Style", "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif;
  --mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, monospace;
}
* { box-sizing: border-box; }
html { scroll-padding-top: calc(var(--masthead-height, 112px) + 40px); }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 15px;
  line-height: 1.45;
  -webkit-font-smoothing: antialiased;
}
button { font: inherit; color: inherit; cursor: pointer; }
input, select, textarea { font: inherit; color: inherit; }
:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }

/* ---------- masthead: a title bar over a slim toolbar ---------- */
/* Both bars sit in one sticky header, so the table header below can be pinned
   to the header's measured height (--masthead-height, set by the script). */
.masthead {
  position: sticky; top: 0; z-index: 40;
  background: var(--card);
  border-bottom: 1px solid var(--rule-strong);
  box-shadow: 0 1px 0 rgba(22, 25, 28, .04), 0 10px 22px -18px rgba(22, 25, 28, .55);
}
.titlebar {
  display: flex; align-items: center; gap: 12px 28px;
  padding: 11px 26px 10px;
}
.brand { flex: 0 1 auto; min-width: 0; max-width: 60%; }
.phase {
  font-family: var(--mono); font-size: 12px; font-weight: 600;
  letter-spacing: .22em; text-transform: uppercase;
  color: var(--card); background: var(--ink);
  padding: 5px 10px 4px; border-radius: 2px; display: inline-block;
}
.brand-title {
  margin: 6px 0 0; font-size: 14px; color: var(--ink-soft);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.brand-title strong { color: var(--ink); font-weight: 600; }

/* The meter takes whatever width the brand leaves, and never more: its ticks
   are allowed to shrink to nothing, so the strip can't push past its box
   however many records there are. */
.meter { flex: 1 1 320px; min-width: 0; }
.meter-label {
  display: flex; justify-content: space-between; align-items: baseline;
  flex-wrap: wrap; gap: 2px 16px;
  font-size: 12.5px; color: var(--ink-soft); margin-bottom: 6px;
}
.meter-label b { color: var(--ink); font-weight: 600; }
#warnings { color: #8a3a30; }
.spark {
  display: flex; gap: 1px; height: 22px; align-items: stretch;
  min-width: 0; overflow: hidden;
}
.spark.dense { gap: 0; }
.spark button {
  flex: 1 1 0; min-width: 0; padding: 0; border: 0; border-radius: 1px;
  background: #dfe4e0; transition: background .12s ease;
}
.spark.dense button { border-radius: 0; }
.spark button[data-state="INCLUDE"] { background: var(--accent); }
.spark button[data-state="EXCLUDE"] {
  background: repeating-linear-gradient(135deg, var(--ink-faint) 0 2px, #cfd5d0 2px 4px);
}
.spark button:hover { outline: 1px solid var(--ink); outline-offset: -1px; }

.toolbar {
  display: flex; align-items: center; flex-wrap: wrap; gap: 6px 8px;
  padding: 4px 26px;
  background: #f7f9f7;
  border-top: 1px solid var(--rule);
}
.toolbar input[type="search"], .toolbar select {
  height: 28px; border: 1px solid var(--rule-strong); background: var(--card);
  border-radius: 3px; padding: 0 8px; font-size: 13px;
}
.toolbar select { min-width: 0; }
.toolbar input[type="search"] { flex: 0 1 160px; min-width: 120px; }
.toolbar-actions { display: flex; gap: 8px; margin-left: auto; }
.toolbar-group { display: flex; align-items: center; gap: 4px; }
.toolbar .btn-slim { padding: 0 9px; }
.toolbar .icon-btn { width: 28px; padding: 0; font-size: 12px; }
.toolbar input#highlight { flex: 0 1 145px; min-width: 110px; }
/* Fixed width, so the toolbar doesn't reflow (and the page jump) while typing. */
.hl-count {
  font-size: 12px; color: var(--ink-soft); width: 6.5em; flex: none; padding: 0 2px;
  font-variant-numeric: tabular-nums; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; text-align: center;
}

/* Highlights from the highlight box (not the browser's own find). */
mark.hl {
  background: #ffe375; color: inherit; border-radius: 2px;
  box-shadow: 0 0 0 1px #e8c340;
}
mark.hl.current { background: #ffab2e; box-shadow: 0 0 0 2px #b86e00; }
.toolbar .btn { height: 28px; padding: 0 12px; font-size: 13px; }
@media (max-width: 760px) {
  .titlebar { flex-wrap: wrap; }
  .brand { max-width: 100%; }
  .meter { flex-basis: 100%; }
}
.btn {
  border: 1px solid var(--ink); background: var(--card);
  border-radius: 3px; padding: 8px 13px; font-size: 13.5px; font-weight: 500;
  white-space: nowrap;
}
.btn:hover { background: #f4f6f4; }
.btn:disabled { border-color: var(--rule-strong); color: var(--ink-faint); cursor: default; background: var(--card); }
.btn-primary { background: var(--ink); color: var(--card); border-color: var(--ink); }
.btn-primary:hover { background: #000; }
.hint {
  padding: 8px 26px; font-size: 12.5px; color: var(--ink-soft);
  background: var(--card); border-bottom: 1px solid var(--rule);
  display: flex; gap: 18px; flex-wrap: wrap;
}
.hint kbd {
  font-family: var(--mono); font-size: 11.5px; border: 1px solid var(--rule-strong);
  border-bottom-width: 2px; border-radius: 3px; padding: 1px 5px; background: var(--paper);
}

/* ---------- table ---------- */
main { padding: 22px 26px 60vh; }
table.records { width: 100%; border-collapse: collapse; table-layout: fixed; }
table.records col.col-spine { width: 58px; }
table.records col.col-decision { width: 356px; }
table.records thead th {
  position: sticky; top: var(--masthead-height, 112px); z-index: 20;
  background: var(--paper);
  font-family: var(--mono); font-size: 11px; letter-spacing: .16em;
  text-transform: uppercase; color: var(--ink-soft); font-weight: 600;
  text-align: left; padding: 8px 14px; border-bottom: 1px solid var(--rule-strong);
}
.th-split { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
/* A plain-text button: the header's monospaced capitals are for labels. */
.th-action {
  font-family: var(--sans); font-size: 12.5px; letter-spacing: 0; text-transform: none;
  font-weight: 500; color: var(--ink-soft); background: none; border: 0; padding: 0;
  text-decoration: underline; text-underline-offset: 2px; white-space: nowrap;
}
.th-action:hover { color: var(--ink); }
.th-action:disabled { visibility: hidden; }
table.records tbody tr { background: var(--card); }
table.records tbody tr.spacer { background: transparent; height: 10px; }
table.records tbody tr.spacer td { padding: 0; border: 0; }
td { vertical-align: top; padding: 16px 14px; border-bottom: 1px solid var(--rule); }
tr.row.hidden { display: none; }

/* spine: the signature element */
td.spine {
  padding: 16px 0 16px 14px;
  font-family: var(--mono); font-size: 12px; color: var(--ink-faint);
}
td.spine .rail {
  margin-top: 8px; width: 6px; min-height: 46px; height: calc(100% - 26px);
  background: #e3e7e3; border-radius: 3px;
}
tr.row[data-decision="INCLUDE"] td.spine .rail { background: var(--accent); }
tr.row[data-decision="EXCLUDE"] td.spine .rail {
  background: repeating-linear-gradient(135deg, var(--ink-faint) 0 3px, #e3e7e3 3px 6px);
}
tr.row[data-decision="EXCLUDE"] .record { opacity: .62; }
tr.row.focused { box-shadow: inset 3px 0 0 var(--ink); }
tr.row.focused td { background: #fbfcfb; }

.key-line { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; margin-bottom: 7px; }
.key {
  font-family: var(--mono); font-size: 13.5px; font-weight: 600;
  background: var(--paper); border: 1px solid var(--rule);
  padding: 2px 7px; border-radius: 3px;
}
.tag {
  font-family: var(--mono); font-size: 10.5px; letter-spacing: .1em;
  text-transform: uppercase; padding: 2px 6px; border-radius: 2px;
  border: 1px solid var(--rule-strong); color: var(--ink-soft);
}
.tag.loaded { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
.tag.edited { border-color: var(--ink); color: var(--card); background: var(--ink); }
.citation { font-family: var(--serif); font-size: 16px; line-height: 1.5; margin: 0 0 8px; }
.citation em { font-style: italic; }
code.doi, .mono { font-family: var(--mono); font-size: 13px; }
.abstract {
  font-family: var(--serif); font-size: 14.5px; color: #333a3d;
  border-left: 2px solid var(--rule); padding-left: 12px; margin: 8px 0 0;
}
.abstract.clamped { max-height: 4.6em; overflow: hidden; }
.abstract.empty { color: var(--ink-faint); font-style: italic; border-left-style: dotted; }
.more {
  border: 0; background: none; padding: 4px 0 0; font-size: 12.5px;
  color: var(--ink-soft); text-decoration: underline;
}

/* ---------- decision column ---------- */
td.decision { border-left: 1px solid var(--rule); }
.choice { display: flex; gap: 10px; }
.choice button {
  flex: 1; display: flex; flex-direction: column; align-items: center; gap: 5px;
  background: var(--card); border: 1px solid var(--rule-strong);
  border-radius: 4px; padding: 10px 4px 8px; color: var(--ink-faint);
}
.choice button:hover { border-color: var(--ink); color: var(--ink); }
.choice button svg { width: 38px; height: 38px; }
.choice button span {
  font-family: var(--mono); font-size: 10.5px; letter-spacing: .14em; text-transform: uppercase;
}
.choice button[aria-pressed="true"] { border-color: var(--ink); border-width: 2px; color: var(--ink); }
.choice button[aria-pressed="true"] .disc { fill: var(--ink); }
.choice button[aria-pressed="true"] .glyph { stroke: var(--card); }
.glyph { stroke: currentColor; stroke-width: 2; fill: none; stroke-linecap: round; }
.disc { stroke: currentColor; stroke-width: 2; fill: none; }

.panel { margin-top: 12px; }
.panel[hidden] { display: none; }
.field-label {
  display: block; font-family: var(--mono); font-size: 10.5px; letter-spacing: .12em;
  text-transform: uppercase; color: var(--ink-soft); margin-bottom: 5px;
}
.combo { position: relative; }
.combo input {
  width: 100%; border: 1px solid var(--rule-strong); border-radius: 3px;
  padding: 8px 9px; background: var(--card);
}
.combo input.missing { border-color: #8a3a30; background: #fdf6f5; }
.suggestions {
  position: absolute; left: 0; right: 0; top: calc(100% + 3px); z-index: 30;
  background: var(--card); border: 1px solid var(--ink); border-radius: 3px;
  max-height: 190px; overflow: auto; box-shadow: 0 12px 26px -18px rgba(0,0,0,.6);
}
.suggestions[hidden] { display: none; }
.suggestions button {
  display: block; width: 100%; text-align: left; border: 0; background: none;
  padding: 7px 9px; font-size: 13.5px; border-bottom: 1px solid var(--paper);
}
.suggestions button:last-child { border-bottom: 0; }
.suggestions button[aria-selected="true"], .suggestions button:hover { background: var(--accent-soft); }
.segmented { display: flex; border: 1px solid var(--rule-strong); border-radius: 3px; overflow: hidden; }
.segmented button {
  flex: 1; border: 0; background: var(--card); padding: 8px 4px;
  font-size: 12.5px; border-right: 1px solid var(--rule);
}
.segmented button:last-child { border-right: 0; }
.segmented button[aria-pressed="true"] { background: var(--ink); color: var(--card); }
.quotes { margin-top: 14px; }
.quote {
  border: 1px solid var(--rule); border-left: 3px solid var(--rule-strong);
  border-radius: 3px; padding: 8px; margin-bottom: 8px; background: #fcfdfc;
}
.quote-head { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; }
.quote-head input {
  flex: 1; border: 1px solid var(--rule-strong); border-radius: 3px; padding: 5px 7px;
  font-family: var(--mono); font-size: 12.5px;
}
.quote textarea {
  width: 100%; min-height: 68px; resize: vertical; font-family: var(--serif);
  font-size: 14px; border: 1px solid var(--rule-strong); border-radius: 3px; padding: 7px;
}
.icon-btn {
  border: 1px solid var(--rule-strong); background: var(--card); border-radius: 3px;
  padding: 4px 8px; font-size: 12px; color: var(--ink-soft);
}
.icon-btn:hover { border-color: var(--ink); color: var(--ink); }
.add-quote { width: 100%; border: 1px dashed var(--rule-strong); background: none; padding: 8px; border-radius: 3px; font-size: 13px; color: var(--ink-soft); }
.add-quote:hover { border-color: var(--ink); color: var(--ink); }
.visually-hidden {
  position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip: rect(0 0 0 0); white-space: nowrap;
}
.empty-state { padding: 40px 0; color: var(--ink-soft); font-family: var(--serif); font-size: 17px; }
/* Hidden below the bottom edge: the offset must clear the 22px margin as well
   as the toast's own height, or an empty toast peeks out as a dark square. */
.toast {
  position: fixed; bottom: 22px; left: 50%;
  transform: translateX(-50%) translateY(calc(100% + 30px));
  background: var(--ink); color: var(--card); padding: 11px 18px; border-radius: 4px;
  font-size: 13.5px; z-index: 60; max-width: 70ch;
  visibility: hidden; transition: transform .24s ease, visibility 0s linear .24s;
}
.toast.show {
  transform: translateX(-50%) translateY(0);
  visibility: visible; transition: transform .24s ease, visibility 0s;
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
"""

JS = r"""
const CONFIG = JSON.parse(document.getElementById("qp-config").textContent);
const RECORDS = JSON.parse(document.getElementById("qp-records").textContent);

const state = RECORDS.map(record => ({
  key: record.key,
  loaded: record.loaded,
  decision: record.loaded.decision || "",
  reason: record.loaded.reason || "",
  classification: record.loaded.classification || "",
  quotes: (record.loaded.quotes || []).map(quote => ({ ...quote })),
}));
const baseline = JSON.stringify(state);
let focusedIndex = -1;
let booting = true;
const rowElements = [];

const tbody = document.getElementById("rows");
const spark = document.getElementById("spark");
const toastElement = document.getElementById("toast");

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, ch => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}
function toast(message) {
  toastElement.textContent = message;
  toastElement.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => toastElement.classList.remove("show"), 4200);
}
function isDirty() { return JSON.stringify(state) !== baseline; }
function sameAsLoaded(index) {
  const item = state[index];
  const loaded = item.loaded;
  const quotesA = JSON.stringify(item.quotes);
  const quotesB = JSON.stringify((loaded.quotes || []).map(q => ({ ...q })));
  return item.decision === (loaded.decision || "")
    && item.reason === (loaded.reason || "")
    && item.classification === (loaded.classification || "")
    && quotesA === quotesB;
}

/* ---------- suggestions ---------- */
function reasonSuggestions() {
  const seen = new Map();
  for (const seed of CONFIG.seed_reasons || []) seen.set(seed.toLowerCase(), seed);
  for (const item of state) {
    const reason = (item.reason || "").trim();
    if (reason) seen.set(reason.toLowerCase(), reason);
  }
  for (const record of RECORDS) {
    const reason = ((record.loaded || {}).reason || "").trim();
    if (reason) seen.set(reason.toLowerCase(), reason);
  }
  return [...seen.values()].sort((a, b) => a.localeCompare(b));
}

function wireCombo(input, listbox, index) {
  let active = -1;
  const close = () => { listbox.hidden = true; active = -1; };
  const open = () => {
    const typed = input.value.trim().toLowerCase();
    const options = reasonSuggestions().filter(reason => {
      const lower = reason.toLowerCase();
      return lower !== typed && (!typed || lower.includes(typed));
    }).slice(0, 12);
    if (!options.length) { close(); return; }
    listbox.innerHTML = options.map(reason =>
      `<button type="button" role="option">${escapeHtml(reason)}</button>`).join("");
    [...listbox.children].forEach(button => {
      button.addEventListener("mousedown", event => {
        event.preventDefault();
        input.value = button.textContent;
        state[index].reason = button.textContent;
        refreshRow(index);
        close();
      });
    });
    listbox.hidden = false;
  };
  const move = step => {
    const options = [...listbox.children];
    if (!options.length) return;
    active = (active + step + options.length) % options.length;
    options.forEach((option, position) =>
      option.setAttribute("aria-selected", position === active));
    if (options[active].scrollIntoView) options[active].scrollIntoView({ block: "nearest" });
  };
  input.addEventListener("focus", open);
  input.addEventListener("input", () => {
    state[index].reason = input.value;
    input.classList.toggle("missing", state[index].decision === "EXCLUDE" && !input.value.trim());
    updateHeader();
    markRow(index);
    open();
  });
  input.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") { event.preventDefault(); if (listbox.hidden) open(); else move(1); }
    else if (event.key === "ArrowUp") { event.preventDefault(); move(-1); }
    else if (event.key === "Enter") {
      const options = [...listbox.children];
      if (!listbox.hidden && active >= 0 && options[active]) {
        event.preventDefault();
        input.value = options[active].textContent;
        state[index].reason = input.value;
        refreshRow(index);
      }
      close();
    } else if (event.key === "Escape") { close(); input.blur(); }
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

/* ---------- icons ---------- */
const TICK = `<svg viewBox="0 0 44 44" aria-hidden="true"><circle class="disc" cx="22" cy="22" r="18"/><path class="glyph" d="M13.5 22.5 l6 6 l11 -13"/></svg>`;
const CROSS = `<svg viewBox="0 0 44 44" aria-hidden="true"><circle class="disc" cx="22" cy="22" r="18"/><path class="glyph" d="M15 15 l14 14 M29 15 l-14 14"/></svg>`;

/* ---------- rows ---------- */
function buildRow(record, index) {
  const row = document.createElement("tr");
  row.className = "row";
  row.dataset.index = index;
  row.id = "record-" + index;

  const spine = document.createElement("td");
  spine.className = "spine";
  spine.innerHTML = `${index + 1}<div class="rail"></div>`;

  const record_cell = document.createElement("td");
  record_cell.className = "record";
  const abstract = record.abstract
    ? `<p class="abstract clamped">${escapeHtml(record.abstract)}</p>
       <button type="button" class="more">Show full abstract</button>`
    : `<p class="abstract empty">No abstract in the source record.</p>`;
  record_cell.innerHTML = `
    <div class="key-line">
      <span class="key">${escapeHtml(record.key)}</span>
      <span class="tag state-tag" hidden></span>
      <span class="tag mono-tag">${escapeHtml(record.source_group)}</span>
    </div>
    <p class="citation">${record.citation_html}</p>
    ${abstract}`;

  const decision_cell = document.createElement("td");
  decision_cell.className = "decision";
  const quotesBlock = CONFIG.features.quotes ? `
    <div class="panel include-panel quotes-panel" hidden>
      <span class="field-label">Quotes</span>
      <div class="quotes"></div>
      <button type="button" class="add-quote">+ Add quote</button>
    </div>` : "";
  const classBlock = CONFIG.features.classification ? `
    <div class="panel include-panel" hidden>
      <span class="field-label">Type of paper</span>
      <div class="segmented classification">
        <button type="button" data-value="empirical">Empirical</button>
        <button type="button" data-value="conceptual">Conceptual</button>
        <button type="button" data-value="design">Design</button>
      </div>
    </div>` : "";
  decision_cell.innerHTML = `
    <div class="choice">
      <button type="button" class="pick" data-value="INCLUDE" aria-pressed="false">
        ${TICK}<span>Include</span></button>
      <button type="button" class="pick" data-value="EXCLUDE" aria-pressed="false">
        ${CROSS}<span>Exclude</span></button>
    </div>
    <div class="panel exclude-panel" hidden>
      <label class="field-label" for="reason-${index}">Reason for exclusion</label>
      <div class="combo">
        <input id="reason-${index}" type="text" autocomplete="off" role="combobox"
               aria-expanded="false" placeholder="e.g. Not peer-reviewed">
        <div class="suggestions" role="listbox" hidden></div>
      </div>
    </div>
    ${classBlock}${quotesBlock}`;

  row.append(spine, record_cell, decision_cell);

  const more = record_cell.querySelector(".more");
  if (more) {
    more.addEventListener("click", () => {
      const paragraph = record_cell.querySelector(".abstract");
      setAbstractOpen(row, paragraph.classList.contains("clamped"));
      updateAbstractsButton();
    });
  }
  row.querySelectorAll(".pick").forEach(button => {
    button.addEventListener("click", () => setDecision(index, button.dataset.value));
  });
  const reasonInput = row.querySelector(".exclude-panel input");
  wireCombo(reasonInput, row.querySelector(".suggestions"), index);
  row.querySelectorAll(".classification button").forEach(button => {
    button.addEventListener("click", () => {
      state[index].classification =
        state[index].classification === button.dataset.value ? "" : button.dataset.value;
      refreshRow(index);
    });
  });
  const add = row.querySelector(".add-quote");
  if (add) {
    add.addEventListener("click", () => {
      state[index].quotes.push({ pages: "", text: "" });
      renderQuotes(index);
      markRow(index);
      const areas = row.querySelectorAll(".quote textarea");
      if (areas.length) areas[areas.length - 1].focus();
    });
  }
  row.addEventListener("mousedown", () => setFocus(index, false));
  return row;
}

function renderQuotes(index) {
  const row = rowElements[index];
  const container = row.querySelector(".quotes");
  if (!container) return;
  container.innerHTML = "";
  state[index].quotes.forEach((quote, position) => {
    const block = document.createElement("div");
    block.className = "quote";
    block.innerHTML = `
      <div class="quote-head">
        <input type="text" value="${escapeHtml(quote.pages)}" placeholder="p. 214 or 214-216"
               aria-label="Page numbers for quote ${position + 1}">
        <button type="button" class="icon-btn remove">Remove</button>
      </div>
      <textarea placeholder="Paste the quoted passage" aria-label="Quote ${position + 1}">${escapeHtml(quote.text)}</textarea>`;
    block.querySelector("input").addEventListener("input", event => {
      state[index].quotes[position].pages = event.target.value;
      markRow(index); updateHeader();
    });
    block.querySelector("textarea").addEventListener("input", event => {
      state[index].quotes[position].text = event.target.value;
      markRow(index); updateHeader();
    });
    block.querySelector(".remove").addEventListener("click", () => {
      state[index].quotes.splice(position, 1);
      renderQuotes(index); markRow(index); updateHeader();
    });
    container.append(block);
  });
}

function setDecision(index, value) {
  state[index].decision = state[index].decision === value ? "" : value;
  if (state[index].decision !== "EXCLUDE") state[index].reason = "";
  if (state[index].decision !== "INCLUDE") {
    state[index].classification = "";
    state[index].quotes = [];
  }
  refreshRow(index);
  if (state[index].decision === "EXCLUDE") {
    const input = rowElements[index].querySelector(".exclude-panel input");
    if (input) input.focus();
  }
}

function markRow(index) {
  const row = rowElements[index];
  const tag = row.querySelector(".state-tag");
  const loaded = state[index].loaded;
  const hadLoaded = Boolean(loaded.decision || loaded.reason
    || loaded.classification || (loaded.quotes || []).length);
  if (!sameAsLoaded(index)) {
    tag.hidden = false; tag.className = "tag state-tag edited"; tag.textContent = "edited";
  } else if (hadLoaded) {
    tag.hidden = false; tag.className = "tag state-tag loaded"; tag.textContent = "loaded";
  } else {
    tag.hidden = true;
  }
}

function refreshRow(index) {
  const item = state[index];
  const row = rowElements[index];
  row.dataset.decision = item.decision;
  row.querySelectorAll(".pick").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.value === item.decision));
  });
  const excludePanel = row.querySelector(".exclude-panel");
  excludePanel.hidden = item.decision !== "EXCLUDE";
  const reasonInput = excludePanel.querySelector("input");
  if (reasonInput.value !== item.reason) reasonInput.value = item.reason;
  reasonInput.classList.toggle("missing", item.decision === "EXCLUDE" && !item.reason.trim());
  row.querySelectorAll(".include-panel").forEach(panel => {
    panel.hidden = item.decision !== "INCLUDE";
  });
  row.querySelectorAll(".classification button").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.value === item.classification));
  });
  renderQuotes(index);
  markRow(index);
  if (!booting) { updateHeader(); applyFilter(); }
}

/* ---------- header ---------- */
function counts() {
  let included = 0, excluded = 0, missingReason = 0, quotes = 0;
  for (const item of state) {
    if (item.decision === "INCLUDE") included += 1;
    if (item.decision === "EXCLUDE") {
      excluded += 1;
      if (!item.reason.trim()) missingReason += 1;
    }
    quotes += item.quotes.filter(quote => quote.text.trim()).length;
  }
  return { included, excluded, missingReason, quotes,
           undecided: state.length - included - excluded };
}

function updateHeader() {
  const summary = counts();
  document.getElementById("tally").innerHTML =
    `<b>${summary.included}</b> included · <b>${summary.excluded}</b> excluded · `
    + `<b>${summary.undecided}</b> to go`
    + (CONFIG.features.quotes ? ` · <b>${summary.quotes}</b> quotes` : "");
  document.getElementById("warnings").textContent = summary.missingReason
    ? `${summary.missingReason} exclusion${summary.missingReason === 1 ? "" : "s"} still need a reason`
    : "";
  [...spark.children].forEach((tick, index) => {
    tick.dataset.state = state[index].decision || "";
  });
  document.getElementById("reset").disabled = !isDirty();
}

/* ---------- filter ---------- */
function applyFilter() {
  const mode = document.getElementById("filter").value;
  const needle = document.getElementById("search").value.trim().toLowerCase();
  let visible = 0;
  RECORDS.forEach((record, index) => {
    const row = rowElements[index];
    const item = state[index];
    let show = true;
    if (mode === "undecided") show = !item.decision;
    else if (mode === "included") show = item.decision === "INCLUDE";
    else if (mode === "excluded") show = item.decision === "EXCLUDE";
    else if (mode === "needs-reason") show = item.decision === "EXCLUDE" && !item.reason.trim();
    if (show && needle) show = record.haystack.includes(needle);
    row.classList.toggle("hidden", !show);
    if (show) visible += 1;
  });
  document.getElementById("empty").hidden = visible > 0;
  updateHighlightCount();  // the filter changes which highlights can be reached
}

/* ---------- keyboard ---------- */
function visibleIndexes() {
  return RECORDS.map((_, index) => index).filter(index =>
    !rowElements[index].classList.contains("hidden"));
}
function setFocus(index, scroll = true) {
  focusedIndex = index;
  rowElements.forEach((row, position) => row.classList.toggle("focused", position === index));
  if (scroll) {
    const row = rowElements[index];
    if (row && row.scrollIntoView) row.scrollIntoView({ block: "center", behavior: "smooth" });
  }
}
function step(direction) {
  const list = visibleIndexes();
  if (!list.length) return;
  const position = list.indexOf(focusedIndex);
  const next = position === -1 ? list[0] : list[Math.min(list.length - 1, Math.max(0, position + direction))];
  setFocus(next);
}
document.addEventListener("keydown", event => {
  const tag = (event.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key === "j" || event.key === "ArrowDown") { event.preventDefault(); step(1); }
  else if (event.key === "k" || event.key === "ArrowUp") { event.preventDefault(); step(-1); }
  else if (event.key === "i" && focusedIndex >= 0) { setDecision(focusedIndex, "INCLUDE"); }
  else if (event.key === "e" && focusedIndex >= 0) { setDecision(focusedIndex, "EXCLUDE"); }
  else if (event.key === "/") { event.preventDefault(); document.getElementById("search").focus(); }
  else if (event.key === "h") { event.preventDefault(); highlightInput.focus(); highlightInput.select(); }
  else if (event.key === "a") { toggleAllAbstracts(); }
});

/* ---------- abstracts ---------- */
function setAbstractOpen(row, open) {
  const paragraph = row.querySelector(".abstract:not(.empty)");
  if (!paragraph) return;
  paragraph.classList.toggle("clamped", !open);
  updateMoreButton(row);
}
function updateMoreButton(row) {
  const paragraph = row.querySelector(".abstract:not(.empty)");
  const more = row.querySelector(".more");
  if (!paragraph || !more) return;
  if (!paragraph.classList.contains("clamped")) { more.textContent = "Hide abstract"; return; }
  // A collapsed abstract can hide highlights, so say how many are out of view.
  // Without layout (as in tests) every highlight counts as hidden.
  const box = paragraph.getBoundingClientRect();
  const marks = [...paragraph.querySelectorAll("mark.hl")].filter(mark =>
    !box.height || mark.getBoundingClientRect().bottom > box.bottom + 1).length;
  more.textContent = "Show full abstract"
    + (marks ? ` · ${marks} hidden highlight${marks === 1 ? "" : "s"}` : "");
}
function anyAbstractCollapsed() {
  return Boolean(document.querySelector("#rows .abstract.clamped"));
}
function updateAbstractsButton() {
  const button = document.getElementById("abstracts");
  const collapsed = anyAbstractCollapsed();
  // The button expands everything while anything is collapsed, so a mix of
  // open and closed abstracts always has one obvious next step.
  button.textContent = collapsed ? "Expand all abstracts" : "Collapse all abstracts";
  button.setAttribute("aria-pressed", String(!collapsed));
  button.disabled = !document.querySelector("#rows .abstract:not(.empty)");
}
function toggleAllAbstracts() {
  const open = anyAbstractCollapsed();
  rowElements.forEach(row => setAbstractOpen(row, open));
  updateAbstractsButton();
  toast(open ? "All abstracts expanded" : "All abstracts collapsed");
}
document.getElementById("abstracts").addEventListener("click", toggleAllAbstracts);

/* ---------- highlight ---------- */
/* Wraps every case-insensitive match of the typed text in <mark>, across the
   key, citation and abstract of every record. Unlike the filter box it hides
   nothing. Text typed into form fields (reasons, quotes) can't be marked up. */
const HIGHLIGHT_MIN = 2;
const highlightInput = document.getElementById("highlight");
let highlightMarks = [];
let currentMark = -1;
let highlightTimer = null;

function escapeRegExp(text) { return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
// Each element is saved before it is marked up and restored wholesale, which is
// exact by construction and much faster than unwrapping thousands of marks.
// (These elements hold no event listeners; the "Show full abstract" button is
// a sibling, not a child.)
const unmarked = new Map();
function clearHighlights() {
  unmarked.forEach((html, element) => { element.innerHTML = html; });
  unmarked.clear();
  highlightMarks = [];
  currentMark = -1;
}
function markText(root, pattern) {
  pattern.lastIndex = 0;
  if (!pattern.test(root.textContent)) return;
  unmarked.set(root, root.innerHTML);
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  nodes.forEach(node => {
    const text = node.nodeValue;
    pattern.lastIndex = 0;
    if (!pattern.test(text)) return;
    pattern.lastIndex = 0;
    const fragment = document.createDocumentFragment();
    let last = 0, match;
    while ((match = pattern.exec(text))) {
      if (match.index > last) fragment.append(text.slice(last, match.index));
      const mark = document.createElement("mark");
      mark.className = "hl";
      mark.textContent = match[0];
      fragment.append(mark);
      last = match.index + match[0].length;
    }
    if (last < text.length) fragment.append(text.slice(last));
    node.replaceWith(fragment);
  });
}
function applyHighlight() {
  clearTimeout(highlightTimer);
  highlightTimer = null;
  clearHighlights();
  const term = highlightInput.value.trim();
  if (term.length >= HIGHLIGHT_MIN) {
    const pattern = new RegExp(escapeRegExp(term), "gi");
    rowElements.forEach(row => {
      row.querySelectorAll(".key, .citation, .abstract:not(.empty)")
        .forEach(element => markText(element, pattern));
    });
    highlightMarks = [...document.querySelectorAll("#rows mark.hl")];
  }
  rowElements.forEach(updateMoreButton);
  updateHighlightCount();
}
function visibleMarks() {
  return highlightMarks.filter(mark => !mark.closest("tr.hidden"));
}
function updateHighlightCount() {
  const label = document.getElementById("highlight-count");
  const term = highlightInput.value.trim();
  const marks = visibleMarks();
  const current = marks.indexOf(highlightMarks[currentMark]);
  const rowsHit = new Set(marks.map(mark => mark.closest("tr.row"))).size;
  let detail = "";
  if (!term) label.textContent = "";
  else if (term.length < HIGHLIGHT_MIN) {
    label.textContent = `${HIGHLIGHT_MIN}+ letters`;
    detail = `Type at least ${HIGHLIGHT_MIN} letters to highlight`;
  } else if (!marks.length) {
    label.textContent = highlightMarks.length ? "none shown" : "no matches";
    if (highlightMarks.length) detail = "Every match is in a record the filter hides";
  } else {
    label.textContent = current >= 0 ? `${current + 1} of ${marks.length}`
      : `${marks.length} match${marks.length === 1 ? "" : "es"}`;
    detail = `${marks.length} match${marks.length === 1 ? "" : "es"} in ${rowsHit} `
      + `record${rowsHit === 1 ? "" : "s"}`;
    if (marks.length < highlightMarks.length)
      detail += ` (${highlightMarks.length - marks.length} more in records the filter hides)`;
  }
  label.title = detail;
  document.getElementById("highlight-prev").disabled = !marks.length;
  document.getElementById("highlight-next").disabled = !marks.length;
}
function stepHighlight(direction) {
  if (highlightTimer) applyHighlight();
  const marks = visibleMarks();
  if (!marks.length) return;
  const position = marks.indexOf(highlightMarks[currentMark]);
  const next = position === -1
    ? (direction > 0 ? 0 : marks.length - 1)
    : (position + direction + marks.length) % marks.length;
  if (currentMark >= 0) highlightMarks[currentMark].classList.remove("current");
  const mark = marks[next];
  currentMark = highlightMarks.indexOf(mark);
  mark.classList.add("current");
  const row = mark.closest("tr.row");
  if (mark.closest(".abstract.clamped")) { setAbstractOpen(row, true); updateAbstractsButton(); }
  setFocus(Number(row.dataset.index), false);
  if (mark.scrollIntoView) mark.scrollIntoView({ block: "center", behavior: "smooth" });
  updateHighlightCount();
}
highlightInput.addEventListener("input", () => {
  clearTimeout(highlightTimer);
  // Short pause while typing, so a long page isn't re-marked on every key.
  highlightTimer = setTimeout(applyHighlight, 160);
});
highlightInput.addEventListener("keydown", event => {
  if (event.key === "Enter") { event.preventDefault(); stepHighlight(event.shiftKey ? -1 : 1); }
  else if (event.key === "Escape") {
    event.preventDefault();
    highlightInput.value = "";
    applyHighlight();
    highlightInput.blur();
  }
});
highlightInput.addEventListener("search", applyHighlight);  // the search field's own clear button
document.getElementById("highlight-next").addEventListener("click", () => stepHighlight(1));
document.getElementById("highlight-prev").addEventListener("click", () => stepHighlight(-1));

/* ---------- download ---------- */
function csvCell(value) {
  const text = String(value == null ? "" : value);
  return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
}
function download(filename, text, type) {
  const blob = new Blob([text], { type: type || "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = filename;
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
function buildCsv() {
  const columns = CONFIG.columns;
  const lines = [columns.join(",")];
  state.forEach(item => {
    const values = {
      bibtex_key: item.key,
      decision: item.decision,
      exclusion_reason: item.decision === "EXCLUDE" ? item.reason.trim() : "",
      classification: item.decision === "INCLUDE" ? item.classification : "",
      quote_count: item.decision === "INCLUDE"
        ? item.quotes.filter(quote => quote.text.trim()).length : 0,
    };
    lines.push(columns.map(column => csvCell(values[column])).join(","));
  });
  return lines.join("\n") + "\n";
}
function buildQuotesYaml() {
  const lines = ["# quickprisma quotes bundle",
    "# Save as user-manual-data/quotes-bundle.yaml; quickprisma splits it into",
    "# user-manual-data/quotes/{bibtex_key}.yaml on the next run.", "records:"];
  state.forEach(item => {
    const quotes = item.quotes.filter(quote => quote.text.trim());
    if (item.decision !== "INCLUDE" || !quotes.length) return;
    lines.push(`  ${item.key}:`);
    quotes.forEach(quote => {
      lines.push(`    - pages: "${quote.pages.replace(/"/g, "'")}"`);
      lines.push("      text: |");
      quote.text.replace(/\r\n/g, "\n").split("\n").forEach(line => {
        lines.push(("        " + line).replace(/\s+$/, ""));
      });
    });
  });
  return lines.join("\n") + "\n";
}
document.getElementById("download").addEventListener("click", () => {
  download(CONFIG.csv_filename, buildCsv(), "text/csv;charset=utf-8");
  let message = `${CONFIG.csv_filename} downloaded — save it to user-manual-data/`;
  if (CONFIG.features.quotes && counts().quotes > 0) {
    setTimeout(() => download("quotes-bundle.yaml", buildQuotesYaml(),
      "text/yaml;charset=utf-8"), 700);
    message = `${CONFIG.csv_filename} and quotes-bundle.yaml downloaded — save both to user-manual-data/`;
  }
  toast(message);
});
document.getElementById("reset").addEventListener("click", () => {
  if (isDirty() && !confirm("Discard this session's changes and go back to the decisions loaded from CSV?")) return;
  const restored = JSON.parse(baseline);
  restored.forEach((item, index) => { state[index] = item; });
  RECORDS.forEach((_, index) => refreshRow(index));
  toast("Restored the decisions loaded from CSV.");
});
document.getElementById("filter").addEventListener("change", applyFilter);
document.getElementById("search").addEventListener("input", applyFilter);
window.addEventListener("beforeunload", event => {
  if (!isDirty()) return;
  event.preventDefault();
  event.returnValue = "";
});

/* ---------- layout ---------- */
/* The table header is pinned just below the masthead, whose height depends on
   the window width (the toolbar can wrap), so measure it rather than guess.
   The tick strip drops its gaps once there is less than 3px per record: 1px
   gaps alone would otherwise outgrow the strip on a large review. */
const masthead = document.getElementById("masthead");
function layout() {
  const height = masthead.getBoundingClientRect().height;
  if (height) document.documentElement.style.setProperty("--masthead-height", height + "px");
  spark.classList.toggle("dense", spark.clientWidth < RECORDS.length * 3);
}
if (typeof ResizeObserver === "function") {
  const observer = new ResizeObserver(layout);
  observer.observe(masthead);
  observer.observe(spark);
} else {
  window.addEventListener("resize", layout);
}

/* ---------- boot ---------- */
RECORDS.forEach((record, index) => {
  const row = buildRow(record, index);
  rowElements.push(row);
  tbody.append(row);
  const tick = document.createElement("button");
  tick.type = "button";
  tick.title = record.key;
  tick.addEventListener("click", () => setFocus(index));
  spark.append(tick);
});
RECORDS.forEach((_, index) => refreshRow(index));
booting = false;
updateHeader();
applyFilter();
updateAbstractsButton();
layout();
"""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__PHASE_TITLE__ · __REVIEW_TITLE__</title>
<style>__CSS__</style>
</head>
<body>
<header class="masthead" id="masthead">
  <div class="titlebar">
    <div class="brand">
      <span class="phase">__PHASE_LABEL__</span>
      <p class="brand-title" title="__REVIEW_TITLE__ · __COUNT__ records · generated __GENERATED__"><strong>__REVIEW_TITLE__</strong> · __COUNT__ records · generated __GENERATED__</p>
    </div>
    <div class="meter">
      <div class="meter-label"><span id="tally"></span><span id="warnings"></span></div>
      <div class="spark" id="spark" aria-label="Decision progress; each tick is one record"></div>
    </div>
  </div>
  <div class="toolbar" role="toolbar" aria-label="Records">
    <label class="visually-hidden" for="filter">Filter</label>
    <select id="filter" aria-label="Filter records">
      <option value="all">All records</option>
      <option value="undecided">Undecided</option>
      <option value="included">Included</option>
      <option value="excluded">Excluded</option>
      <option value="needs-reason">Missing a reason</option>
    </select>
    <input id="search" type="search" placeholder="Filter by key or title" aria-label="Show only records matching">
    <div class="toolbar-group" role="search" aria-label="Highlight">
      <input id="highlight" type="search" placeholder="Highlight…" aria-label="Highlight text on the page"
             aria-describedby="highlight-count" autocomplete="off">
      <span class="hl-count" id="highlight-count" aria-live="polite"></span>
      <button class="btn icon-btn" id="highlight-prev" type="button" title="Previous highlight (Shift+Enter)" aria-label="Previous highlight" disabled>&#9650;</button>
      <button class="btn icon-btn" id="highlight-next" type="button" title="Next highlight (Enter)" aria-label="Next highlight" disabled>&#9660;</button>
    </div>
    <div class="toolbar-actions">
      <button class="btn" id="reset" type="button">Restore loaded decisions</button>
      <button class="btn btn-primary" id="download" type="button" title="__DOWNLOAD_TITLE__">Download decisions</button>
    </div>
  </div>
</header>
<div class="hint">
  <span><kbd>j</kbd> <kbd>k</kbd> move</span>
  <span><kbd>i</kbd> include</span>
  <span><kbd>e</kbd> exclude</span>
  <span><kbd>/</kbd> filter</span>
  <span><kbd>h</kbd> highlight</span>
  <span><kbd>a</kbd> expand/collapse abstracts</span>
  <span>__WORKFLOW_HINT__</span>
</div>
<main>
  <table class="records">
    <colgroup><col class="col-spine"><col><col class="col-decision"></colgroup>
    <thead>
      <tr><th scope="col">#</th><th scope="col"><div class="th-split"><span>Record</span><button class="th-action" id="abstracts" type="button" aria-pressed="false">Expand all abstracts</button></div></th><th scope="col">__DECISION_HEADER__</th></tr>
    </thead>
    <tbody id="rows"></tbody>
  </table>
  <p class="empty-state" id="empty" hidden>Nothing matches this filter.</p>
</main>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<script id="qp-config" type="application/json">__CONFIG_JSON__</script>
<script id="qp-records" type="application/json">__RECORDS_JSON__</script>
<script>__JS__</script>
</body>
</html>
"""


def _json_block(payload: object) -> str:
    text = json.dumps(payload, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render_page(phase: str, review_title: str, generated: str,
                records: list[dict], seed_reasons: list[str]) -> str:
    is_screening = phase == "screening"
    config = {
        "phase": phase,
        "csv_filename": f"decisions-{phase}.csv",
        "columns": (["bibtex_key", "decision", "exclusion_reason", "classification",
                     "quote_count"] if is_screening
                    else ["bibtex_key", "decision", "exclusion_reason"]),
        "seed_reasons": seed_reasons,
        "features": {"classification": is_screening, "quotes": is_screening},
    }
    workflow_hint = ("Save the download to user-manual-data/decisions-screening.csv "
                     "(and quotes-bundle.yaml alongside it)."
                     if is_screening else
                     "Save the download to user-manual-data/decisions-prescreening.csv.")
    replacements = {
        "__CSS__": CSS,
        "__JS__": JS,
        "__PHASE_LABEL__": phase.upper(),
        "__PHASE_TITLE__": phase.capitalize(),
        "__REVIEW_TITLE__": html.escape(review_title),
        "__COUNT__": str(len(records)),
        "__GENERATED__": html.escape(generated),
        "__CSV_NAME__": config["csv_filename"],
        "__DOWNLOAD_TITLE__": (f"Saves {config['csv_filename']} and quotes-bundle.yaml"
                               if is_screening else f"Saves {config['csv_filename']}"),
        "__DECISION_HEADER__": "Decision, reason, classification and quotes"
                               if is_screening else "Decision and reason",
        "__WORKFLOW_HINT__": workflow_hint,
        "__CONFIG_JSON__": _json_block(config),
        "__RECORDS_JSON__": _json_block(records),
    }
    page = PAGE
    for token, value in replacements.items():
        page = page.replace(token, value)
    return page
