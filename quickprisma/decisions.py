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


def _mini_quote_parse(text: str) -> dict[str, list[dict[str, str]]]:
    """Fallback reader for the bundle format quickprisma itself writes."""
    result: dict[str, list[dict[str, str]]] = {}
    current_key: str | None = None
    current_quote: dict[str, str] | None = None
    collecting_text = False
    text_lines: list[str] = []

    def flush_text() -> None:
        nonlocal collecting_text, text_lines, current_quote
        if collecting_text and current_quote is not None:
            current_quote["text"] = "\n".join(text_lines).strip()
        collecting_text = False
        text_lines = []

    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            if collecting_text:
                text_lines.append("")
            continue
        indent = len(raw) - len(raw.lstrip())
        stripped = raw.strip()
        if collecting_text and indent >= 8:
            text_lines.append(raw[8:] if len(raw) > 8 else "")
            continue
        flush_text()
        if indent == 0 and stripped.rstrip(":") == "records":
            continue
        if indent == 2 and stripped.endswith(":"):
            current_key = stripped[:-1].strip().strip("'\"")
            result[current_key] = []
            continue
        if stripped.startswith("- ") and current_key:
            current_quote = {"pages": "", "text": ""}
            result[current_key].append(current_quote)
            stripped = stripped[2:].strip()
        if current_quote is None:
            continue
        match = re.match(r"([A-Za-z_]+):\s*(.*)$", stripped)
        if match:
            name, value = match.group(1), match.group(2).strip()
            if value == "|" or value == "|-":
                collecting_text = True
                text_lines = []
            else:
                current_quote[name] = value.strip("'\"")
    flush_text()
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
