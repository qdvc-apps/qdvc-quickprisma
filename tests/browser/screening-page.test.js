const fs = require("fs");
const { JSDOM } = require("jsdom");

const path = process.argv[2];
const errors = [];
const dom = new JSDOM(fs.readFileSync(path, "utf8"), {
  runScripts: "dangerously",
  url: "file:///tmp/test.html",
  virtualConsole: new (require("jsdom").VirtualConsole)().on("jsdomError", e => errors.push(e.message)),
});
const { window } = dom;
const doc = window.document;
const $ = sel => doc.querySelector(sel);
const $$ = sel => [...doc.querySelectorAll(sel)];

function check(name, condition, extra = "") {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}${condition ? "" : "  " + extra}`);
  if (!condition) process.exitCode = 1;
}
function click(el) {
  el.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
}
function type(el, value) {
  el.value = value;
  el.dispatchEvent(new window.Event("input", { bubbles: true }));
}

const rows = $$("#rows tr.row");
// The page may arrive with decisions pre-loaded from CSV, so every expectation
// below is relative to the state we find rather than assuming a blank slate.
const initial = rows.map(row => row.dataset.decision || "");
const baseline = {
  included: initial.filter(d => d === "INCLUDE").length,
  excluded: initial.filter(d => d === "EXCLUDE").length,
};
check("rows rendered", rows.length > 0, `got ${rows.length}`);
check("no jsdom errors on load", errors.length === 0, errors.join("; "));
check("sparkline has one tick per row", $$("#spark button").length === rows.length);
// The progress strip and the controls live in separate bars of the masthead,
// so a long strip can't spill over the controls (it did from ~150 records).
check("progress strip sits in the title bar, not the toolbar",
  Boolean($("#masthead .titlebar #spark")) && !$(".toolbar #spark"));
check("controls sit in the toolbar",
  ["#filter", "#search", "#reset", "#download"].every(id => $(`#masthead .toolbar ${id}`)));
check("citation contains a monospaced DOI",
  $$(".citation code.doi").length > 0);
// table-layout: fixed ignores widths set on <td> in body rows, so the narrow
// index column has to be declared on the colgroup.
const cols = $$("table.records colgroup col");
const styles = $("style").textContent;
check("column widths are declared on the colgroup",
  cols.length === 3 && cols[0].classList.contains("col-spine")
  && cols[2].classList.contains("col-decision"), String(cols.length));
check("the index column has an explicit narrow width",
  /col\.col-spine \{ width: \d\dpx/.test(styles));
check("no ignored width on the body cells",
  !/td\.spine \{[^}]*width:/.test(styles));
check("reason panels open only for pre-loaded exclusions",
  rows.every((row, i) => row.querySelector(".exclude-panel").hidden === (initial[i] !== "EXCLUDE")));

// include a record that is not already included
const first = rows[initial.findIndex(d => d !== "INCLUDE")];
click(first.querySelector('.pick[data-value="INCLUDE"]'));
check("include sets row state", first.dataset.decision === "INCLUDE");
check("include marks the button pressed",
  first.querySelector('.pick[data-value="INCLUDE"]').getAttribute("aria-pressed") === "true");

// exclude another record and give a reason
const second = rows.find(row => row !== first);
click(second.querySelector('.pick[data-value="EXCLUDE"]'));
check("exclude reveals the reason panel", !second.querySelector(".exclude-panel").hidden);
check("missing reason is flagged",
  second.querySelector(".exclude-panel input").classList.contains("missing"));
check("header warns about missing reasons",
  $("#warnings").textContent.includes("need a reason"), $("#warnings").textContent);
type(second.querySelector(".exclude-panel input"), "Not peer reviewed");
check("reason clears the flag",
  !second.querySelector(".exclude-panel input").classList.contains("missing"));

// the reason should now be offered as a suggestion on another row
const third = rows.find(row => row !== first && row !== second);
click(third.querySelector('.pick[data-value="EXCLUDE"]'));
const thirdInput = third.querySelector(".exclude-panel input");
type(thirdInput, "Not");
thirdInput.dispatchEvent(new window.FocusEvent("focus"));
const options = $$(".suggestions:not([hidden]) button").map(b => b.textContent);
check("existing reasons are suggested", options.includes("Not peer reviewed"),
  JSON.stringify(options));

// tally
const tally = $("#tally").innerHTML;
const shown = [...tally.matchAll(/<b>(\d+)<\/b>/g)].map(m => Number(m[1]));
check("tally accounts for every row", shown[0] + shown[1] + shown[2] === rows.length, tally);
check("tally reflects the edits just made",
  shown[1] === $$('#rows tr.row[data-decision="EXCLUDE"]').length
  && shown[0] === $$('#rows tr.row[data-decision="INCLUDE"]').length, tally);

// filters
$("#filter").value = "included";
$("#filter").dispatchEvent(new window.Event("change"));
check("filter hides other rows",
  $$("#rows tr.row:not(.hidden)").length
    === $$('#rows tr.row[data-decision="INCLUDE"]').length);
$("#filter").value = "all";
$("#filter").dispatchEvent(new window.Event("change"));
type($("#search"), "zzzznothing");
check("empty state appears", !$("#empty").hidden);
type($("#search"), "");

// CSV
const csv = window.buildCsv();
const lines = csv.trim().split("\n");
check("csv has a header plus one line per record", lines.length === rows.length + 1,
  `${lines.length} vs ${rows.length + 1}`);
check("csv records the exclusion reason", csv.includes("Not peer reviewed"));

// classification + quotes (screening page only)
const config = JSON.parse($("#qp-config").textContent);
if (config.features.quotes) {
  click(first.querySelector('.classification button[data-value="empirical"]'));
  check("classification recorded",
    first.querySelector('.classification button[data-value="empirical"]')
      .getAttribute("aria-pressed") === "true");
  click(first.querySelector(".add-quote"));
  const quote = first.querySelector(".quote");
  check("quote block added", Boolean(quote));
  type(quote.querySelector("input"), "214-215");
  type(quote.querySelector("textarea"), "Line one\nLine two");
  const yaml = window.buildQuotesYaml();
  check("quotes yaml holds pages and text",
    yaml.includes('pages: "214-215"') && yaml.includes("Line one") && yaml.includes("Line two"),
    yaml);
  check("quotes yaml indents block scalars", /text: \|\n {8}Line one/.test(yaml), yaml);
  const firstKey = first.querySelector(".key").textContent;
  const line = window.buildCsv().split("\n").find(l => l.startsWith(firstKey + ","));
  check("csv counts quotes for the record we edited",
    line.endsWith(",empirical,1"), line);
  click(quote.querySelector(".remove"));
  check("quote removed", first.querySelectorAll(".quote").length === 0);
}

// keyboard
doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "j", bubbles: true }));
check("j focuses a row", $$("#rows tr.focused").length === 1);
const focused = $("#rows tr.focused");
const pressedPick = focused.querySelector('.pick[aria-pressed="true"]');
if (pressedPick) click(pressedPick);   // clear it so the keypress is not a toggle-off
check("clearing a decision empties the row state", !focused.dataset.decision);
doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "e", bubbles: true }));
check("e excludes the focused row", focused.dataset.decision === "EXCLUDE");
doc.dispatchEvent(new window.KeyboardEvent("keydown", { key: "i", bubbles: true }));
check("i includes the focused row", focused.dataset.decision === "INCLUDE");

// reset
window.confirm = () => true;
click($("#reset"));
check("reset restores the loaded state",
  rows.every((row, i) => (row.dataset.decision || "") === initial[i]),
  rows.map(r => r.dataset.decision || "-").join(","));
check("reset button disabled when clean", $("#reset").disabled);
check("still no jsdom errors", errors.length === 0, errors.join("; "));
