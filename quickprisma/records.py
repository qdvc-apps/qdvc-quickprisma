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
    match_basis: str = ""           # doi (the only basis for duplication)
    selection_basis: str = ""       # why this record won its duplicate group
    duplicate_group_size: int = 1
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


def _fingerprint(entry: BibEntry) -> str:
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


def _record_id(entry: BibEntry, taken: set[str]) -> str:
    """A stable per-record fingerprint, used to key disambiguations.csv.

    Records that share a DOI share a fingerprint, which is exactly what we want
    while deduplicating. Two DOI-less records can also collide (same title, year
    and authors) but are no longer merged, so a suffix keeps their ids distinct.
    """
    base = _fingerprint(entry)
    if base not in taken:
        return base
    for suffix in range(2, 1000):
        candidate = f"{base}-{suffix}"
        if candidate not in taken:
            return candidate
    raise RuntimeError("could not allocate a unique record id")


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


def _field_count(entry: BibEntry) -> int:
    return sum(1 for value in entry.fields.values() if str(value).strip())


def _has_abstract(entry: BibEntry) -> bool:
    return bool(entry.abstract.strip())


def deduplicate(entries: list[BibEntry]) -> list[Record]:
    """Group by DOI and keep the richest record of each group.

    Two entries are duplicates if and only if they carry the same DOI. Within a
    group the record that has an abstract wins; if that does not settle it (none
    have one, or several do) the record with the most populated fields wins, and
    failing that the one encountered first.
    """
    taken: set[str] = set()
    records: list[Record] = []
    for entry in entries:
        record_id = _record_id(entry, taken)
        taken.add(record_id)
        records.append(Record(entry=entry, record_id=record_id))

    groups: dict[str, list[Record]] = {}
    for record in records:
        doi = record.entry.doi.lower()
        if doi:
            groups.setdefault(doi, []).append(record)

    for group in groups.values():
        if len(group) < 2:
            continue
        with_abstract = [record for record in group if _has_abstract(record.entry)]
        winner = min(group, key=lambda record: (
            not _has_abstract(record.entry),
            -_field_count(record.entry),
            record.entry.order,
        ))
        if len(with_abstract) == 1:
            basis = "only record in the group with an abstract"
        else:
            counted = _field_count(winner.entry)
            qualifier = "with an abstract " if with_abstract else ""
            basis = f"most fields {qualifier}({counted})"
            if sum(1 for record in group
                   if _field_count(record.entry) == counted
                   and _has_abstract(record.entry) == _has_abstract(winner.entry)) > 1:
                basis += ", first occurrence"
        winner.selection_basis = basis
        for record in group:
            record.duplicate_group_size = len(group)
            if record is winner:
                continue
            record.status = "duplicate"
            record.duplicate_of = winner.record_id
            record.match_basis = "doi"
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

    # If the user's own chosen_key values clash, say so plainly rather than
    # prefilling the same rows again and stopping on every future run.
    hand_picked = [group for group in collisions
                   if all(record.key_source == "disambiguations.csv"
                          for record in group)]
    if hand_picked:
        lines = []
        for group in hand_picked:
            lines.append(f"'{group[0].normalised_key}' was chosen for "
                         f"{len(group)} different records:")
            for record in group:
                lines.append(f"    - record_id {record.record_id}  "
                             f"{record.source_file} :: {record.original_key}")
            lines.append("")
        lines.append("Give each of these rows a different chosen_key in")
        lines.append("disambiguations.csv, then run this action again.")
        raise PipelineStop(
            "Cannot normalise keys: two chosen_key values in disambiguations.csv "
            "are identical", lines, workspace.disambiguations_csv)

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
