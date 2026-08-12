"""APA7-flavoured citation strings for the screening interfaces."""

from __future__ import annotations

import html
import re

from .bibtex import BibEntry, latex_to_text
from .names import split_authors, surname_of


def _initials(given: str) -> str:
    given = given.replace(".", " ").strip()
    pieces = [piece for piece in re.split(r"\s+", given) if piece]
    initials = []
    for piece in pieces:
        subparts = [part for part in piece.split("-") if part]
        initials.append("-".join(f"{part[0].upper()}." for part in subparts))
    return " ".join(initials)


def _format_author(author: str) -> str:
    author = author.strip()
    if not author:
        return ""
    if "," in author:
        surname, _, given = author.partition(",")
        surname = surname.strip()
        given = given.strip()
    else:
        surname = surname_of(author)
        given = author[:len(author) - len(surname)].strip() if surname else ""
    surname = latex_to_text(surname).replace("{", "").replace("}", "")
    given = latex_to_text(given)
    initials = _initials(given)
    return f"{surname}, {initials}" if initials else surname


def format_author_list(entry: BibEntry) -> str:
    authors = split_authors(entry.get("author")) or split_authors(entry.get("editor"))
    formatted = [_format_author(author) for author in authors]
    formatted = [name for name in formatted if name]
    if not formatted:
        return ""
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + f", & {formatted[-1]}"
    head = ", ".join(formatted[:19])
    return f"{head}, ... {formatted[-1]}"


def _pages(entry: BibEntry) -> str:
    pages = entry.text("pages").replace("--", "–").replace("-", "–")
    return re.sub(r"\s+", "", pages)


def _title(entry: BibEntry) -> str:
    title = entry.title.rstrip(".")
    return title


def _segments(entry: BibEntry) -> list[tuple[str, str]]:
    """Build the citation as (kind, text) segments.

    kind is one of: plain, italic, mono.
    """
    segments: list[tuple[str, str]] = []
    authors = format_author_list(entry)
    year = entry.year or "n.d."
    prefix = f"{authors} ({year}). " if authors else f"({year}). "
    title = _title(entry)
    segments.append(("plain", f"{prefix}{title}. " if title else prefix))

    journal = entry.text("journal") or entry.text("journaltitle")
    booktitle = entry.text("booktitle") or entry.text("book_title")
    volume = entry.text("volume")
    number = entry.text("number") or entry.text("issue")
    pages = _pages(entry)
    publisher = entry.text("publisher")
    tail_parts: list[tuple[str, str]] = []

    if journal:
        tail_parts.append(("italic", journal))
        if volume:
            tail_parts.append(("plain", ", "))
            tail_parts.append(("italic", volume))
            if number:
                tail_parts.append(("plain", f"({number})"))
        elif number:
            tail_parts.append(("plain", f", ({number})"))
        if pages:
            tail_parts.append(("plain", f", {pages}"))
        tail_parts.append(("plain", ". "))
    elif booktitle:
        tail_parts.append(("plain", "In "))
        tail_parts.append(("italic", booktitle))
        if pages:
            tail_parts.append(("plain", f" (pp. {pages})"))
        tail_parts.append(("plain", ". "))
        if publisher:
            tail_parts.append(("plain", f"{publisher}. "))
    else:
        if entry.entry_type in ("book", "inbook", "phdthesis", "mastersthesis",
                                "techreport", "manual"):
            school = entry.text("school") or entry.text("institution")
            if entry.entry_type in ("phdthesis", "mastersthesis"):
                label = ("Doctoral dissertation"
                         if entry.entry_type == "phdthesis"
                         else "Master's thesis")
                tail_parts.append(("plain", f"[{label}]. "))
            if school:
                tail_parts.append(("plain", f"{school}. "))
            elif publisher:
                tail_parts.append(("plain", f"{publisher}. "))
        elif publisher:
            tail_parts.append(("plain", f"{publisher}. "))

    segments.extend(tail_parts)

    doi = entry.doi
    if doi:
        segments.append(("plain", "doi:"))
        segments.append(("mono", doi))
    else:
        url = entry.text("url")
        if url:
            segments.append(("plain", "url:"))
            segments.append(("mono", url))
    return segments


def citation_plain(entry: BibEntry) -> str:
    text = "".join(
        f"`{value}`" if kind == "mono" else value
        for kind, value in _segments(entry)
    )
    return re.sub(r"\s+", " ", text).strip()


def citation_html(entry: BibEntry) -> str:
    pieces = []
    for kind, value in _segments(entry):
        escaped = html.escape(value)
        if kind == "italic":
            pieces.append(f"<em>{escaped}</em>")
        elif kind == "mono":
            pieces.append(f'<code class="doi">{escaped}</code>')
        else:
            pieces.append(escaped)
    return "".join(pieces).strip()
