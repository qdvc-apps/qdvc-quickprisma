"""Lays the screening pages out in a real (headless) browser and checks the masthead.

Optional: needs Playwright and its Chromium (`pip install playwright` then
`playwright install chromium`); without them it says so and exits 0.

    python3 tests/browser/toolbar-layout.py

jsdom does no layout, so this is the only test that can see the progress strip
spilling over the toolbar, which it did from about 150 records before the
title bar and toolbar were separated.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from quickprisma.html_ui import render_page  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ModuleNotFoundError:
    print("SKIP  Playwright is not installed")
    sys.exit(0)

WIDTHS = (1600, 1280, 1024, 760, 600)
COUNTS = (5, 149, 150, 500, 1500, 5000)

MEASURE = """() => {
  const box = element => element.getBoundingClientRect();
  const spark = box(document.getElementById("spark"));
  const right = Math.max(...[...document.getElementById("spark").children]
    .map(tick => box(tick).right));
  const overlaps = [...document.querySelectorAll(".toolbar select, .toolbar input, .toolbar button")]
    .filter(control => !control.closest("#spark"))
    .map(box).some(control => control.top < spark.bottom && spark.top < control.bottom
      && control.left < right && spark.left < control.right);
  window.scrollTo(0, 4000);
  const masthead = box(document.getElementById("masthead") || document.querySelector("header"));
  const thead = box(document.querySelector("thead th"));
  return {
    ticksInside: right <= spark.right + 0.5,
    overlaps,
    sideScroll: document.documentElement.scrollWidth > innerWidth,
    headerPinned: masthead.top === 0 && Math.abs(masthead.bottom - thead.top) <= 1,
    toolbarHeight: box(document.querySelector(".toolbar")).height,
  };
}"""


def records(count: int) -> list[dict]:
    return [{"key": f"Smith{2000 + index % 25}_MISQ", "citation_html": "Citation",
             "abstract": "An abstract. " * 40, "source_group": "databases",
             "haystack": "", "loaded": {"decision": ["", "INCLUDE", "EXCLUDE"][index % 3],
                                        "reason": "", "classification": "",
                                        "quotes": []}} for index in range(count)]


def main() -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as problem:  # browser binary not installed
            print(f"SKIP  no Chromium for Playwright ({str(problem).splitlines()[0]})")
            return 0
        for phase in ("prescreening", "screening"):
            for count in COUNTS:
                path = Path(tmp) / f"{phase}-{count}.html"
                path.write_text(render_page(phase, "Algorithmic management in IS research",
                                            "2026-11-29 10:00", records(count), []),
                                encoding="utf-8")
                for width in WIDTHS:
                    page = browser.new_page(viewport={"width": width, "height": 800})
                    page.goto(path.as_uri())
                    page.wait_for_timeout(30)
                    result = page.evaluate(MEASURE)
                    page.close()
                    problems = [name for name, bad in (
                        ("ticks spill out of the strip", not result["ticksInside"]),
                        ("strip overlaps a toolbar control", result["overlaps"]),
                        ("page scrolls sideways", result["sideScroll"]),
                        ("table header not pinned under the masthead",
                         not result["headerPinned"]),
                        ("toolbar is not slim", width >= 1024
                         and result["toolbarHeight"] > 44),
                    ) if bad]
                    if problems:
                        failures += 1
                        print(f"FAIL  {phase} {count} records at {width}px: "
                              + "; ".join(problems))
        browser.close()
    total = 2 * len(COUNTS) * len(WIDTHS)
    print(f"{'PASS' if not failures else 'FAIL'}  {total - failures}/{total} layouts")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
