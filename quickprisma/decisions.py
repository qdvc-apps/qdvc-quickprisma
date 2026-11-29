"""Reading the decisions the user downloads from the screening pages."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .names import sanitise_filename
from .workspace import Workspace

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover
    yaml = None

PRESCREENING_COLUMNS = ["bibtex_key", "decision", "exclusion_reason"]
SCREENING_COLUMNS = ["bibtex_key", "decision", "exclusion_reason",
                     "classification", "quote_count"]
NOT_RETRIEVED_REASON = "Full-text could not be retrieved"


def read_decisions(path: Path) -> dict[str, dict[str, str]]:
    decisions: dict[str, dict[str, str]] = {}
    if not path.exists():
        return decisions
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            clean = {(key or "").strip(): (value or "").strip()
                     for key, value in row.items() if key}
            bibtex_key = clean.get("bibtex_key", "")
            if not bibtex_key:
                continue
            decision = clean.get("decision", "").upper()
            if decision not in ("INCLUDE", "EXCLUDE"):
                decision = ""
            clean["decision"] = decision
            decisions[bibtex_key] = clean
    return decisions


# ---------------------------------------------------------------------------
# quotes
# ---------------------------------------------------------------------------

def _quote_file(workspace: Workspace, bibtex_key: str) -> Path:
    return workspace.quotes_dir / f"{sanitise_filename(bibtex_key)}.yaml"


def _mini_quote_parse(text: str) -> dict:
    """Fallback reader (no PyYAML) for the two quote formats quickprisma writes.

    Per-paper files have a top-level `quotes:` list; the bundle the screening
    page downloads has `records:` mapping each key to such a list. As in YAML,
    a `text: |` block is every following line indented further than `text:`,
    with the block's own indentation taken from its first line, so it reads
    both formats (and lines starting with `#` inside a quote are kept).
    """
    result: dict = {}
    records: dict | None = None
    current_list: list | None = None
    current_quote: dict[str, str] | None = None
    item_indent = -1
    block: list[str] | None = None
    block_owner_indent = 0
    block_indent: int | None = None

    def scalar(value: str) -> str:
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            return value[1:-1]
        return value

    def close_block() -> None:
        nonlocal block, block_indent
        if block is not None and current_quote is not None:
            current_quote["text"] = "\n".join(block).strip()
        block, block_indent = None, None

    for raw in text.splitlines():
        indent = len(raw) - len(raw.lstrip())
        stripped = raw.strip()
        if block is not None:
            if not stripped:
                block.append("")
                continue
            if indent > block_owner_indent:
                if block_indent is None:
                    block_indent = indent
                block.append(raw[min(indent, block_indent):])
                continue
            close_block()
        if not stripped or stripped.startswith("#"):
            continue
        if indent == 0:
            current_quote, item_indent = None, -1
            name, _, value = stripped.partition(":")
            name, value = name.strip(), value.strip()
            if name == "records":
                records = {}
                result["records"] = records
                current_list = None
            elif name == "quotes":
                current_list = []
                result["quotes"] = current_list
                records = None
            else:
                result[name] = scalar(value)
            continue
        if stripped.startswith("- ") or stripped == "-":
            if current_list is None:
                continue
            current_quote = {"pages": "", "text": ""}
            current_list.append(current_quote)
            item_indent = indent
            stripped = stripped[1:].strip()
            indent += 2
            if not stripped:
                continue
        elif records is not None and indent <= item_indent or (
                records is not None and current_quote is None):
            # A bibtex key inside `records:`.
            key = scalar(stripped[:-1]) if stripped.endswith(":") else ""
            if key:
                current_list = []
                records[key] = current_list
                current_quote, item_indent = None, -1
            continue
        if current_quote is None:
            continue
        match = re.match(r"([A-Za-z_]+):\s*(.*)$", stripped)
        if not match:
            continue
        name, value = match.group(1), match.group(2).strip()
        if value in ("|", "|-", "|+"):
            block, block_owner_indent, block_indent = [], indent, None
        else:
            current_quote[name] = scalar(value)
    close_block()
    return result


def _parse_quote_document(text: str) -> object:
    if yaml is not None:
        return yaml.safe_load(text) or {}
    return _mini_quote_parse(text)


def read_quotes(workspace: Workspace, bibtex_key: str) -> list[dict[str, str]]:
    path = _quote_file(workspace, bibtex_key)
    if not path.exists():
        return []
    data = _parse_quote_document(path.read_text(encoding="utf-8"))
    quotes: list[dict[str, str]] = []
    if isinstance(data, dict):
        raw_quotes = data.get("quotes")
        if raw_quotes is None and "records" in data:
            records = data.get("records") or {}
            raw_quotes = records.get(bibtex_key, []) if isinstance(records, dict) else []
        for item in raw_quotes or []:
            if isinstance(item, dict):
                quotes.append({
                    "pages": str(item.get("pages", "") or "").strip(),
                    "text": str(item.get("text", "") or "").strip(),
                })
    return [quote for quote in quotes if quote["text"]]


def read_all_quotes(workspace: Workspace, keys: list[str]) -> dict[str, list[dict[str, str]]]:
    return {key: read_quotes(workspace, key) for key in keys}


def _yaml_block(text: str, indent: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(f"{indent}{line}".rstrip() for line in lines)


def write_quotes(workspace: Workspace, bibtex_key: str,
                 quotes: list[dict[str, str]]) -> Path:
    workspace.quotes_dir.mkdir(parents=True, exist_ok=True)
    path = _quote_file(workspace, bibtex_key)
    lines = [f"bibtex_key: {bibtex_key}", "quotes:"]
    for quote in quotes:
        pages = str(quote.get("pages", "") or "").replace('"', "'")
        lines.append(f'  - pages: "{pages}"')
        lines.append("    text: |")
        lines.append(_yaml_block(str(quote.get("text", "") or ""), "      "))
    if not quotes:
        lines[-1] = "quotes: []"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def apply_quotes_bundle(workspace: Workspace) -> tuple[int, int]:
    """Split a downloaded quotes-bundle.yaml into per-record files."""
    bundle = workspace.quotes_bundle
    if not bundle.exists():
        return 0, 0
    data = _parse_quote_document(bundle.read_text(encoding="utf-8"))
    records = {}
    if isinstance(data, dict):
        records = data.get("records") if isinstance(data.get("records"), dict) else data
    written = 0
    quote_count = 0
    for bibtex_key, quotes in (records or {}).items():
        if not isinstance(quotes, list):
            continue
        cleaned = [{"pages": str((item or {}).get("pages", "") or "").strip(),
                    "text": str((item or {}).get("text", "") or "").strip()}
                   for item in quotes if isinstance(item, dict)]
        cleaned = [quote for quote in cleaned if quote["text"]]
        if cleaned:
            write_quotes(workspace, str(bibtex_key), cleaned)
            written += 1
            quote_count += len(cleaned)
        else:
            path = _quote_file(workspace, str(bibtex_key))
            if path.exists():
                path.unlink()
    bundle.unlink()
    return written, quote_count
