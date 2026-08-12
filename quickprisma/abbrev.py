"""Venue -> abbreviation lookup driven by user-manual-data/abbreviations.csv."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .bibtex import BibEntry, fold_to_ascii

TEMPLATE = """abbreviation,full_name
EJIS,european journal of information systems
MISQ,mis quarterly
MISQ,management information systems quarterly
ICIS,international conference on information systems
ICIS,proceedings of the international conference on information systems
"""


def normalise_venue(value: str) -> str:
    folded = fold_to_ascii(value).lower()
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    return folded.strip()


class AbbreviationTable:
    def __init__(self, mapping: dict[str, str], path: Path):
        self.mapping = mapping
        self.path = path

    @classmethod
    def load(cls, path: Path) -> "AbbreviationTable":
        mapping: dict[str, str] = {}
        if path.exists():
            with path.open(newline="", encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    if not row:
                        continue
                    abbreviation = (row.get("abbreviation") or "").strip()
                    full_name = (row.get("full_name") or "").strip()
                    if not abbreviation:
                        continue
                    if full_name:
                        mapping.setdefault(normalise_venue(full_name), abbreviation)
                    mapping.setdefault(normalise_venue(abbreviation), abbreviation)
        return cls(mapping, path)

    def match(self, entry: BibEntry) -> tuple[str | None, str]:
        """Return (abbreviation, venue_text_that_matched_or_was_tried)."""
        candidates = entry.venue_candidates()
        for candidate in candidates:
            abbreviation = self.mapping.get(normalise_venue(candidate))
            if abbreviation:
                return abbreviation, candidate
        return None, candidates[0] if candidates else ""

    def __len__(self) -> int:
        return len(self.mapping)
