# quickprisma

Turns a pile of `.bib` (and REFER) exports into a PRISMA 2020 flow diagram, by way of two
offline screening interfaces that you drive in a browser. Every decision you
make lands in a CSV or YAML file under `user-manual-data/`, so the whole review
is plain text and diffable — you can screen over many sittings and commit as you
go.

## Requirements

Python 3.10 or newer. PyYAML if you have it (`pip install pyyaml`); without it a
small built-in parser handles `config.yml` and the quote files. The screening
pages need no server, no network and no npm — open the HTML file directly.

## Getting started

```
python3 quickprisma.py /path/to/workspace
```

The workspace folder is the one argument, and a relative path is taken from the
folder you run the command in. To try the bundled example, run
`python3 quickprisma.py example-workspace` from the repository. Pointing it at a
new or empty folder sets that folder up as a fresh workspace (it tells you when
it does); a folder that already holds other things but none of the workspace
folders is refused, so a typo can't scatter folders across, say, your home
directory.

Everything about the review lives in `<workspace>/user-manual-data/config.yml`,
which is created on the first run, travels with the workspace and is worth
committing. (Earlier versions read the workspace location from a `config.yml`
beside the script. That file is no longer used; if one is still there,
quickprisma says so and it can be deleted.)

```yaml
# user-manual-data/config.yml
review:
  title: Algorithmic management in IS research
  databases_label: Databases
  other_label: Other sources

sources:
  labels:
    scopus.bib: Scopus
    wos.bib: Web of Science
    databases/ebsco.bib: EBSCO Business Source Complete
    citation-chasing.bib: Backward and forward citation searching
```

`sources.labels` gives each input file a display name for the identification
box of the chart and the report table. Key by file name or by folder and file
name, case-insensitively; unlisted files keep their file name. Two files sharing
one label are added together and reported as a single line, which is what you
want for a search split across several exports. `LOG_ingest.csv` always records
the real file name, and the report table keeps it as a tooltip, so nothing is
lost for traceability. Drop your database exports into
`01-ready-for-ingesting/databases/` and anything found by other means (citation
chasing, registers, colleagues) into `01-ready-for-ingesting/other/` — the two
folders are counted separately in the identification box of the chart.

Move with `↑`/`↓` (or `j`/`k`), jump with `1`–`4`, run with `ENTER`, quit with
`q`. To script a step instead: `python3 quickprisma.py /path/to/workspace
--action ingest` (`ingest`, `retrieval`, `screening`, `report`).

## The four steps

**1. Ingest → Prescreening.** Parses every `.bib` and `.refer.txt` file, removes duplicates,
normalises the keys, and writes `LOG_ingest.csv` (the fate of every entry in
every file), `ui-prescreening.html` and `ui-prescreening.underlying_data.csv`.
Open the HTML, include or exclude each record with a reason, then use the
toolbar button to download `decisions-prescreening.csv` and save it to
`user-manual-data/`. Re-running the step reloads those decisions, badges them as
`loaded`, and lets you pick up where you left off.

**2. Prescreening → Retrieval.** Empties `03-ready-for-retrieval` and writes one
single-entry `.bib` file per surviving record, named after its normalised key.
Point QDVC Bibliotheca at that folder to pull the full texts.

**3. Retrieval → Screening.** Writes `ui-screening.html` and its underlying CSV
for the records that survived prescreening. Same interface, plus: a paper type
(empirical / conceptual / design) and a quote list with page numbers for each
included paper. `Full-text could not be retrieved` is offered as a ready-made
exclusion reason because the chart reports it separately. The download button
produces `decisions-screening.csv` and, when you have quotes,
`quotes-bundle.yaml`; save both to `user-manual-data/`. The next run files the
bundle out into `user-manual-data/quotes/{bibtex_key}.yaml` and deletes it.

**4. Screening → PRISMA chart.** Writes `05-final-result/report.html` with two
tabs — every original key and where it ended up, and the PRISMA chart itself
(printable to PDF) — plus `bibtex_files/` and `final_corpus.bib` for the final
corpus.

## Working in the screening interfaces

`j`/`k` move between records, `i` includes, `e` excludes, `/` jumps to the
filter box, `h` to the highlight box, and `a` expands or collapses every
abstract. The header has two bars: the top one shows the review, the tally and
a tick strip that maps the whole review (click any tick to jump there), and the
slim toolbar under it holds the filter, the highlight box and the buttons.

The two text boxes do different jobs. The filter box hides every record whose
key or title doesn't match. The highlight box hides nothing: it marks every
occurrence of what you type (two letters or more, ignoring case) in the keys,
citations and abstracts, and shows how many there are. `Enter` and
`Shift+Enter` (or the arrows) move to the next and previous match, opening a
collapsed abstract if the match is inside it, and `Escape` clears it. A
collapsed abstract with matches out of view says how many on its "Show full
abstract" link. Text you type into reasons and quotes isn't highlighted. The
"Expand all abstracts" link in the Record column header opens every abstract,
and collapses them all again once they are all open. The
rail down the left edge of each record fills in as you decide. With very many
records the ticks get thinner than a pixel and run together into bands, but the
strip always fits its bar. Exclusion reasons you have already used are offered as suggestions while
you type, which keeps the reason set small enough to aggregate in the chart.
Nothing is saved automatically: the page warns you before you close it with
unsaved changes, and `Restore loaded decisions` throws away the session.

## Reading real exports

The parser is deliberately forgiving, because database exports are not tidy.
Citation keys are read as everything up to the first comma, so Scopus keys
containing spaces (`@ARTICLE{de Zeeuw2026,`) and Web of Science keys that are
padded and contain colons (`@article{ WOS:001123234500012,`) both survive
intact and keep all their fields. Quoted values, `@string` macros, `#`
concatenation, `@comment` blocks, mixed-case field names, and UTF-8, Latin-1 or
BOM-prefixed files are all handled. Original keys are recorded verbatim in
`LOG_ingest.csv` and in the report; only normalised keys are used for filenames.

## REFER exports

Some search engines export in REFER, the line-tagged format of the Unix `refer`
tool that EndNote's "tagged" export also follows (`%T Title`, `%A Author`, one
field per line). Name such files `*.refer.txt` and put them beside the `.bib`
files; they are deduplicated, keyed and screened exactly like BibTeX entries,
and go on to retrieval as ordinary single-entry `.bib` files. A file with that
name that doesn't look like REFER (its first non-blank line doesn't start with
`%` and a tag) stops the run rather than being skipped, so no search results go
missing from the chart. Other `.txt` files are ignored.

The reader follows the groff `refer(1)` manual and groff's own reader, not the
habits of particular exporters:

- Records are separated by blank lines, and fields may come in any order. A
  `%0` line (EndNote's reference type) is an ordinary field and never starts a
  record.
- A line that doesn't start with `%` continues the field above it, so long
  abstracts wrapped over several lines are read whole.
- A repeated `%A` or `%E` adds another author or editor; any other repeated field
  replaces the earlier one, as the manual says. Empty fields are ignored.
- Names may be written `Jane Roe` or `Roe, Jane`; a suffix follows a comma
  (`Martin Luther King, Jr.`). Editors given as `%A` with `, (eds.)` on the
  last one become editors.
- `%T` title, `%J` journal, `%B` book or proceedings title, `%D` date, `%V`
  volume, `%N` issue, `%P` pages, `%I` publisher, `%C` place, `%K` keywords,
  `%X` abstract, `%Q` institutional author. Of the tags EndNote adds, `%0`
  (type), `%U` (URL), `%@` (ISSN or ISBN), `%8` (date), `%7` (edition) and `%Z`
  (notes) are read too.
- `%R` is a report number in classic REFER but the DOI in EndNote exports, and
  `%G` can hold either. A value counts as a DOI only if it is shaped like one
  (`10.1234/…`), which a report number can't be, so both kinds of file are read
  correctly and DOIs still match duplicates in the `.bib` files.

REFER has no citation keys, so `LOG_ingest.csv` and the report identify each
record by its position, such as `record 3 (line 17)`. Lines the format gives no
meaning to (text before a record's first field) are skipped and listed in the
ingest output by line number.

## Bibtex key conventions

Surnames in CamelCase, up to three authors, then `EtAl`, followed by the year
and an optional venue suffix: `Surname2021_EJIS`, `JonesSmith2022_MISQ`,
`WangSmithZhang2023`, `WangEtAl2024`.

Only `A–Z` and `a–z` survive. Hyphens and apostrophes are dropped
(`Burton-Jones` → `BurtonJones`, `O'Brien` → `OBrien`) and Germanic and
Scandinavian letters are transliterated as a passport would
(`Grönlund` → `Groenlund`, `Søndergaard` → `Soendergaard`, `Weiß` → `Weiss`).
Name particles stay with the surname (`van der Meer` → `VanDerMeer`), and a
braced corporate author is kept whole.

The suffix comes from `user-manual-data/abbreviations.csv`, whose `full_name`
column is matched case- and punctuation-insensitively against `journal`,
`journaltitle`, `booktitle` and friends. Add a row per spelling you encounter;
several rows may share one abbreviation. Records that match nothing simply carry
no suffix, which is fine.

## When two records want the same key

The run stops rather than guessing, and prefills
`user-manual-data/disambiguations.csv` with one row per colliding record,
identifying each by authors, year, title, venue and DOI, and proposing `..._a`,
`..._b` and so on. Edit the `chosen_key` column, or keep the letters — either way
the next run proceeds. Rows are matched by `record_id`, a fingerprint of the DOI
(or of title, year and first author), so your choices survive re-exports and
re-ordered files.

Whether the colliding records have venue abbreviations makes no difference to
this: an absent abbreviation never blocks disambiguation. The error does mark
which venues had no abbreviation, since adding them to `abbreviations.csv` will
often separate the keys on its own and is worth considering — but it is an
option, not a prerequisite.

If two `chosen_key` values are identical, you get an error naming the clashing
`record_id`s rather than the same prefill prompt on every future run.

## Duplicate detection

Deduplication happens before keys are normalised, so a record that loses its
group never gets a normalised key and never reaches the screening pages.

Two entries are duplicates if and only if they carry the same DOI (compared
case-insensitively, with `https://doi.org/` and `doi:` prefixes stripped).
Entries without a DOI are never merged, even if their titles match — they are
all kept, and `LOG_ingest.csv` says how many of them there were.

Within a group of duplicates, the record with an abstract wins. If that does not
settle it — none have an abstract, or several do — the record with the most
populated fields wins, and failing that the one encountered first, searching
`databases/` before `other/` and alphabetically within each. The winner is not
necessarily the first occurrence, so `LOG_ingest.csv` records
`duplicate_group_size`, `has_abstract`, `field_count` and a `kept_because`
explanation for each survivor, alongside the original key each duplicate lost
out to.

## Tests

```
python3 -m unittest discover -s tests -v
```

Optional checks of the generated pages in jsdom and in a headless browser are
described in [`tests/browser/README.md`](tests/browser/README.md).
