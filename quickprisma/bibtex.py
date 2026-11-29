"""Dependency-free BibTeX reading and writing.

The parser is deliberately forgiving: real-world exports from Scopus, Web of
Science, EBSCO and Google Scholar are messy, and a literature review should not
fall over because one record has an unbalanced quote.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# LaTeX -> unicode
# --------------------------------------------------------------------------

_ACCENT_COMMANDS = {
    '"': {"a": "ä", "e": "ë", "i": "ï", "o": "ö", "u": "ü", "y": "ÿ",
          "A": "Ä", "E": "Ë", "I": "Ï", "O": "Ö", "U": "Ü"},
    "'": {"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ú", "y": "ý", "c": "ć",
          "n": "ń", "s": "ś", "z": "ź", "A": "Á", "E": "É", "I": "Í", "O": "Ó",
          "U": "Ú", "C": "Ć", "N": "Ń", "S": "Ś", "Z": "Ź"},
    "`": {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù",
          "A": "À", "E": "È", "I": "Ì", "O": "Ò", "U": "Ù"},
    "^": {"a": "â", "e": "ê", "i": "î", "o": "ô", "u": "û",
          "A": "Â", "E": "Ê", "I": "Î", "O": "Ô", "U": "Û"},
    "~": {"a": "ã", "n": "ñ", "o": "õ", "A": "Ã", "N": "Ñ", "O": "Õ"},
    "c": {"c": "ç", "s": "ş", "C": "Ç", "S": "Ş"},
    "v": {"c": "č", "s": "š", "z": "ž", "r": "ř", "e": "ě", "d": "ď",
          "C": "Č", "S": "Š", "Z": "Ž", "R": "Ř", "E": "Ě"},
    "u": {"a": "ă", "g": "ğ", "A": "Ă", "G": "Ğ"},
    "H": {"o": "ő", "u": "ű", "O": "Ő", "U": "Ű"},
    "r": {"a": "å", "u": "ů", "A": "Å", "U": "Ů"},
    "k": {"a": "ą", "e": "ę", "A": "Ą", "E": "Ę"},
    ".": {"z": "ż", "e": "ė", "Z": "Ż", "E": "Ė"},
    "=": {"a": "ā", "e": "ē", "i": "ī", "o": "ō", "u": "ū",
          "A": "Ā", "E": "Ē", "I": "Ī", "O": "Ō", "U": "Ū"},
}

_SYMBOL_COMMANDS = {
    "ss": "ß", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "o": "ø", "O": "Ø", "aa": "å", "AA": "Å", "l": "ł", "L": "Ł",
    "dh": "ð", "DH": "Ð", "th": "þ", "TH": "Þ", "dj": "đ", "DJ": "Đ",
    "i": "i", "j": "j", "&": "&", "%": "%", "$": "$", "#": "#", "_": "_",
    "textquotesingle": "'", "textquoteright": "’", "textquoteleft": "‘",
    "textendash": "–", "textemdash": "—", "ldots": "…", "dots": "…",
    "textregistered": "®", "textcopyright": "©", "texttrademark": "™",
    "textdegree": "°", "textbackslash": "\\", "textasciitilde": "~",
    "textbraceleft": "{", "textbraceright": "}",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "mu": "μ",
    "sigma": "σ", "pi": "π", "times": "×", "leq": "≤", "geq": "≥",
}

_STRIP_COMMANDS = (
    "emph", "textit", "textbf", "textsc", "texttt", "textrm", "textnormal",
    "mbox", "text", "url", "href", "mathrm", "textsuperscript",
    "textsubscript", "acronym", "enquote", "textsl", "uppercase", "lowercase",
)


def _decode_accents(value: str) -> str:
    out = value
    # \"{o} / \'{e} / \v{s}
    pattern_braced = re.compile(r'\\([\'"`^~=.]|[cvuHrk])\s*\{(\w)\}')
    pattern_bare = re.compile(r'\\([\'"`^~=.])\s*(\w)')
    pattern_bare_alpha = re.compile(r'\\([cvuHrk])\s+(\w)')

    def sub(match: re.Match) -> str:
        table = _ACCENT_COMMANDS.get(match.group(1), {})
        return table.get(match.group(2), match.group(2))

    for _ in range(3):
        out = pattern_braced.sub(sub, out)
        out = pattern_bare.sub(sub, out)
        out = pattern_bare_alpha.sub(sub, out)
    return out


def _decode_symbols(value: str) -> str:
    out = value
    for name in sorted(_SYMBOL_COMMANDS, key=len, reverse=True):
        replacement = _SYMBOL_COMMANDS[name]
        if name.isalpha():
            emit = lambda _match, value=replacement: value
            out = re.sub(r"\\" + name + r"\{\}", emit, out)
            out = re.sub(r"\{\\" + name + r"\}", emit, out)
            out = re.sub(r"\\" + name + r"(?![A-Za-z])", emit, out)
        else:
            out = out.replace("\\" + name, replacement)
    return out


def latex_to_text(value: str) -> str:
    """Turn a BibTeX field value into readable unicode text."""
    if not value:
        return ""
    out = value.replace("\n", " ").replace("\t", " ")
    out = _decode_accents(out)
    out = _decode_symbols(out)
    for command in _STRIP_COMMANDS:
        out = re.sub(r"\\" + command + r"\s*\{", "{", out)
    out = re.sub(r"\\[A-Za-z]+\s*", " ", out)
    out = out.replace("---", "—").replace("--", "–")
    out = out.replace("``", "“").replace("''", "”").replace("`", "‘")
    out = out.replace("{", "").replace("}", "").replace("\\", "")
    out = re.sub(r"\s+", " ", out)
    return out.strip()


def text_to_latex(value: str) -> str:
    """Escape text so it can be written back into a .bib file safely."""
    out = value.replace("\\", "\\textbackslash{}")
    for char, escape in (("&", "\\&"), ("%", "\\%"), ("$", "\\$"),
                         ("#", "\\#"), ("_", "\\_")):
        out = out.replace(char, escape)
    return out


def fold_to_ascii(value: str) -> str:
    """Best-effort ASCII fold, used for comparisons rather than display."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


# --------------------------------------------------------------------------
# Entries
# --------------------------------------------------------------------------

_VENUE_FIELDS = ("journal", "journaltitle", "booktitle", "book_title",
                 "eventtitle", "series", "howpublished", "publisher")


@dataclass
class BibEntry:
    entry_type: str
    key: str
    fields: dict[str, str] = field(default_factory=dict)
    source_file: str = ""
    source_group: str = ""
    order: int = 0

    def get(self, name: str, default: str = "") -> str:
        return self.fields.get(name.lower(), default)

    def text(self, name: str, default: str = "") -> str:
        return latex_to_text(self.get(name, default))

    @property
    def title(self) -> str:
        return self.text("title")

    @property
    def abstract(self) -> str:
        return self.text("abstract")

    @property
    def year(self) -> str:
        raw = self.get("year").strip()
        match = re.search(r"(1[6-9]\d{2}|20\d{2}|21\d{2})", raw)
        if match:
            return match.group(1)
        for candidate in ("date", "issue_date", "pubdate", "urldate"):
            match = re.search(r"(1[6-9]\d{2}|20\d{2}|21\d{2})",
                              self.get(candidate))
            if match:
                return match.group(1)
        return ""

    @property
    def doi(self) -> str:
        raw = self.text("doi").strip()
        if not raw:
            url = self.text("url")
            match = re.search(r"(10\.\d{4,9}/\S+)", url)
            raw = match.group(1) if match else ""
        raw = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", raw,
                     flags=re.IGNORECASE)
        return raw.strip().rstrip(".,;")

    def venue_candidates(self) -> list[str]:
        found = []
        for name in _VENUE_FIELDS:
            value = self.text(name)
            if value:
                found.append(value)
        return found

    @property
    def venue(self) -> str:
        candidates = self.venue_candidates()
        return candidates[0] if candidates else ""

    def to_bibtex(self, key: str | None = None) -> str:
        lines = [f"@{self.entry_type}{{{key or self.key},"]
        width = max((len(name) for name in self.fields), default=8)
        for name, value in self.fields.items():
            lines.append(f"  {name.ljust(width)} = {{{value}}},")
        if len(lines) > 1:
            lines[-1] = lines[-1].rstrip(",")
        lines.append("}")
        return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

class BibtexParseError(Exception):
    pass


def _read_braced(text: str, start: int) -> tuple[str, int]:
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
        index += 1
    return text[start + 1:], len(text)


def _read_quoted(text: str, start: int) -> tuple[str, int]:
    depth = 0
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == '"' and depth == 0:
            return text[start + 1:index], index + 1
        index += 1
    return text[start + 1:], len(text)


def _read_value(text: str, index: int, strings: dict[str, str]) -> tuple[str, int]:
    parts: list[str] = []
    while index < len(text):
        while index < len(text) and text[index] in " \t\r\n":
            index += 1
        if index >= len(text):
            break
        char = text[index]
        if char == "{":
            value, index = _read_braced(text, index)
            parts.append(value)
        elif char == '"':
            value, index = _read_quoted(text, index)
            parts.append(value)
        else:
            match = re.match(r"[^,}\s#]+", text[index:])
            if not match:
                break
            token = match.group(0)
            index += len(token)
            parts.append(strings.get(token.lower(), token))
        while index < len(text) and text[index] in " \t\r\n":
            index += 1
        if index < len(text) and text[index] == "#":
            index += 1
            continue
        break
    return "".join(parts).strip(), index


def _split_entry_key(body: str) -> tuple[str, int]:
    """Peel the citation key off the front of an entry body.

    Real exports are not tidy. Scopus writes keys containing spaces
    (`@ARTICLE{de Zeeuw2026,`) and Web of Science pads them and uses colons
    (`@article{ WOS:001123234500012,`), so the key is everything up to the first
    comma rather than the first whitespace.
    """
    comma = body.find(",")
    head = body if comma == -1 else body[:comma]
    key = re.sub(r"\s+", " ", head).strip()
    cursor = len(body) if comma == -1 else comma + 1
    if any(char in key for char in "={}"):
        # No comma after the key (or no key at all): keep the first token as the
        # key and skip ahead to the first field so the rest still parses.
        token = re.match(r"\s*(\S*)", body)
        first_field = re.search(r"[A-Za-z][\w\-.]*\s*=", body)
        cursor = first_field.start() if first_field else token.end()
        return token.group(1).strip(), max(cursor, token.end())
    return key, cursor


def parse_string(text: str, source_file: str = "", source_group: str = "",
                 start_order: int = 0) -> list[BibEntry]:
    entries: list[BibEntry] = []
    strings: dict[str, str] = {}
    index = 0
    order = start_order
    length = len(text)
    while index < length:
        at = text.find("@", index)
        if at == -1:
            break
        match = re.match(r"@\s*([A-Za-z]+)\s*[{(]", text[at:])
        if not match:
            index = at + 1
            continue
        entry_type = match.group(1).lower()
        body_start = at + match.end() - 1
        body, next_index = _read_braced(text, body_start)
        if entry_type in ("comment", "preamble"):
            index = next_index
            continue
        if entry_type == "string":
            name, _, value = body.partition("=")
            parsed, _ = _read_value(value, 0, strings)
            strings[name.strip().lower()] = parsed
            index = next_index
            continue

        raw_key, cursor = _split_entry_key(body)
        fields: dict[str, str] = {}
        while cursor < len(body):
            field_match = re.match(r"\s*([A-Za-z][\w\-.]*)\s*=", body[cursor:])
            if not field_match:
                break
            name = field_match.group(1).lower()
            cursor += field_match.end()
            value, cursor = _read_value(body, cursor, strings)
            fields[name] = re.sub(r"\s+", " ", value).strip()
            while cursor < len(body) and body[cursor] in " \t\r\n,":
                cursor += 1
        order += 1
        entries.append(BibEntry(entry_type=entry_type, key=raw_key or f"entry{order}",
                                fields=fields, source_file=source_file,
                                source_group=source_group, order=order))
        index = next_index
    return entries


def parse_file(path: Path, source_group: str = "",
               start_order: int = 0) -> list[BibEntry]:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - latin-1 never fails
        raise BibtexParseError(f"Could not decode {path}")
    return parse_string(text, source_file=path.name, source_group=source_group,
                        start_order=start_order)
