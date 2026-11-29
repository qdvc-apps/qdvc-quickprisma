# Browser-logic tests (optional)

These exercise the generated pages' JavaScript in jsdom, without a browser.

    npm install jsdom
    node tests/browser/screening-page.test.js  path/to/ui-prescreening.html
    node tests/browser/screening-page.test.js  path/to/ui-screening.html
    node tests/browser/report-page.test.js     path/to/report.html

The screening test adapts itself: quote and classification assertions only run
against a screening page. Exit status is non-zero if anything fails.

## Header layout (optional, needs Playwright)

jsdom does no layout, so it can't see whether the progress strip fits its bar.
This check renders both pages with 5 to 5,000 records at five window widths in
headless Chromium, and fails if the strip spills out of its bar or over a
toolbar control, if the page scrolls sideways, if the table header isn't pinned
just below the header, or if the toolbar is taller than 44px on a wide window.

    pip install playwright
    playwright install chromium
    python3 tests/browser/toolbar-layout.py

It needs no generated pages, and says SKIP (exit status 0) when Playwright or
its Chromium isn't installed.
