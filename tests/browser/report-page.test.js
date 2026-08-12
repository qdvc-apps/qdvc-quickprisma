const fs = require("fs"), { JSDOM, VirtualConsole } = require("jsdom");
const errors = [];
const vc = new VirtualConsole().on("jsdomError", e => errors.push(e.message));
const dom = new JSDOM(fs.readFileSync(process.argv[2], "utf8"),
  { runScripts: "dangerously", url: "file:///t.html", virtualConsole: vc });
const { window } = dom, doc = window.document, $ = s => doc.querySelector(s), $$ = s => [...doc.querySelectorAll(s)];
const check = (n, c, x = "") => { console.log(`${c ? "PASS" : "FAIL"}  ${n}${c ? "" : "  " + x}`); if (!c) process.exitCode = 1; };
const click = el => el.dispatchEvent(new window.MouseEvent("click", { bubbles: true }));

check("no load errors", errors.length === 0, errors.join(";"));
check("every original record has a row", $$("table.fate tbody tr").length === 10, String($$("table.fate tbody tr").length));
check("row count label", /10 of 10 rows/.test($("#fate-count").textContent), $("#fate-count").textContent);
check("flow tab visible first", !$("#tab-flow").hidden && $("#tab-prisma").hidden);
click($$(".tabs button")[1]);
check("chart tab switches", $("#tab-flow").hidden && !$("#tab-prisma").hidden);
check("chart has stages", $$(".prisma .stage").length === 3, String($$(".prisma .stage").length));
$("#fate-filter").value = "included"; $("#fate-filter").dispatchEvent(new window.Event("change"));
check("filter to included", $$("table.fate tbody tr:not(.hidden)").length === 4, String($$("table.fate tbody tr:not(.hidden)").length));
$("#fate-filter").value = "duplicate"; $("#fate-filter").dispatchEvent(new window.Event("change"));
check("filter to duplicates", $$("table.fate tbody tr:not(.hidden)").length === 1);
$("#fate-filter").value = "all"; $("#fate-filter").dispatchEvent(new window.Event("change"));
$("#fate-search").value = "orlikowski"; $("#fate-search").dispatchEvent(new window.Event("input"));
check("search narrows rows", $$("table.fate tbody tr:not(.hidden)").length === 1);
const outcomes = $$("table.fate tbody tr").map(r => r.dataset.fate);
check("outcomes cover all paths", new Set(outcomes).size >= 3, outcomes.join(","));
check("no runtime errors", errors.length === 0, errors.join(";"));
