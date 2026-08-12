"""Surname extraction, passport-style transliteration and key construction."""

from __future__ import annotations

import re

from .bibtex import fold_to_ascii, latex_to_text

# Passport / ICAO machine-readable-zone transliteration. These expansions are
# applied before generic accent folding, because "Grönlund" must become
# "Groenlund" rather than "Gronlund".
PASSPORT_MAP = {
    "ä": "ae", "Ä": "Ae", "ö": "oe", "Ö": "Oe", "ü": "ue", "Ü": "Ue",
    "ß": "ss", "ẞ": "Ss",
    "ø": "oe", "Ø": "Oe", "æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe",
    "å": "aa", "Å": "Aa",
    "þ": "th", "Þ": "Th", "ð": "d", "Ð": "D",
    "đ": "d", "Đ": "D", "ł": "l", "Ł": "L", "ı": "i", "İ": "I",
    "ñ": "n", "Ñ": "N", "ç": "c", "Ç": "C",
}

# Lowercase name particles that belong to the surname (tussenvoegsels etc.).
PARTICLES = {
    "van", "von", "vom", "van't", "vande", "vander", "de", "del", "della",
    "dei", "der", "den", "di", "da", "das", "dos", "du", "la", "le", "el",
    "al", "bin", "ibn", "ter", "ten", "te", "af", "av", "zu", "zur", "st",
    "mac", "abu", "ould",
}

_SPLIT_SURNAME = re.compile(r"[\s\-'’‘`_./]+")


def transliterate(value: str) -> str:
    """Passport-style transliteration down to plain A-Z / a-z."""
    out = latex_to_text(value)
    for source, target in PASSPORT_MAP.items():
        out = out.replace(source, target)
    out = fold_to_ascii(out)
    return out


def split_authors(author_field: str) -> list[str]:
    """Split a BibTeX author field on top-level ' and ' separators."""
    if not author_field:
        return []
    parts: list[str] = []
    depth = 0
    buffer: list[str] = []
    index = 0
    text = author_field
    while index < len(text):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        if depth == 0 and text[index:index + 5].lower() == " and ":
            parts.append("".join(buffer))
            buffer = []
            index += 5
            continue
        buffer.append(char)
        index += 1
    parts.append("".join(buffer))
    cleaned = [part.strip().strip(",").strip() for part in parts]
    return [part for part in cleaned if part and part.lower() != "others"]


def surname_of(author: str) -> str:
    """Extract the family name from a single BibTeX author string."""
    name = author.strip()
    if not name:
        return ""
    if name.startswith("{") and name.endswith("}"):
        # A corporate author such as {World Health Organization} is atomic.
        depth = 0
        for position, char in enumerate(name):
            depth += 1 if char == "{" else (-1 if char == "}" else 0)
            if depth == 0 and position < len(name) - 1:
                break
        else:
            return name[1:-1].strip()
    if "," in name:
        surname = name.split(",", 1)[0]
    else:
        tokens = [token for token in name.split() if token]
        if not tokens:
            return ""
        if len(tokens) == 1:
            surname = tokens[0]
        else:
            start = len(tokens) - 1
            for position in range(len(tokens) - 1):
                if position == 0:
                    continue
                bare = tokens[position].strip("{}").lower()
                if bare in PARTICLES:
                    start = position
                    break
            else:
                # A leading lowercase particle (e.g. "van Fenema, ..." written
                # without a comma) still belongs to the surname.
                bare_first = tokens[0].strip("{}")
                if bare_first.lower() in PARTICLES and bare_first[:1].islower():
                    start = 0
            surname = " ".join(tokens[start:])
    # Braces are left in place: transliteration needs to see escapes such as
    # {\o} before they are flattened.
    return surname.strip()


def _capitalise(chunk: str) -> str:
    if not chunk:
        return ""
    if chunk.isupper() and len(chunk) > 1:
        return chunk[0] + chunk[1:].lower()
    return chunk[0].upper() + chunk[1:]


def surname_to_camel(surname: str) -> str:
    """`Burton-Jones` -> `BurtonJones`, `o'brien` -> `OBrien`, `ÖSTERLE` -> `Oesterle`."""
    ascii_name = transliterate(surname)
    chunks = [chunk for chunk in _SPLIT_SURNAME.split(ascii_name) if chunk]
    cleaned = []
    for chunk in chunks:
        letters = re.sub(r"[^A-Za-z]", "", chunk)
        if letters:
            cleaned.append(_capitalise(letters))
    return "".join(cleaned)


def author_stem(author_field: str, editor_field: str = "") -> str:
    """The author part of a normalised key: up to three surnames, else EtAl."""
    authors = split_authors(author_field) or split_authors(editor_field)
    surnames = [surname_to_camel(surname_of(author)) for author in authors]
    surnames = [surname for surname in surnames if surname]
    if not surnames:
        return "Anon"
    if len(surnames) > 3:
        return surnames[0] + "EtAl"
    return "".join(surnames)


def build_key(author_field: str, year: str, abbreviation: str | None = None,
              editor_field: str = "") -> str:
    stem = author_stem(author_field, editor_field)
    key = f"{stem}{year or 'nd'}"
    if abbreviation:
        key = f"{key}_{abbreviation}"
    return key


def sanitise_filename(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.+-]", "_", key) or "entry"
