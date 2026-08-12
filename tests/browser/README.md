# Browser-logic tests (optional)

These exercise the generated pages' JavaScript in jsdom, without a browser.

    npm install jsdom
    node tests/browser/screening-page.test.js  path/to/ui-prescreening.html
    node tests/browser/screening-page.test.js  path/to/ui-screening.html
    node tests/browser/report-page.test.js     path/to/report.html

The screening test adapts itself: quote and classification assertions only run
against a screening page. Exit status is non-zero if anything fails.
