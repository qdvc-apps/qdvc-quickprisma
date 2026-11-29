"""REFER (.refer.txt) reading.  Run with:  python3 -m unittest discover -s tests -v

Where each fixture comes from matters here (see the QDVC Cursed Knowledge entry
"Parser rules inferred from typical samples instead of the format's
definition"), so every one is labelled:

SPEC      copied from the groff refer(1) manual page (groff 1.24.1).
REPORT    the record shape from the Cursed Knowledge report, which came from a
          real export: %T before %0, records separated by blank lines.
INVENTED  written here to exercise one rule; the rule's source is named. These
          show the rule is implemented, not that real exports look like this.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quickprisma.bibtex import parse_string  # noqa: E402
from quickprisma.records import PipelineStop, collect_entries, input_files  # noqa: E402
from quickprisma.refer import (looks_like_refer, parse_refer,  # noqa: E402
                               to_bib_entry)
from quickprisma.workspace import open_workspace  # noqa: E402

# SPEC: the example database entry in the manual's EXAMPLES section.
MANUAL_EXAMPLE = """%A Daniel P.\\& Friedman
%A Matthias Felleisen
%C Cambridge, Massachusetts
%D 1996
%I The MIT Press
%T The Little Schemer, Fourth Edition
"""

# REPORT: the minimal example from the Cursed Knowledge report.
REPORT_SAMPLE = ("%T A title\n%0 Journal Article\n%A Doe, Jane\n\n"
                 "%T Another\n%0 Journal Article\n%A Roe, Rick\n")


def entries(text: str):
    return [to_bib_entry(record) for record in parse_refer(text).records]


class TestRecordStructure(unittest.TestCase):
    def test_the_manual_example(self):
        (entry,) = entries(MANUAL_EXAMPLE)
        self.assertEqual(entry.entry_type, "book")  # [spec] classify(): I -> book
        # [spec] "\&" is roff's zero-width character.
        self.assertEqual(entry.text("author"),
                         "Daniel P. Friedman and Matthias Felleisen")
        self.assertEqual(entry.title, "The Little Schemer, Fourth Edition")
        self.assertEqual(entry.year, "1996")
        self.assertEqual(entry.text("publisher"), "The MIT Press")
        self.assertEqual(entry.text("address"), "Cambridge, Massachusetts")

    def test_records_are_separated_by_blank_lines_not_by_percent_zero(self):
        # [spec] records are separated by blank lines; field order is free.
        records = parse_refer(REPORT_SAMPLE).records
        self.assertEqual(len(records), 2)
        self.assertEqual([record.first("T") for record in records], ["A title", "Another"])
        self.assertEqual([record.first("0") for record in records],
                         ["Journal Article", "Journal Article"])

    def test_percent_zero_inside_a_record_does_not_split_it(self):
        # INVENTED, [spec]: even a second %0 is a repeated field, not a new record.
        records = parse_refer("%0 Journal Article\n%T One\n%0 Book\n%A Doe, Jane\n").records
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].first("0"), "Book")

    def test_repeated_fields_replace_except_authors_and_editors(self):
        # INVENTED, [spec] "fields other than %A and %E replace previous occurrences".
        (record,) = parse_refer("%T First\n%A One\n%E Ed One\n%T Second\n%A Two\n"
                                "%E Ed Two\n").records
        self.assertEqual(record.fields["T"], ["Second"])
        self.assertEqual(record.fields["A"], ["One", "Two"])
        self.assertEqual(record.fields["E"], ["Ed One", "Ed Two"])

    def test_empty_fields_are_ignored_and_erase_nothing(self):
        # INVENTED, [spec] "If a field's contents are empty, the field is ignored."
        (record,) = parse_refer("%T Kept\n%T\n%V \n%D 2020\n").records
        self.assertEqual(record.fields, {"T": ["Kept"], "D": ["2020"]})

    def test_lines_without_percent_continue_the_previous_field(self):
        # INVENTED, [spec from groff's reader, ref.cpp]: continuation lines are
        # joined with a space; trailing white space is stripped.
        (record,) = parse_refer("%T A long title\n  that wraps   \n%X An abstract\n"
                                "over two lines.\n%A Doe, Jane\n").records
        self.assertEqual(record.first("T"), "A long title that wraps")
        self.assertEqual(record.first("X"), "An abstract over two lines.")
        self.assertEqual(record.first("A"), "Doe, Jane")

    def test_several_blank_lines_and_whitespace_only_lines_separate_records(self):
        # INVENTED, [spec] "one or more blank lines"; [tolerance] spaces count as blank.
        self.assertEqual(len(parse_refer("%T One\n\n\n \t\n%T Two\n").records), 2)

    def test_the_space_after_the_tag_is_optional_and_any_tag_character_works(self):
        # INVENTED, [spec from groff's reader]: one space is skipped if present.
        (record,) = parse_refer("%TNo space\n%@ 1234-5678\n").records
        self.assertEqual(record.first("T"), "No space")
        self.assertEqual(record.first("@"), "1234-5678")

    def test_windows_line_endings_and_a_byte_order_mark(self):
        # INVENTED, [tolerance]: line endings are not part of the format.
        text = "\ufeff%T One\r\n%A Doe, Jane\r\n\r\n%T Two\r\n"
        self.assertTrue(looks_like_refer(text.lstrip("\ufeff"))[0])
        self.assertEqual(len(parse_refer(text.lstrip("\ufeff")).records), 2)

    def test_text_between_records_is_skipped_and_reported(self):
        # INVENTED, [tolerance]: text before a record's first field means nothing.
        parsed = parse_refer("%T One\n\nstray text\n%T Two\n")
        self.assertEqual([record.first("T") for record in parsed.records], ["One", "Two"])
        self.assertEqual(parsed.ignored_lines, [(3, "stray text")])


class TestDetection(unittest.TestCase):
    def test_refer_text_is_recognised(self):
        self.assertTrue(looks_like_refer(MANUAL_EXAMPLE)[0])
        self.assertTrue(looks_like_refer("\n\n" + REPORT_SAMPLE)[0])

    def test_an_empty_export_is_a_valid_database(self):
        self.assertTrue(looks_like_refer("")[0])
        self.assertEqual(parse_refer("\n\n").records, [])

    def test_other_text_is_not(self):
        for text in ("@article{key,\n  title = {T}\n}\n",
                     "TY  - JOUR\nTI  - A RIS record\nER  - \n",
                     "Exported from somewhere\n%T Title\n",
                     "% just a comment\n%T Title\n"):
            ok, reason = looks_like_refer(text)
            self.assertFalse(ok, text)
            self.assertIn("line 1", reason)


class TestConversion(unittest.TestCase):
    def test_types_follow_grofs_classification_without_percent_zero(self):
        # INVENTED, [spec] classify(): J, then B, then G or R, then I.
        cases = {"%T x\n%J Journal\n%B Book\n": "article",
                 "%T x\n%B Book\n%I Pub\n": "incollection",
                 "%T x\n%R TR-7\n%I Pub\n": "techreport",
                 "%T x\n%I Pub\n": "book",
                 "%T x\n": "misc"}
        for text, expected in cases.items():
            self.assertEqual(entries(text)[0].entry_type, expected, text)

    def test_endnote_reference_types(self):
        # INVENTED, [dialect] EndNote's %0 names.
        self.assertEqual(entries("%0 Conference Proceedings\n%T x\n%J J\n")[0].entry_type,
                         "inproceedings")
        self.assertEqual(entries("%0 Book Section\n%T x\n")[0].entry_type, "incollection")
        # An unknown %0 falls back to the spec's classification.
        self.assertEqual(entries("%0 Podcast\n%T x\n%J J\n")[0].entry_type, "article")

    def test_names(self):
        from quickprisma.names import surname_of, split_authors
        (entry,) = entries("%A Martin Luther King, Jr.\n%A Jan van der Meer, III\n"
                           "%A Doe, Jane\n%A Jane Roe\n%A Food and Agriculture Organization\n"
                           "%T x\n")
        names = split_authors(entry.get("author"))
        self.assertEqual(len(names), 5)
        # [spec] the suffix is separated from the surname by a comma.
        self.assertEqual([surname_of(name) for name in names],
                         ["King", "van der Meer", "Doe", "Roe",
                          "Food and Agriculture Organization"])
        self.assertIn("King, Jr., Martin Luther", entry.get("author"))

    def test_editors_given_as_authors(self):
        # INVENTED, [spec] editors in %A fields with ", (eds.)" on the last.
        (entry,) = entries("%A Ann Smith\n%A Bob Jones, (eds.)\n%T x\n%I Pub\n")
        self.assertEqual(entry.get("author"), "")
        self.assertEqual(entry.text("editor"), "Ann Smith and Bob Jones")

    def test_institutional_author(self):
        # INVENTED, [spec] %Q when there are no %A fields.
        (entry,) = entries("%Q World Health Organization\n%T x\n")
        self.assertEqual(entry.get("author"), "{World Health Organization}")
        (entry,) = entries("%Q Ignored Org\n%A Jane Roe\n%T x\n")
        self.assertEqual(entry.text("author"), "Jane Roe")

    def test_identifiers_are_classified_by_syntax(self):
        # INVENTED: [spec] %R is a report number and %G an identifier;
        # [dialect] EndNote writes the DOI in %R and an ISSN or ISBN in %@.
        (report,) = entries("%T x\n%R TR-2021-07\n%I Lab\n")
        self.assertEqual(report.doi, "")
        self.assertEqual(report.get("number"), "TR-2021-07")
        self.assertEqual(report.get("institution"), "Lab")
        (endnote,) = entries("%0 Journal Article\n%T x\n%R 10.1000/xyz_123\n"
                             "%@ 0276-7783\n%U https://example.org/a\n")
        self.assertEqual(endnote.doi, "10.1000/xyz_123")
        self.assertEqual(endnote.get("doi"), "10.1000/xyz_123")  # verbatim
        self.assertEqual(endnote.get("issn"), "0276-7783")
        self.assertEqual(endnote.get("url"), "https://example.org/a")
        (groff,) = entries("%T x\n%G https://doi.org/10.1000/ABC\n")
        self.assertEqual(groff.doi, "10.1000/ABC")
        (isbn,) = entries("%T x\n%G 978-0-262-56099-3\n")
        self.assertEqual(isbn.get("isbn"), "978-0-262-56099-3")

    def test_dates(self):
        # INVENTED, [spec] %D: full year, optional month name.
        (entry,) = entries("%T x\n%D March 2021\n")
        self.assertEqual((entry.year, entry.get("month")), ("2021", "mar"))
        (entry,) = entries("%T x\n%D in press\n")
        self.assertEqual(entry.get("year"), "in press")
        (entry,) = entries("%T x\n%8 2019/05/01\n")  # [dialect] EndNote %8
        self.assertEqual(entry.year, "2019")

    def test_special_characters_survive_and_the_bibtex_stays_valid(self):
        # INVENTED: braces are not special in REFER, so a lone one must not
        # unbalance the written .bib file.
        text = ("%T Sets {a, b and 50% of C# users_x & more\n%A O'Brien, Seán\n"
                "%X Uses a\\b path.\n%J J\n%D 2020\n")
        (entry,) = entries(text)
        self.assertEqual(entry.title, "Sets a, b and 50% of C# users_x & more")
        written = entry.to_bibtex("Key2020")
        (reparsed,) = parse_string(written)
        self.assertEqual(reparsed.fields, entry.fields)
        self.assertEqual(written.count("{"), written.count("}"))


class TestPipeline(unittest.TestCase):
    def workspace(self, tmp):
        workspace = open_workspace(Path(tmp) / "ws")
        workspace.abbreviations_csv.write_text(
            "abbreviation,full_name\nMISQ,mis quarterly\n", encoding="utf-8")
        return workspace

    def test_refer_files_are_found_beside_bib_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = self.workspace(tmp)
            (workspace.databases_dir / "scopus.bib").write_text("", encoding="utf-8")
            (workspace.databases_dir / "engine.refer.txt").write_text("", encoding="utf-8")
            (workspace.databases_dir / "Other.REFER.TXT").write_text("", encoding="utf-8")
            (workspace.other_dir / "notes.txt").write_text("not input", encoding="utf-8")
            names = [path.name for path, _ in input_files(workspace)]
            self.assertEqual(names, ["Other.REFER.TXT", "engine.refer.txt", "scopus.bib"])

    def test_a_refer_file_that_is_not_refer_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = self.workspace(tmp)
            (workspace.databases_dir / "engine.refer.txt").write_text(
                "TY  - JOUR\nTI  - A RIS record\nER  - \n", encoding="utf-8")
            with self.assertRaises(PipelineStop) as stop:
                collect_entries(workspace)
            self.assertIn("engine.refer.txt", stop.exception.headline)
            self.assertTrue(any("line 1" in line for line in stop.exception.detail_lines))

    def test_ingest_end_to_end_with_a_duplicate_across_formats(self):
        from quickprisma.actions import action_ingest, action_retrieval
        with tempfile.TemporaryDirectory() as tmp:
            workspace = self.workspace(tmp)
            (workspace.databases_dir / "scopus.bib").write_text(
                "@article{s1,\n  author = {Smith, Anna},\n  title = {Shared paper},\n"
                "  journal = {MIS Quarterly},\n  year = {2021},\n  doi = {10.1000/shared}\n}\n",
                encoding="utf-8")
            # REPORT shape (%T before %0), with values written for this test.
            (workspace.databases_dir / "engine.refer.txt").write_text(
                "%T Shared paper\n%0 Journal Article\n%A Smith, Anna\n%J MIS Quarterly\n"
                "%D 2021\n%R 10.1000/SHARED\n%X The abstract.\n\n"
                "%T Only in REFER\n%0 Journal Article\n%A Jane Roe\n%A John Doe\n"
                "%J MIS Quarterly\n%D 2022\n", encoding="utf-8")
            lines: list[str] = []
            action_ingest(workspace, lines.append)
            self.assertTrue(any("engine.refer.txt: read as REFER, 2 records" in line
                                for line in lines), lines)
            import csv
            with open(workspace.prescreening_dir / "LOG_ingest.csv",
                      encoding="utf-8-sig") as handle:
                fates = {(row["source_file"], row["original_key"]): row
                         for row in csv.DictReader(handle)}
            # The DOI match works across formats (and case), and the REFER copy
            # wins because it has the abstract.
            kept = fates[("engine.refer.txt", "record 1 (line 1)")]
            self.assertEqual(kept["status"], "kept")
            self.assertIn("abstract", kept["kept_because"])
            dropped = fates[("scopus.bib", "s1")]
            self.assertEqual(dropped["status"], "dropped as duplicate")
            self.assertEqual(dropped["duplicate_of_original_key"],
                             "engine.refer.txt :: record 1 (line 1)")
            page = (workspace.prescreening_dir / "ui-prescreening.html").read_text(
                encoding="utf-8")
            self.assertIn("RoeDoe2022_MISQ", page)
            self.assertIn("Smith2021_MISQ", page)
            # Records go on to retrieval as ordinary .bib files.
            workspace.decisions_prescreening_csv.write_text(
                "bibtex_key,decision,exclusion_reason\nSmith2021_MISQ,INCLUDE,\n"
                "RoeDoe2022_MISQ,INCLUDE,\n", encoding="utf-8")
            action_retrieval(workspace, lambda _line: None)
            written = (workspace.retrieval_dir / "RoeDoe2022_MISQ.bib").read_text(
                encoding="utf-8")
            (entry,) = parse_string(written)
            self.assertEqual(entry.title, "Only in REFER")
            self.assertEqual(entry.text("author"), "Jane Roe and John Doe")


if __name__ == "__main__":
    unittest.main()
