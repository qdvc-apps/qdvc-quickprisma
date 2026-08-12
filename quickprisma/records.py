"""Ingest, deduplicate and assign normalised keys."""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .abbrev import AbbreviationTable
from .bibtex import BibEntry, fold_to_ascii, parse_file
from .names import author_stem, build_key
from .workspace import Workspace

DISAMBIGUATION_COLUMNS = [
    "record_id", "proposed_key", "chosen_key", "source_file", "original_key",
    "authors", "year", "title", "venue", "doi",
]


class PipelineStop(Exception):
    """Raised when the user has to intervene before the pipeline can continue."""

    def __init__(self, headline: str, detail_lines: list[str],
                 file_to_edit: Path | None = None):
        super().__init__(headline)
        self.headline = headline
        self.detail_lines = detail_lines
        self.file_to_edit = file_to_edit


@dataclass
class Record:
    entry: BibEntry
    record_id: str
    status: str = "kept"            # kept | duplicate
    duplicate_of: str = ""          # record_id of the retained record
    match_basis: str = ""           # doi | title+year | title
    normalised_key: str = ""
    abbreviation: str = ""
    venue: str = ""
    key_source: str = ""            # auto | disambiguations.csv
    notes: list[str] = field(default_factory=list)

    @property
    def source_file(self) -> str:
        return self.entry.source_file

    @property
    def source_group(self) -> str:
        return self.entry.source_group

    @property
    def original_key(self) -> str:
        return self.entry.key


def _normalise_title(title: str) -> str:
    folded = fold_to_ascii(title).lower()
    return re.sub(r"[^a-z0-9]+", "", folded)


def _record_id(entry: BibEntry) -> str:
    doi = entry.doi.lower()
    if doi:
        basis = f"doi:{doi}"
    else:
        basis = "|".join([
            _normalise_title(entry.title),
            entry.year,
            author_stem(entry.get("author"), entry.get("editor")).lower(),
        ])
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:10]


def bib_files(workspace: Workspace) -> list[tuple[Path, str]]:
    """All .bib files, databases first, alphabetical within each group."""
    found: list[tuple[Path, str]] = []
    for directory, group in ((workspace.databases_dir, "databases"),
                             (workspace.other_dir, "other")):
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*.bib")):
            found.append((path, group))
    return found


def collect_entries(workspace: Workspace) -> list[BibEntry]:
    entries: list[BibEntry] = []
    for path, group in bib_files(workspace):
        entries.extend(parse_file(path, source_group=group,
                                  start_order=len(entries)))
    return entries


def deduplicate(entries: list[BibEntry], title_only_when_year_missing: bool = True
                ) -> list[Record]:
    records: list[Record] = []
    by_doi: dict[str, Record] = {}
    by_title_year: dict[tuple[str, str], Record] = {}
    by_title: dict[str, Record] = {}

    for entry in entries:
        record = Record(entry=entry, record_id=_record_id(entry))
        doi = entry.doi.lower()
        title = _normalise_title(entry.title)
        year = entry.year

        original: Record | None = None
        basis = ""
        if doi and doi in by_doi:
            original, basis = by_doi[doi], "doi"
        elif title and (title, year) in by_title_year:
            original, basis = by_title_year[(title, year)], "title+year"
        elif (title and not year and title_only_when_year_missing
                and title in by_title):
            original, basis = by_title[title], "title"

        if original is not None:
            record.status = "duplicate"
            record.duplicate_of = original.record_id
            record.match_basis = basis
        else:
            if doi:
                by_doi[doi] = record
            if title:
                by_title_year.setdefault((title, year), record)
                by_title.setdefault(title, record)
        records.append(record)
    return records


# ---------------------------------------------------------------------------
# disambiguations.csv
# ---------------------------------------------------------------------------

def read_disambiguations(path: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    chosen: dict[str, str] = {}
    rows: list[dict[str, str]] = []
    if not path.exists():
        return chosen, rows
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            clean = {key: (value or "").strip() for key, value in row.items()
                     if key}
            record_id = clean.get("record_id", "")
            if not record_id:
                continue
            rows.append(clean)
            key = clean.get("chosen_key", "")
            if key:
                chosen[record_id] = key
    return chosen, rows


def write_disambiguations(path: Path, existing: list[dict[str, str]],
                          additions: list[dict[str, str]]) -> None:
    known = {row.get("record_id") for row in existing}
    combined = list(existing)
    for row in additions:
        if row["record_id"] not in known:
            combined.append(row)
            known.add(row["record_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=DISAMBIGUATION_COLUMNS,
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in combined:
            writer.writerow({column: row.get(column, "")
                             for column in DISAMBIGUATION_COLUMNS})


def _suffix(index: int) -> str:
    letters = "abcdefghijklmnopqrstuvwxyz"
    if index < len(letters):
        return letters[index]
    return f"{letters[index // len(letters) - 1]}{letters[index % len(letters)]}"


def assign_keys(records: list[Record], abbreviations: AbbreviationTable,
                workspace: Workspace) -> None:
    """Fill in normalised keys, stopping the pipeline when a human is needed."""
    kept = [record for record in records if record.status == "kept"]
    chosen, existing_rows = read_disambiguations(workspace.disambiguations_csv)

    for record in kept:
        abbreviation, venue = abbreviations.match(record.entry)
        record.abbreviation = abbreviation or ""
        record.venue = venue
        auto_key = build_key(record.entry.get("author"), record.entry.year,
                             abbreviation, record.entry.get("editor"))
        override = chosen.get(record.record_id)
        if override:
            record.normalised_key = override
            record.key_source = "disambiguations.csv"
        else:
            record.normalised_key = auto_key
            record.key_source = "auto"

    groups: dict[str, list[Record]] = {}
    for record in kept:
        groups.setdefault(record.normalised_key, []).append(record)

    collisions = [group for group in groups.values() if len(group) > 1]
    if not collisions:
        return

    # Case 1: at least one colliding record has no abbreviation to work with.
    missing_abbreviation = [group for group in collisions
                            if any(not record.abbreviation for record in group)]
    if missing_abbreviation:
        lines: list[str] = []
        for group in missing_abbreviation:
            lines.append(f"Key collision on '{group[0].normalised_key}':")
            for record in group:
                venue = record.venue or "(no journal/booktitle field)"
                marker = "no abbreviation" if not record.abbreviation \
                    else f"abbreviation {record.abbreviation}"
                lines.append(f"    - {record.source_file} :: {record.original_key}")
                lines.append(f"      venue: {venue}  [{marker}]")
                lines.append(f"      title: {record.entry.title[:96]}")
            lines.append("")
        lines.append("Add the venue(s) above to abbreviations.csv so the keys can")
        lines.append("be told apart, then run this action again.")
        raise PipelineStop(
            "Cannot normalise keys: colliding records without a venue abbreviation",
            lines, workspace.abbreviations_csv)

    # Case 2: everything has an abbreviation, so the user must pick keys.
    additions: list[dict[str, str]] = []
    lines = []
    for group in collisions:
        base = group[0].normalised_key
        lines.append(f"Key collision on '{base}':")
        for index, record in enumerate(group):
            proposed = f"{base}_{_suffix(index)}"
            lines.append(f"    - {record.source_file} :: {record.original_key}"
                         f"  ->  {proposed}")
            additions.append({
                "record_id": record.record_id,
                "proposed_key": proposed,
                "chosen_key": proposed,
                "source_file": record.source_file,
                "original_key": record.original_key,
                "authors": record.entry.text("author") or record.entry.text("editor"),
                "year": record.entry.year,
                "title": record.entry.title,
                "venue": record.venue,
                "doi": record.entry.doi,
            })
        lines.append("")
    write_disambiguations(workspace.disambiguations_csv, existing_rows, additions)
    lines.append("disambiguations.csv now holds a prefilled row per colliding")
    lines.append("record. Edit the chosen_key column (keeping the _a / _b suffixes")
    lines.append("is fine), then run this action again.")
    raise PipelineStop(
        "Cannot normalise keys: duplicate keys need a decision from you",
        lines, workspace.disambiguations_csv)
