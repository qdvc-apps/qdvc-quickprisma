"""Reading REFER (`refer`) bibliographic databases as if they were .bib files.

Every rule here says where it comes from, because REFER is easy to over-fit to
the files one happens to have seen (see the QDVC Cursed Knowledge entry
"Parser rules inferred from typical samples instead of the format's
definition"). Three kinds of source are used, in this order of authority:

[spec]   The groff refer(1) manual page (groff 1.24.1), "Bibliographic
         records", and groff's own reader (`reference::reference` in
         src/preproc/refer/ref.cpp) where the manual is silent. These decide
         structure: where records start and end, what a field is, and what
         repetition means.
[dialect] Tags that EndNote's "tagged" export and Zotero's Refer/BibIX export
         add (%0, %U, %@, %8, %Z, %7, ...). The spec doesn't define them, so
         reading them can't change how a valid classic file is read. They
         never change structure: in particular, %0 does not start a record.
[tolerance] Choices for input the spec leaves undefined, each one checked so it
         can't change how valid input is read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .bibtex import BibEntry
from .names import PARTICLES

REFER_SUFFIX = ".refer.txt"

# [spec] fields other than %A and %E replace earlier occurrences; the order
# of multiple %A and %E fields is significant.
MULTI_VALUED = frozenset("AE")

_DOI = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)$",
                  re.IGNORECASE)
_ISBN = re.compile(r"^(?:ISBN[:\s]*)?((?:97[89][\s-]?)?(?:\d[\s-]?){9}[\dXx])$",
                   re.IGNORECASE)
_ISSN = re.compile(r"^(?:ISSN[:\s]*)?(\d{4}-?\d{3}[\dXx])$", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(1[6-9]\d{2}|20\d{2}|21\d{2})(?!\d)")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
           "nov", "dec")
# [spec] "If the name contains a suffix such as 'Jr.' or 'III', it should be
# separated from the surname by a comma."
_NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v", "2nd", "3rd"}
# [spec] "name the editors in %A fields and append ', (ed.)' or ', (eds.)'".
_EDITOR_MARK = re.compile(r",?\s*\(eds?\.?\)\s*$", re.IGNORECASE)

# [dialect] EndNote %0 reference types -> BibTeX entry types.
_ENDNOTE_TYPES = {
    "journal article": "article", "electronic article": "article",
    "magazine article": "article", "newspaper article": "article",
    "book": "book", "edited book": "book", "electronic book": "book",
    "book section": "incollection", "electronic book section": "incollection",
    "conference proceedings": "inproceedings", "conference paper": "inproceedings",
    "thesis": "phdthesis", "report": "techreport", "manuscript": "unpublished",
}

# A small set of roff escapes that a native refer database may contain.
_ROFF_ESCAPES = (("\\&", ""), ("\\(em", "—"), ("\\(en", "–"), ("\\(hy", "-"),
                 ("\\-", "-"), ("\\(aq", "'"), ("\\(dq", '"'), ("\\e", "\\"))


class ReferFormatError(Exception):
    """A .refer.txt file that doesn't follow the REFER format."""


@dataclass
class ReferRecord:
    number: int                  # 1-based position in the file
    line: int                    # line the record starts on
    fields: dict[str, list[str]] = field(default_factory=dict)

    def first(self, tag: str) -> str:
        values = self.fields.get(tag) or []
        return values[0] if values else ""


@dataclass
class ReferFile:
    records: list[ReferRecord]
    # [tolerance] lines the spec gives no meaning to: (line number, text).
    ignored_lines: list[tuple[int, str]] = field(default_factory=list)


def _field_line(line: str) -> tuple[str, str] | None:
    """(tag, value) if the line starts a field, else None.

    [spec] A field is "a percent sign %, an alphanumeric character classifying
    it, one space, and its contents". groff's reader accepts any character as
    the tag and skips the space only if it is there, so `%@ 1234-5678` and
    `%Tvalue` are fields too.
    """
    if not line.startswith("%") or len(line) < 2 or line[1].isspace():
        return None
    value = line[2:]
    if value.startswith(" "):
        value = value[1:]
    return line[1], value


def looks_like_refer(text: str) -> tuple[bool, str]:
    """Whether the text can be a REFER database, and if not, why not.

    [spec] groff's reader requires a record to begin with a field. An empty
    file is a valid database with no records (a search with no hits).
    """
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line.strip():
            continue
        if _field_line(line) is not None:
            return True, ""
        preview = line.strip()
        if len(preview) > 60:
            preview = preview[:57] + "..."
        return False, (f"line {number} is the first non-blank line and doesn't start a "
                       f"REFER field (% followed by a tag letter): {preview!r}")
    return True, ""


def parse_refer(text: str) -> ReferFile:
    """Split a REFER database into records of tagged fields."""
    records: list[ReferRecord] = []
    ignored: list[tuple[int, str]] = []
    current: ReferRecord | None = None
    open_tag: str | None = None
    open_parts: list[str] = []

    def close_field() -> None:
        nonlocal open_tag, open_parts
        if current is not None and open_tag is not None:
            value = re.sub(r"\s+", " ", " ".join(open_parts)).strip()
            # [spec] "If a field's contents are empty, the field is ignored",
            # so an empty repeat doesn't erase an earlier value either.
            if value:
                if open_tag in MULTI_VALUED:
                    current.fields.setdefault(open_tag, []).append(value)
                else:
                    current.fields[open_tag] = [value]
        open_tag, open_parts = None, []

    def close_record() -> None:
        nonlocal current
        close_field()
        if current is not None and current.fields:
            records.append(current)
        current = None

    for number, raw in enumerate(text.splitlines(), 1):
        # [spec] groff strips trailing white space from each line of a field.
        line = raw.rstrip()
        # [spec] records are separated by one or more blank lines.
        # [tolerance] a line of only spaces or tabs counts as blank.
        if not line.strip():
            close_record()
            continue
        parsed = _field_line(line)
        if parsed is not None:
            close_field()
            if current is None:
                current = ReferRecord(number=len(records) + 1, line=number)
            open_tag, value = parsed
            open_parts = [value]
            continue
        if line.startswith("%"):
            # A bare % or "% text": no tag, so not a field. groff stops the
            # previous field at any line starting with %.
            close_field()
            ignored.append((number, line))
            continue
        if open_tag is not None:
            # [spec, from groff's reader] a line not starting with % continues
            # the previous field; the lines are joined with a space.
            open_parts.append(line)
            continue
        # [tolerance] text before a record's first field has no meaning in the
        # spec; it is skipped and reported rather than guessed at.
        ignored.append((number, line))
    close_record()
    for index, record in enumerate(records, 1):
        record.number = index
    return ReferFile(records=records, ignored_lines=ignored)


# ---------------------------------------------------------------------------
# REFER record -> BibEntry
# ---------------------------------------------------------------------------

def _decode_roff(value: str) -> str:
    for escape, replacement in _ROFF_ESCAPES:
        value = value.replace(escape, replacement)
    return value


_LATEX_ESCAPES = {"\\": "\\textbackslash{}", "{": "\\textbraceleft{}",
                  "}": "\\textbraceright{}", "&": "\\&", "%": "\\%", "$": "\\$",
                  "#": "\\#", "_": "\\_"}


def _latex(value: str) -> str:
    """Plain text -> the LaTeX-encoded form BibEntry stores.

    The same escapes as bibtex.text_to_latex, plus braces, which REFER text may
    contain unbalanced and which would otherwise break the written .bib file.
    """
    return "".join(_LATEX_ESCAPES.get(char, char) for char in _decode_roff(value))


def _verbatim(value: str) -> str:
    """For DOIs and URLs, which BibTeX keeps verbatim: only braces are unsafe."""
    return value.replace("{", "%7B").replace("}", "%7D")


def _bibtex_name(name: str) -> str:
    """One %A or %E name -> a BibTeX author name."""
    name = _decode_roff(name).strip()
    if re.search(r"\s+and\s+", name, re.IGNORECASE):
        # [spec] each %A is one name, so an "and" inside it is part of the name
        # (an organisation); braces stop BibTeX splitting it.
        return "{" + _latex(name) + "}"
    head, comma, tail = name.partition(",")
    if comma and tail.strip().rstrip(".").lower() in _NAME_SUFFIXES and "," not in tail:
        # [spec] "Martin Luther King, Jr." -> BibTeX "King, Jr., Martin Luther".
        # groff takes the surname as the last word before the comma; lowercase
        # particles before it (van, de, ...) stay with it, as for .bib names.
        words = head.split()
        start = len(words) - 1
        while start > 0 and words[start - 1] in PARTICLES:
            start -= 1
        if start > 0:
            return _latex(f"{' '.join(words[start:])}, {tail.strip()}, "
                          f"{' '.join(words[:start])}")
    # [tolerance] "Surname, Given" (the EndNote form) is already BibTeX's form,
    # and "Given Surname" (the groff form) BibTeX also understands.
    return _latex(name)


def _identifier(value: str) -> tuple[str, str]:
    """Classify an identifier by its syntax: ('doi'|'isbn'|'issn'|'', value)."""
    text = value.strip()
    match = _DOI.match(text)
    if match:
        return "doi", match.group(1).rstrip(".,;")
    match = _ISBN.match(text)
    if match:
        return "isbn", match.group(1)
    match = _ISSN.match(text)
    if match:
        return "issn", match.group(1)
    return "", text


def _entry_type(record: ReferRecord) -> str:
    endnote = record.first("0").strip().lower()
    if endnote in _ENDNOTE_TYPES:
        return _ENDNOTE_TYPES[endnote]
    # [spec] groff's classify(): J -> journal article, B -> article in book,
    # G or R -> tech report, I -> book, otherwise other.
    if "J" in record.fields:
        return "article"
    if "B" in record.fields:
        return "incollection"
    if "G" in record.fields or "R" in record.fields:
        return "techreport"
    if "I" in record.fields:
        return "book"
    return "misc"


def to_bib_entry(record: ReferRecord, source_file: str = "", source_group: str = "",
                 order: int = 0) -> BibEntry:
    get = record.first
    fields: dict[str, str] = {}
    notes: list[str] = []

    authors = list(record.fields.get("A", []))
    editors = list(record.fields.get("E", []))
    # [spec] editors with no authors are given as %A with ", (eds.)" on the last.
    if authors and _EDITOR_MARK.search(authors[-1]) and not editors:
        editors = [_EDITOR_MARK.sub("", name) for name in authors]
        authors = []
    if authors:
        fields["author"] = " and ".join(_bibtex_name(name) for name in authors)
    elif get("Q"):
        # [spec] %Q names an institutional author when there are no %A fields.
        fields["author"] = "{" + _latex(get("Q")) + "}"
    if editors:
        fields["editor"] = " and ".join(_bibtex_name(name) for name in editors)

    simple = (("T", "title"), ("J", "journal"), ("B", "booktitle"), ("V", "volume"),
              ("N", "number"), ("P", "pages"), ("I", "publisher"), ("C", "address"),
              ("S", "series"), ("K", "keywords"), ("X", "abstract"),
              # [dialect] tags the spec doesn't define:
              ("7", "edition"))
    for tag, name in simple:
        if get(tag):
            fields[name] = _latex(get(tag))

    # [spec] %D is the date; the year is what the pipeline needs.
    # [dialect] EndNote puts a fuller date in %8.
    for tag in ("D", "8"):
        year = _YEAR.search(get(tag))
        if year:
            fields["year"] = year.group(1)
            month = re.search(r"\b(" + "|".join(_MONTHS) + r")[a-z]*\.?\b", get(tag),
                              re.IGNORECASE)
            if month and tag == "D":
                fields["month"] = month.group(1).lower()
            break
    else:
        if get("D"):  # "in press", "unknown", ...
            fields["year"] = _latex(get("D"))

    # Identifiers. [spec] %G is "the U.S. government ordering number, ISBN, DOI,
    # or other unique identifier"; %R identifies a report. [dialect] EndNote and
    # Zotero write the DOI in %R and an ISBN or ISSN in %@. A value only counts
    # as a DOI, ISBN or ISSN if it has that syntax, which a report number can't
    # have, so classic files are read as the spec says.
    for tag in ("G", "R", "@"):
        if not get(tag):
            continue
        kind, value = _identifier(get(tag))
        if kind and kind not in fields:
            fields[kind] = _verbatim(value) if kind == "doi" else value
        elif tag == "R" and "number" not in fields:
            fields["number"] = _latex(value)
        elif not kind:
            notes.append(value)
    if get("U"):
        fields["url"] = _verbatim(get("U"))
    if get("I") and _entry_type(record) == "techreport":
        fields["institution"] = fields["publisher"]

    # [spec] %O is other information; [dialect] %Z holds notes.
    if get("O"):
        notes.insert(0, get("O"))
    if get("Z"):
        notes.append(get("Z"))
    if notes:
        fields["note"] = _latex(". ".join(note.rstrip(". ") for note in notes))

    return BibEntry(entry_type=_entry_type(record),
                    # REFER has no citation keys. %L ("label" in groff) means
                    # "call number" in EndNote, so it isn't used; the position
                    # in the file is what lets you find the record again.
                    key=f"record {record.number} (line {record.line})",
                    fields=fields, source_file=source_file,
                    source_group=source_group, order=order)


def read_text(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ReferFormatError(f"Could not decode {path}")  # pragma: no cover


def parse_file(path: Path, source_group: str = "",
               start_order: int = 0) -> tuple[list[BibEntry], ReferFile]:
    """Read one .refer.txt file. Raises ReferFormatError if it isn't REFER."""
    text = read_text(path)
    ok, reason = looks_like_refer(text)
    if not ok:
        raise ReferFormatError(reason)
    parsed = parse_refer(text)
    entries = [to_bib_entry(record, source_file=path.name, source_group=source_group,
                            order=start_order + index)
               for index, record in enumerate(parsed.records, 1)]
    return entries, parsed


def is_refer_path(path: Path) -> bool:
    return path.name.lower().endswith(REFER_SUFFIX)
