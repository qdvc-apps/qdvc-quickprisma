"""The four menu actions."""

from __future__ import annotations

import csv
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Callable

from .abbrev import AbbreviationTable
from .apa import citation_html, citation_plain
from .decisions import (NOT_RETRIEVED_REASON, apply_quotes_bundle, read_all_quotes,
                        read_decisions)
from .html_ui import render_page
from .names import sanitise_filename
from .records import (PipelineStop, Record, assign_keys, collect_entries, input_files,
                      deduplicate)
from .report import render_report
from .workspace import Workspace

Logger = Callable[[str], None]

INGEST_LOG_COLUMNS = [
    "order", "source_group", "source_file", "original_key", "record_id", "status",
    "duplicate_of_original_key", "duplicate_match_basis", "duplicate_group_size",
    "kept_because", "has_abstract", "field_count", "normalised_key",
    "abbreviation", "venue", "year", "doi", "title",
]
UNDERLYING_COLUMNS = ["bibtex_key", "citation_apa7", "abstract"]


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _clear_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for child in directory.iterdir():
        if child.name == ".gitkeep":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore",
                                lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_pipeline(workspace: Workspace, log: Logger) -> list[Record]:
    """Parse, deduplicate and key every record. Raises PipelineStop if blocked."""
    files = input_files(workspace)
    if not files:
        raise PipelineStop(
            "No .bib or .refer.txt files found",
            [f"Looked in {workspace.databases_dir}",
             f"        and {workspace.other_dir}",
             "",
             "Drop your database exports into the databases/ subfolder and anything",
             "found by other means (backward/forward citation searching, registers,",
             "colleagues) into other/, then run this action again."],
            workspace.ingest_dir)
    log(f"Reading {len(files)} {'file' if len(files) == 1 else 'files'}...")
    entries = collect_entries(workspace, log)
    if not entries:
        raise PipelineStop("The input files contain no entries",
                           ["Every file parsed, but no @article/@inproceedings/... "
                            "entries or REFER records were found."], workspace.ingest_dir)
    records = deduplicate(entries)
    abbreviations = AbbreviationTable.load(workspace.abbreviations_csv)
    duplicates = sum(1 for record in records if record.status == "duplicate")
    without_doi = sum(1 for record in records if not record.entry.doi)
    log(f"{len(entries)} entries · {duplicates} duplicates (matched on DOI) · "
        f"{len(abbreviations)} venue abbreviations loaded")
    if without_doi:
        log(f"{without_doi} entries carry no DOI, so they cannot be matched to a "
            f"duplicate and were all kept.")
    assign_keys(records, abbreviations, workspace)
    return records


def _kept(records: list[Record]) -> list[Record]:
    return [record for record in records if record.status == "kept"]


def _record_payload(record: Record, loaded: dict) -> dict:
    entry = record.entry
    return {
        "key": record.normalised_key,
        "citation_html": citation_html(entry),
        "abstract": entry.abstract,
        "source_group": record.source_group,
        "haystack": " ".join([record.normalised_key, entry.title,
                              entry.text("author"), record.venue,
                              entry.abstract[:400]]).lower(),
        "loaded": loaded,
    }


# ---------------------------------------------------------------------------
# 1. Ingest -> Prescreening
# ---------------------------------------------------------------------------

def action_ingest(workspace: Workspace, log: Logger) -> None:
    applied, quote_count = apply_quotes_bundle(workspace)
    if applied:
        log(f"Filed {quote_count} quotes from quotes-bundle.yaml into "
            f"user-manual-data/quotes/")
    records = build_pipeline(workspace, log)
    kept = _kept(records)

    by_id = {record.record_id: record for record in kept}
    log_rows = []
    for record in records:
        original = by_id.get(record.duplicate_of)
        log_rows.append({
            "order": record.entry.order,
            "source_group": record.source_group,
            "source_file": record.source_file,
            "original_key": record.original_key,
            "record_id": record.record_id,
            "status": "kept" if record.status == "kept" else "dropped as duplicate",
            "duplicate_of_original_key": (f"{original.source_file} :: "
                                          f"{original.original_key}") if original else "",
            "duplicate_match_basis": record.match_basis,
            "duplicate_group_size": record.duplicate_group_size,
            "kept_because": record.selection_basis,
            "has_abstract": "yes" if record.entry.abstract.strip() else "no",
            "field_count": sum(1 for value in record.entry.fields.values()
                               if str(value).strip()),
            "normalised_key": record.normalised_key if record.status == "kept" else "",
            "abbreviation": record.abbreviation,
            "venue": record.venue,
            "year": record.entry.year,
            "doi": record.entry.doi,
            "title": record.entry.title,
        })
    _write_csv(workspace.prescreening_dir / "LOG_ingest.csv", INGEST_LOG_COLUMNS,
               log_rows)

    decisions = read_decisions(workspace.decisions_prescreening_csv)
    payload = []
    for record in kept:
        loaded_row = decisions.get(record.normalised_key, {})
        payload.append(_record_payload(record, {
            "decision": loaded_row.get("decision", ""),
            "reason": loaded_row.get("exclusion_reason", ""),
            "classification": "",
            "quotes": [],
        }))
    seed_reasons = sorted({row.get("exclusion_reason", "").strip()
                           for row in decisions.values()
                           if row.get("exclusion_reason", "").strip()})

    page = render_page("prescreening", workspace.title, _timestamp(), payload,
                       seed_reasons)
    (workspace.prescreening_dir / "ui-prescreening.html").write_text(page,
                                                                    encoding="utf-8")
    _write_csv(workspace.prescreening_dir / "ui-prescreening.underlying_data.csv",
               UNDERLYING_COLUMNS,
               [{"bibtex_key": record.normalised_key,
                 "citation_apa7": citation_plain(record.entry),
                 "abstract": record.entry.abstract} for record in kept])

    no_abbreviation = sum(1 for record in kept if not record.abbreviation)
    log("")
    log(f"Wrote LOG_ingest.csv, ui-prescreening.html and "
        f"ui-prescreening.underlying_data.csv to {workspace.prescreening_dir.name}/")
    log(f"{len(kept)} unique records ready for prescreening"
        f" ({len(records) - len(kept)} duplicates dropped).")
    if no_abbreviation:
        log(f"{no_abbreviation} records have no venue abbreviation — that is fine, "
            f"their keys simply carry no suffix.")
    if decisions:
        preloaded = sum(1 for record in kept
                        if decisions.get(record.normalised_key, {}).get("decision"))
        log(f"Pre-loaded {preloaded} decisions from "
            f"user-manual-data/decisions-prescreening.csv.")
    log("")
    log(f"Next: open {workspace.prescreening_dir / 'ui-prescreening.html'}")
    log("      in a browser, then save the download to "
        "user-manual-data/decisions-prescreening.csv")


# ---------------------------------------------------------------------------
# 2. Prescreening -> Retrieval
# ---------------------------------------------------------------------------

def action_retrieval(workspace: Workspace, log: Logger) -> None:
    records = build_pipeline(workspace, log)
    kept = _kept(records)
    decisions = read_decisions(workspace.decisions_prescreening_csv)
    if not decisions:
        raise PipelineStop(
            "No prescreening decisions found",
            [f"Expected {workspace.decisions_prescreening_csv}",
             "",
             "Open 02-ready-for-prescreening/ui-prescreening.html, make your",
             "include/exclude calls, download decisions-prescreening.csv and save it",
             "to user-manual-data/ before running this action."],
            workspace.decisions_prescreening_csv)

    included = [record for record in kept
                if decisions.get(record.normalised_key, {}).get("decision") == "INCLUDE"]
    undecided = [record for record in kept
                 if not decisions.get(record.normalised_key, {}).get("decision")]
    if not included:
        raise PipelineStop("No records were included at prescreening",
                           ["Nothing to retrieve. Revisit ui-prescreening.html."],
                           workspace.decisions_prescreening_csv)

    _clear_directory(workspace.retrieval_dir)
    for record in included:
        filename = f"{sanitise_filename(record.normalised_key)}.bib"
        (workspace.retrieval_dir / filename).write_text(
            record.entry.to_bibtex(record.normalised_key), encoding="utf-8")

    log("")
    log(f"Emptied {workspace.retrieval_dir.name}/ and wrote {len(included)} "
        f"single-entry bibtex files (one per record that survived prescreening).")
    if undecided:
        log(f"Heads up: {len(undecided)} records still have no prescreening decision, "
            f"so they were left out.")
    log("")
    log("Next: retrieve the full texts. QDVC Bibliotheca takes a folder of")
    log("single-entry .bib files like this one and helps you pull the PDFs, so point")
    log(f"it at {workspace.retrieval_dir}")


# ---------------------------------------------------------------------------
# 3. Retrieval -> Screening
# ---------------------------------------------------------------------------

def action_screening(workspace: Workspace, log: Logger) -> None:
    applied, quote_count = apply_quotes_bundle(workspace)
    if applied:
        log(f"Filed {quote_count} quotes from quotes-bundle.yaml into "
            f"user-manual-data/quotes/")
    records = build_pipeline(workspace, log)
    kept = _kept(records)
    prescreening = read_decisions(workspace.decisions_prescreening_csv)
    included = [record for record in kept
                if prescreening.get(record.normalised_key, {}).get("decision") == "INCLUDE"]
    if not included:
        raise PipelineStop(
            "Nothing has survived prescreening yet",
            ["Run Ingest → Prescreening, make your decisions in ui-prescreening.html,",
             "save decisions-prescreening.csv to user-manual-data/, then run",
             "Prescreening → Retrieval before this action."],
            workspace.decisions_prescreening_csv)

    bib_count = len(list(workspace.retrieval_dir.glob("*.bib"))) \
        if workspace.retrieval_dir.exists() else 0
    if bib_count != len(included):
        log(f"Note: {workspace.retrieval_dir.name}/ holds {bib_count} .bib files but "
            f"{len(included)} records survived prescreening. Re-run "
            f"Prescreening → Retrieval if that looks wrong.")

    screening = read_decisions(workspace.decisions_screening_csv)
    quotes = read_all_quotes(workspace, [record.normalised_key for record in included])
    payload = []
    for record in included:
        row = screening.get(record.normalised_key, {})
        payload.append(_record_payload(record, {
            "decision": row.get("decision", ""),
            "reason": row.get("exclusion_reason", ""),
            "classification": row.get("classification", ""),
            "quotes": quotes.get(record.normalised_key, []),
        }))
    seed_reasons = sorted({NOT_RETRIEVED_REASON} | {
        row.get("exclusion_reason", "").strip() for row in screening.values()
        if row.get("exclusion_reason", "").strip()})

    page = render_page("screening", workspace.title, _timestamp(), payload,
                       seed_reasons)
    (workspace.screening_dir / "ui-screening.html").write_text(page, encoding="utf-8")
    _write_csv(workspace.screening_dir / "ui-screening.underlying_data.csv",
               UNDERLYING_COLUMNS,
               [{"bibtex_key": record.normalised_key,
                 "citation_apa7": citation_plain(record.entry),
                 "abstract": record.entry.abstract} for record in included])

    loaded_quotes = sum(len(items) for items in quotes.values())
    log("")
    log(f"Wrote ui-screening.html and ui-screening.underlying_data.csv to "
        f"{workspace.screening_dir.name}/ for {len(included)} records.")
    if screening:
        log(f"Pre-loaded {sum(1 for row in screening.values() if row.get('decision'))} "
            f"decisions and {loaded_quotes} quotes from user-manual-data/.")
    log("")
    log(f"Next: open {workspace.screening_dir / 'ui-screening.html'}")
    log("      then save decisions-screening.csv and quotes-bundle.yaml to "
        "user-manual-data/")


# ---------------------------------------------------------------------------
# 4. Screening -> PRISMA chart
# ---------------------------------------------------------------------------

def _fate_of(record: Record, prescreening: dict, screening: dict,
             quote_counts: dict[str, int]) -> tuple[str, str]:
    if record.status == "duplicate":
        return "duplicate", "Duplicate, removed before screening"
    pre = prescreening.get(record.normalised_key, {})
    if pre.get("decision") == "EXCLUDE":
        return "excluded", "Excluded at prescreening"
    if pre.get("decision") != "INCLUDE":
        return "pending", "Awaiting prescreening decision"
    post = screening.get(record.normalised_key, {})
    if post.get("decision") == "EXCLUDE":
        if post.get("exclusion_reason", "").strip().lower() == NOT_RETRIEVED_REASON.lower():
            return "excluded", "Full-text not retrieved"
        return "excluded", "Excluded at screening"
    if post.get("decision") == "INCLUDE":
        return "included", "Included in review"
    return "pending", "Awaiting screening decision"


def action_report(workspace: Workspace, log: Logger) -> None:
    applied, quote_count = apply_quotes_bundle(workspace)
    if applied:
        log(f"Filed {quote_count} quotes from quotes-bundle.yaml into "
            f"user-manual-data/quotes/")
    records = build_pipeline(workspace, log)
    kept = _kept(records)
    prescreening = read_decisions(workspace.decisions_prescreening_csv)
    screening = read_decisions(workspace.decisions_screening_csv)
    keys = [record.normalised_key for record in kept]
    quotes = read_all_quotes(workspace, keys)
    quote_counts = {key: len(items) for key, items in quotes.items()}

    # Counts are grouped by display label, so two files sharing a label (say two
    # Scopus exports) are reported as one line in the identification box.
    per_file: dict[str, Counter] = {"databases": Counter(), "other": Counter()}
    label_order: dict[str, list[str]] = {}
    for record in records:
        label = workspace.source_label(record.source_file, record.source_group)
        per_file.setdefault(record.source_group, Counter())[label] += 1
        order = label_order.setdefault(record.source_group, [])
        if label not in order:
            order.append(label)


    def counted(group: str) -> list[tuple[str, int]]:
        counter = per_file.get(group, Counter())
        return [(label, counter[label]) for label in label_order.get(group, [])]

    sought = [record for record in kept
              if prescreening.get(record.normalised_key, {}).get("decision") == "INCLUDE"]
    prescreen_excluded = [record for record in kept
                          if prescreening.get(record.normalised_key, {}).get("decision") == "EXCLUDE"]
    prescreen_reasons = Counter(
        (prescreening.get(record.normalised_key, {}).get("exclusion_reason", "").strip()
         or "No reason recorded") for record in prescreen_excluded)

    not_retrieved = []
    screen_excluded = []
    included = []
    screen_reasons: Counter = Counter()
    for record in sought:
        row = screening.get(record.normalised_key, {})
        decision = row.get("decision", "")
        reason = row.get("exclusion_reason", "").strip()
        if decision == "EXCLUDE":
            if reason.lower() == NOT_RETRIEVED_REASON.lower():
                not_retrieved.append(record)
            else:
                screen_excluded.append(record)
                screen_reasons[reason or "No reason recorded"] += 1
        elif decision == "INCLUDE":
            included.append(record)

    classifications = Counter(
        (screening.get(record.normalised_key, {}).get("classification", "").strip().lower()
         or "") for record in included)
    unclassified = classifications.pop("", 0)

    stats = {
        "databases_label": workspace.databases_label,
        "other_label": workspace.other_label,
        "databases_files": counted("databases"),
        "other_files": counted("other"),
        "databases_total": sum(per_file["databases"].values()),
        "other_total": sum(per_file["other"].values()),
        "duplicates": len(records) - len(kept),
        "screened": len(kept),
        "prescreen_excluded": len(prescreen_excluded),
        "prescreen_reasons": sorted(prescreen_reasons.items(),
                                    key=lambda item: (-item[1], item[0])),
        "sought": len(sought),
        "not_retrieved": len(not_retrieved),
        "assessed": len(sought) - len(not_retrieved),
        "screen_excluded": len(screen_excluded),
        "screen_reasons": sorted(screen_reasons.items(),
                                 key=lambda item: (-item[1], item[0])),
        "included": len(included),
        "classifications": sorted(classifications.items(),
                                  key=lambda item: (-item[1], item[0])),
        "unclassified": unclassified,
    }

    fate_rows = []
    for record in records:
        fate, label = _fate_of(record, prescreening, screening, quote_counts)
        pre = prescreening.get(record.normalised_key, {})
        post = screening.get(record.normalised_key, {})
        pre_text = pre.get("decision", "")
        if pre.get("exclusion_reason"):
            pre_text = f"{pre_text}: {pre['exclusion_reason']}"
        post_text = post.get("decision", "")
        if post.get("exclusion_reason"):
            post_text = f"{post_text}: {post['exclusion_reason']}"
        fate_rows.append({
            "source_group": record.source_group,
            "source_file": workspace.source_label(record.source_file,
                                                  record.source_group),
            "source_filename": record.source_file,
            "original_key": record.original_key,
            "normalised_key": record.normalised_key,
            "record": citation_plain(record.entry),
            "prescreening": pre_text if record.status == "kept" else "",
            "screening": post_text if record.status == "kept" else "",
            "classification": post.get("classification", "") if fate == "included" else "",
            "quotes": quote_counts.get(record.normalised_key, 0) if fate == "included" else "",
            "fate": fate,
            "fate_label": label,
        })

    warnings = []
    pending = sum(1 for row in fate_rows if row["fate"] == "pending")
    if pending:
        warnings.append(f"{pending} records are still awaiting a decision, so the "
                        f"chart does not yet balance.")
    if unclassified:
        warnings.append(f"{unclassified} included studies have no empirical / "
                        f"conceptual / design classification.")
    no_reason = prescreen_reasons.get("No reason recorded", 0) \
        + screen_reasons.get("No reason recorded", 0)
    if no_reason:
        warnings.append(f"{no_reason} exclusions have no reason recorded and are "
                        f"grouped as 'No reason recorded'.")

    workspace.final_dir.mkdir(parents=True, exist_ok=True)
    (workspace.final_dir / "report.html").write_text(
        render_report(workspace.title, _timestamp(), stats, fate_rows, warnings),
        encoding="utf-8")

    corpus_dir = workspace.final_dir / "bibtex_files"
    _clear_directory(corpus_dir)
    for record in included:
        filename = f"{sanitise_filename(record.normalised_key)}.bib"
        (corpus_dir / filename).write_text(
            record.entry.to_bibtex(record.normalised_key), encoding="utf-8")
    combined = "\n".join(record.entry.to_bibtex(record.normalised_key)
                         for record in included)
    (workspace.final_dir / "final_corpus.bib").write_text(combined, encoding="utf-8")

    log("")
    log(f"Wrote report.html, final_corpus.bib and bibtex_files/ "
        f"({len(included)} records) to {workspace.final_dir.name}/")
    log(f"Identification {stats['databases_total'] + stats['other_total']} → "
        f"screened {stats['screened']} → sought {stats['sought']} → "
        f"assessed {stats['assessed']} → included {stats['included']}")
    for text in warnings:
        log(f"  · {text}")
    log("")
    log(f"Next: open {workspace.final_dir / 'report.html'}")
