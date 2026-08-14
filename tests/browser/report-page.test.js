const fs = require("fs"), { JSDOM, VirtualConsole } = require("jsdom");
const errors = [];
const vc = new VirtualConsole().on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(fs.readFileSync(process.argv[2], "utf8"),
  { runScripts: "dangerously", url: "file:///t.html", virtualConsole: vc });
const { window } = dom, doc = window.document, $ = s => doc.querySelector(s), $$ = s => [...doc.querySelectorAll(s)];
const check = (n, c, x = "") => { console.log(`${c ? "PASS" : "FAIL"}  ${n}${c ? "" : "  " + x}`); if (!c) process.exitCode = 1; };
const click = el => el.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));

check("no load errors", errors.length === 0, errors.join(";"));
const all = $$("table.fate tbody tr");
const tally = f => all.filter(r => r.dataset.fate === f).length;
check("the table has rows", all.length > 0, String(all.length));
check("row count label matches the table",
  $("#fate-count").textContent === `${all.length} of ${all.length} rows`,
  $("#fate-count").textContent);
check("flow tab visible first", !$("#tab-flow").hidden && $("#tab-prisma").hidden);
click($$(".tabs button")[1]);
check("chart tab switches", $("#tab-flow").hidden && !$("#tab-prisma").hidden);
check("chart has three stages", $$(".prisma .stage:not(.bridge)").length === 3,
  String($$(".prisma .stage:not(.bridge)").length));

// Arrowhead alignment: every arrow must sit in the same grid column of the same
// container, otherwise the between-stage arrows centre on the full chart width
// while the in-stage ones centre on the narrower stage body.
const arrows = $$(".prisma .down");
check("the chart has down arrows", arrows.length >= 3, String(arrows.length));
const paths = arrows.map(a => {
  const row = a.parentElement, body = row.parentElement, stage = body.parentElement;
  return [
    row.className,
    [...row.children].indexOf(a),          // which grid column
    body.className,
    stage.classList.contains("stage"),
    stage.parentElement.className,
  ].join("|");
});
check("every down arrow shares one grid position", new Set(paths).size === 1,
  [...new Set(paths)].join("  ≠  "));
check("no flow row escapes a stage body",
  $$(".prisma > .flow-row").length === 0, String($$(".prisma > .flow-row").length));
check("bridges keep the label rail's width",
  $$(".prisma .stage.bridge > .rail-spacer").length === $$(".prisma .stage.bridge").length);
const sideArrows = $$(".prisma .arrow");
check("side arrows all sit in the middle column",
  sideArrows.every(a => [...a.parentElement.children].indexOf(a) === 1),
  String(sideArrows.length));
$("#fate-filter").value = "included"; $("#fate-filter").dispatchEvent(new window.Event("change"));
check("filter to included",
  $$("table.fate tbody tr:not(.hidden)").length === tally("included"),
  `${$$("table.fate tbody tr:not(.hidden)").length} vs ${tally("included")}`);
$("#fate-filter").value = "duplicate"; $("#fate-filter").dispatchEvent(new window.Event("change"));
check("filter to duplicates",
  $$("table.fate tbody tr:not(.hidden)").length === tally("duplicate")
  && tally("duplicate") > 0, String(tally("duplicate")));
$("#fate-filter").value = "all"; $("#fate-filter").dispatchEvent(new window.Event("change"));
$("#fate-search").value = "orlikowski"; $("#fate-search").dispatchEvent(new window.Event("input"));
check("search narrows rows", $$("table.fate tbody tr:not(.hidden)").length === 1);
const outcomes = $$("table.fate tbody tr").map(r => r.dataset.fate);
check("outcomes cover all paths", new Set(outcomes).size >= 3, outcomes.join(","));
check("no runtime errors", errors.length === 0, errors.join(";"));
