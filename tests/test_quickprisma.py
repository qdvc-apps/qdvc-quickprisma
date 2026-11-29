"""Run with:  python3 -m unittest discover -s tests -v"""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quickprisma.abbrev import AbbreviationTable, normalise_venue
from quickprisma.apa import citation_plain
from quickprisma.bibtex import parse_string
from quickprisma.decisions import read_decisions, read_quotes, write_quotes
from quickprisma.names import author_stem, build_key, surname_of, surname_to_camel
from quickprisma.records import PipelineStop, assign_keys, deduplicate
from quickprisma.workspace import (WorkspaceError, _mini_yaml_load,
                                   legacy_launcher_configs, open_workspace)

ABBREVIATIONS = """abbreviation,full_name
EJIS,european journal of information systems
MISQ,mis quarterly
MISQ,management information systems quarterly
ICIS,international conference on information systems
ICIS,Icis proceedings
"""


def make_workspace(tmp: Path, bib_by_group: dict[str, dict[str, str]],
                   abbreviations: str = ABBREVIATIONS):
    workspace = open_workspace(tmp / "ws")
    workspace.abbreviations_csv.write_text(abbreviations, encoding="utf-8")
    for group, files in bib_by_group.items():
        folder = workspace.databases_dir if group == "databases" else workspace.other_dir
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
    return workspace


def entry(key: str, author: str, title: str, year: str, venue_field: str = "journal",
          venue: str = "", doi: str = "") -> str:
    doi_line = f"  doi = {{{doi}}},\n" if doi else ""
    venue_line = f"  {venue_field} = {{{venue}}},\n" if venue else ""
    return (f"@article{{{key},\n  author = {{{author}}},\n  title = {{{title}}},\n"
            f"{venue_line}  year = {{{year}}},\n{doi_line}}}\n")


class TestNames(unittest.TestCase):
    def test_surname_camel_cases(self):
        cases = {
            "Smith, John": "Smith",
            "Burton-Jones, Andrew": "BurtonJones",
            "O'Brien, Se{\\'a}n": "OBrien",
            "Gr{\\\"o}nlund, {\\AA}ke": "Groenlund",
            "S{\\o}ndergaard, Mette": "Soendergaard",
            "{\\\"O}sterle, Hubert": "Oesterle",
            "M{\\\"u}ller, Katharina": "Mueller",
            "Wei{\\ss}, Hans": "Weiss",
            "van der Meer, Pieter": "VanDerMeer",
            "Pieter van der Meer": "VanDerMeer",
            "Wanda J. Orlikowski": "Orlikowski",
            "MCDONALD, Ian": "Mcdonald",
            "{World Health Organization}": "WorldHealthOrganization",
        }
        for author, expected in cases.items():
            with self.subTest(author=author):
                self.assertEqual(surname_to_camel(surname_of(author)), expected)

    def test_author_stem_counts(self):
        one = "Smith, Anne"
        two = "Jones, Bob and Smith, Anne"
        three = "Wang, Lei and Smith, Jane and Zhang, Wei"
        four = three + " and Lee, Min-Ho"
        self.assertEqual(author_stem(one), "Smith")
        self.assertEqual(author_stem(two), "JonesSmith")
        self.assertEqual(author_stem(three), "WangSmithZhang")
        self.assertEqual(author_stem(four), "WangEtAl")

    def test_build_key_matches_the_brief(self):
        self.assertEqual(build_key("Surname, A.", "2021", "EJIS"), "Surname2021_EJIS")
        self.assertEqual(build_key("Jones, A. and Smith, B.", "2022", "MISQ"),
                         "JonesSmith2022_MISQ")
        self.assertEqual(build_key("Wang, L. and Smith, J. and Zhang, W.", "2023"),
                         "WangSmithZhang2023")
        self.assertEqual(build_key("Wang, L. and Smith, J. and Zhang, W. and Lee, M.",
                                   "2024"), "WangEtAl2024")

    def test_editors_stand_in_for_absent_authors(self):
        self.assertEqual(author_stem("", "Klein, Heinz"), "Klein")


class TestBibtex(unittest.TestCase):
    def test_parses_quotes_concatenation_and_strings(self):
        text = """@string{misq = "MIS Quarterly"}
@comment{ignored}
@article{a1,
  author = "Smith, Anne",
  title = {A {Nested} Title},
  journal = misq,
  year = 2020,
  pages = {1--10}
}"""
        entries = parse_string(text, source_file="x.bib")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].key, "a1")
        self.assertEqual(entries[0].get("journal"), "MIS Quarterly")
        self.assertEqual(entries[0].title, "A Nested Title")

    def test_doi_is_stripped_of_url_wrappers(self):
        text = entry("a", "Smith, A", "T", "2020", doi="https://doi.org/10.1/xyz")
        self.assertEqual(parse_string(text)[0].doi, "10.1/xyz")

    def test_year_falls_back_to_date(self):
        text = "@article{a, author={Smith, A}, title={T}, date={2019-04-02}}"
        self.assertEqual(parse_string(text)[0].year, "2019")

    def test_scopus_keys_containing_spaces_are_read_whole(self):
        text = ("@ARTICLE{de Zeeuw2026,\n  author = {de Zeeuw, Anneke},\n"
                "  title = {Platform Labour},\n  journal = {MIS Quarterly},\n"
                "  year = {2026},\n  doi = {10.1/dz}\n}")
        parsed = parse_string(text)[0]
        self.assertEqual(parsed.key, "de Zeeuw2026")
        self.assertEqual(parsed.title, "Platform Labour")
        self.assertEqual(parsed.doi, "10.1/dz")
        self.assertEqual(len(parsed.fields), 5)

    def test_web_of_science_keys_with_colons_and_padding_are_read_whole(self):
        text = ("@article{ WOS:001123234500012,\n  Author = {Gronlund, Ake},\n"
                "  Title = {Nordic Government},\n"
                "  Journal = {EUROPEAN JOURNAL OF INFORMATION SYSTEMS},\n"
                "  Year = {2019},\n  DOI = {10.1/wos},\n"
                "  Unique-ID = {{WOS:001123234500012}}\n}")
        parsed = parse_string(text)[0]
        self.assertEqual(parsed.key, "WOS:001123234500012")
        self.assertEqual(parsed.year, "2019")
        self.assertEqual(parsed.title, "Nordic Government")
        self.assertEqual(len(parsed.fields), 6)

    def test_awkward_keys_still_normalise_and_deduplicate(self):
        scopus = ("@ARTICLE{de Zeeuw2026,\n  author = {de Zeeuw, Anneke},\n"
                  "  title = {Platform Labour},\n  journal = {MIS Quarterly},\n"
                  "  year = {2026},\n  doi = {10.1/dz},\n"
                  "  abstract = {An abstract.}\n}")
        wos = ("@article{ WOS:001123234500012,\n  Author = {de Zeeuw, A.},\n"
               "  Title = {PLATFORM LABOUR},\n  Journal = {MIS QUARTERLY},\n"
               "  Year = {2026},\n  DOI = {10.1/DZ}\n}")
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp),
                                       {"databases": {"scopus.bib": scopus,
                                                      "wos.bib": wos}})
            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, AbbreviationTable.load(workspace.abbreviations_csv),
                        workspace)
            kept = [record for record in records if record.status == "kept"]
            self.assertEqual(len(kept), 1)
            self.assertEqual(kept[0].original_key, "de Zeeuw2026")
            self.assertEqual(kept[0].normalised_key, "DeZeeuw2026_MISQ")

    def test_a_missing_comma_after_the_key_still_yields_fields(self):
        parsed = parse_string("@article{malformed key\n author = {X, Y},\n"
                              " title = {T}\n}")[0]
        self.assertEqual(parsed.key, "malformed")
        self.assertEqual(parsed.title, "T")

    def test_roundtrip_to_bibtex_uses_the_new_key(self):
        parsed = parse_string(entry("old", "Smith, A", "T", "2020"))[0]
        self.assertIn("@article{Smith2020_X,", parsed.to_bibtex("Smith2020_X"))


class TestAbbreviations(unittest.TestCase):
    def test_matching_is_case_and_punctuation_insensitive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "abbreviations.csv"
            path.write_text(ABBREVIATIONS, encoding="utf-8")
            table = AbbreviationTable.load(path)
            for venue, expected in (("MIS Quarterly", "MISQ"),
                                    ("mis quarterly", "MISQ"),
                                    ("Management Information Systems Quarterly", "MISQ"),
                                    ("ICIS Proceedings", "ICIS"),
                                    ("Icis proceedings", "ICIS")):
                parsed = parse_string(entry("k", "Smith, A", "T", "2020",
                                            venue=venue))[0]
                self.assertEqual(table.match(parsed)[0], expected, venue)

    def test_booktitle_is_considered(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.csv"
            path.write_text(ABBREVIATIONS, encoding="utf-8")
            table = AbbreviationTable.load(path)
            parsed = parse_string(entry(
                "k", "Smith, A", "T", "2020", venue_field="booktitle",
                venue="International Conference on Information Systems"))[0]
            self.assertEqual(table.match(parsed)[0], "ICIS")

    def test_unknown_venue_yields_no_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.csv"
            path.write_text(ABBREVIATIONS, encoding="utf-8")
            table = AbbreviationTable.load(path)
            parsed = parse_string(entry("k", "Smith, A", "T", "2020",
                                        venue="Journal of Odd Things"))[0]
            self.assertIsNone(table.match(parsed)[0])

    def test_normalise_venue(self):
        self.assertEqual(normalise_venue("MIS Quarterly,"), "mis quarterly")


class TestDeduplication(unittest.TestCase):
    def test_a_shared_doi_is_the_only_thing_that_merges_records(self):
        entries = parse_string(entry("a", "Smith, A", "A Title", "2020", doi="10.1/x"))
        entries += parse_string(entry("b", "Smith, A", "A title, reformatted", "2020",
                                     doi="10.1/X"))
        records = deduplicate(entries)
        self.assertEqual([record.status for record in records], ["kept", "duplicate"])
        self.assertEqual(records[1].match_basis, "doi")
        self.assertEqual(records[1].duplicate_of, records[0].record_id)

    def test_matching_titles_without_dois_are_kept_apart(self):
        entries = parse_string(entry("a", "Smith, A", "The Same Paper", "2020"))
        entries += parse_string(entry("b", "Smith, A", "the same paper!", "2020"))
        entries += parse_string(entry("c", "Smith, A", "The Same Paper", "2020",
                                     doi="10.1/x"))
        records = deduplicate(entries)
        self.assertTrue(all(record.status == "kept" for record in records))

    def test_dois_without_entries_get_distinct_record_ids(self):
        text = (entry("a", "Smith, A", "The Same Paper", "2020")
                + entry("b", "Smith, A", "The Same Paper", "2020"))
        records = deduplicate(parse_string(text))
        self.assertEqual(len({record.record_id for record in records}), 2)

    def test_the_record_with_an_abstract_wins_even_when_it_comes_second(self):
        lean = ("@article{lean, author={Smith, A}, title={T}, year={2020}, "
                "journal={MIS Quarterly}, volume={1}, pages={1--9}, doi={10.1/x}}\n")
        rich = ("@article{rich, author={Smith, A}, title={T}, year={2020}, "
                "doi={10.1/x}, abstract={The abstract.}}\n")
        records = deduplicate(parse_string(lean + rich))
        winner = [record for record in records if record.status == "kept"][0]
        self.assertEqual(winner.original_key, "rich")
        self.assertIn("abstract", winner.selection_basis)
        self.assertEqual(records[0].duplicate_of, winner.record_id)
        self.assertEqual(winner.duplicate_group_size, 2)

    def test_field_count_breaks_the_tie_when_no_one_has_an_abstract(self):
        thin = "@article{thin, author={Smith, A}, title={T}, doi={10.1/x}}\n"
        fat = ("@article{fat, author={Smith, A}, title={T}, year={2020}, "
               "journal={MIS Quarterly}, volume={1}, number={2}, pages={1--9}, "
               "doi={10.1/x}}\n")
        records = deduplicate(parse_string(thin + fat))
        winner = [record for record in records if record.status == "kept"][0]
        self.assertEqual(winner.original_key, "fat")
        self.assertIn("most fields", winner.selection_basis)

    def test_field_count_breaks_the_tie_when_several_have_abstracts(self):
        one = ("@article{one, author={Smith, A}, title={T}, doi={10.1/x}, "
               "abstract={A.}}\n")
        two = ("@article{two, author={Smith, A}, title={T}, year={2020}, "
               "journal={MIS Quarterly}, doi={10.1/x}, abstract={A.}}\n")
        records = deduplicate(parse_string(one + two))
        winner = [record for record in records if record.status == "kept"][0]
        self.assertEqual(winner.original_key, "two")
        self.assertIn("most fields with an abstract", winner.selection_basis)

    def test_first_occurrence_settles_an_exact_tie(self):
        text = (entry("first", "Smith, A", "T", "2020", doi="10.1/x")
                + entry("second", "Smith, A", "T", "2020", doi="10.1/x"))
        records = deduplicate(parse_string(text))
        winner = [record for record in records if record.status == "kept"][0]
        self.assertEqual(winner.original_key, "first")
        self.assertIn("first occurrence", winner.selection_basis)

    def test_deduplication_precedes_key_normalisation(self):
        """The loser of a duplicate group never gets a normalised key at all."""
        with tempfile.TemporaryDirectory() as tmp:
            lean = ("@article{lean, author={Smith, Anne}, title={T}, year={2021}, "
                    "journal={European Journal of Information Systems}, doi={10.1/x}}\n")
            rich = ("@article{rich, author={Smith, Anne}, title={T}, year={2021}, "
                    "journal={European Journal of Information Systems}, doi={10.1/x}, "
                    "abstract={The abstract.}}\n")
            workspace = make_workspace(Path(tmp), {"databases": {"a.bib": lean + rich}})
            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, AbbreviationTable.load(workspace.abbreviations_csv),
                        workspace)
            self.assertEqual([record.normalised_key for record in records],
                             ["", "Smith2021_EJIS"])
            self.assertFalse(workspace.disambiguations_csv.exists())


class TestKeyAssignment(unittest.TestCase):
    def build(self, tmp: Path, bib: str):
        workspace = make_workspace(tmp, {"databases": {"a.bib": bib}})
        records = deduplicate(list(_collect(workspace)))
        table = AbbreviationTable.load(workspace.abbreviations_csv)
        return workspace, records, table

    def test_keys_are_assigned_when_unique(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = (entry("a", "Smith, Anne", "One", "2021", venue="European Journal of Information Systems", doi="10.1/a")
                   + entry("b", "Jones, B and Smith, A", "Two", "2022", venue="MIS Quarterly", doi="10.1/b"))
            workspace, records, table = self.build(Path(tmp), bib)
            assign_keys(records, table, workspace)
            self.assertEqual([r.normalised_key for r in records],
                             ["Smith2021_EJIS", "JonesSmith2022_MISQ"])

    def test_a_missing_abbreviation_does_not_block_disambiguation(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = (entry("a", "Smith, Anne", "One", "2027", venue="Journal of Odd Things", doi="10.1/a")
                   + entry("b", "Smith, Brian", "Two", "2027", venue="Review of Curious Matters", doi="10.1/b"))
            workspace, records, table = self.build(Path(tmp), bib)
            with self.assertRaises(PipelineStop) as caught:
                assign_keys(records, table, workspace)
            # Sent to disambiguations.csv, not turned away at abbreviations.csv.
            self.assertEqual(caught.exception.file_to_edit,
                             workspace.disambiguations_csv)
            with workspace.disambiguations_csv.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([row["chosen_key"] for row in rows],
                             ["Smith2027_a", "Smith2027_b"])
            self.assertEqual([row["venue"] for row in rows],
                             ["Journal of Odd Things", "Review of Curious Matters"])
            detail = "\n".join(caught.exception.detail_lines)
            self.assertIn("no abbreviation", detail)
            self.assertIn("abbreviations.csv", detail)   # offered, not required

            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, table, workspace)
            self.assertEqual([r.normalised_key for r in records],
                             ["Smith2027_a", "Smith2027_b"])

    def test_a_mixed_collision_is_also_disambiguated(self):
        """One record with an abbreviation, one without, sharing a key."""
        with tempfile.TemporaryDirectory() as tmp:
            bib = (entry("a", "Smith, Anne", "One", "2027", doi="10.1/a")
                   + entry("b", "Smith, Brian", "Two", "2027",
                           venue="Journal of Odd Things", doi="10.1/b"))
            workspace, records, table = self.build(Path(tmp), bib)
            with self.assertRaises(PipelineStop) as caught:
                assign_keys(records, table, workspace)
            self.assertEqual(caught.exception.file_to_edit,
                             workspace.disambiguations_csv)
            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, table, workspace)
            self.assertEqual([r.normalised_key for r in records],
                             ["Smith2027_a", "Smith2027_b"])

    def test_collision_with_abbreviations_prefills_disambiguations(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = (entry("a", "Jones, Carol", "Three", "2026", venue="European Journal of Information Systems", doi="10.1/c")
                   + entry("b", "Jones, Dave", "Four", "2026", venue="European Journal of Information Systems", doi="10.1/d"))
            workspace, records, table = self.build(Path(tmp), bib)
            with self.assertRaises(PipelineStop) as caught:
                assign_keys(records, table, workspace)
            self.assertEqual(caught.exception.file_to_edit,
                             workspace.disambiguations_csv)
            with workspace.disambiguations_csv.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([row["chosen_key"] for row in rows],
                             ["Jones2026_EJIS_a", "Jones2026_EJIS_b"])
            self.assertTrue(all(row["record_id"] and row["title"] for row in rows))

            # Re-running with the prefilled a/b suffixes resolves the collision.
            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, table, workspace)
            self.assertEqual([r.normalised_key for r in records],
                             ["Jones2026_EJIS_a", "Jones2026_EJIS_b"])
            self.assertTrue(all(r.key_source == "disambiguations.csv" for r in records))

    def test_user_chosen_keys_are_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = (entry("a", "Jones, Carol", "Three", "2026", venue="European Journal of Information Systems", doi="10.1/c")
                   + entry("b", "Jones, Dave", "Four", "2026", venue="European Journal of Information Systems", doi="10.1/d"))
            workspace, records, table = self.build(Path(tmp), bib)
            with self.assertRaises(PipelineStop):
                assign_keys(records, table, workspace)
            text = workspace.disambiguations_csv.read_text().replace(
                "Jones2026_EJIS_b,Jones2026_EJIS_b", "Jones2026_EJIS_b,Jones2026_Dave")
            workspace.disambiguations_csv.write_text(text)
            records = deduplicate(list(_collect(workspace)))
            assign_keys(records, table, workspace)
            self.assertIn("Jones2026_Dave", [r.normalised_key for r in records])


class TestApa(unittest.TestCase):
    def test_journal_article_reads_as_apa7_with_a_plain_doi(self):
        text = """@article{h,
  author = {Hirschheim, Rudy and Klein, Heinz K.},
  title = {Realizing Emancipatory Principles},
  journal = {MIS Quarterly}, year = {1994}, volume = {18}, number = {1},
  pages = {83--109}, doi = {10.2307/249611}}"""
        rendered = citation_plain(parse_string(text)[0])
        self.assertEqual(
            rendered,
            "Hirschheim, R., & Klein, H. K. (1994). Realizing Emancipatory "
            "Principles. MIS Quarterly, 18(1), 83–109. doi:`10.2307/249611`")

    def test_hyphenated_given_names_keep_both_initials(self):
        text = entry("k", "Lee, Min-Ho", "A Study", "2024")
        self.assertIn("Lee, M.-H. (2024)", citation_plain(parse_string(text)[0]))

    def test_missing_year_becomes_nd(self):
        text = "@article{k, author={Smith, A}, title={T}}"
        self.assertIn("(n.d.)", citation_plain(parse_string(text)[0]))


class TestDecisionsAndQuotes(unittest.TestCase):
    def test_decisions_csv_is_read_case_insensitively(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.csv"
            path.write_text("bibtex_key,decision,exclusion_reason\n"
                            "A2020_EJIS,include,\n"
                            "B2021_MISQ,EXCLUDE,Not peer-reviewed\n"
                            "C2022,,\n", encoding="utf-8")
            decisions = read_decisions(path)
            self.assertEqual(decisions["A2020_EJIS"]["decision"], "INCLUDE")
            self.assertEqual(decisions["B2021_MISQ"]["exclusion_reason"],
                             "Not peer-reviewed")
            self.assertEqual(decisions["C2022"]["decision"], "")

    def test_quotes_survive_a_write_and_read_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp), {})
            quotes = [{"pages": "12-13", "text": "Line one\nLine two"},
                      {"pages": "99", "text": 'A "quoted" phrase: with punctuation'}]
            write_quotes(workspace, "Smith2021_EJIS", quotes)
            self.assertEqual(read_quotes(workspace, "Smith2021_EJIS"), quotes)


    def test_the_fallback_reader_handles_both_quote_formats(self):
        # Without PyYAML, per-paper quote files used to read back as empty
        # because the fallback only understood the bundle's indentation.
        from quickprisma.decisions import _mini_quote_parse
        bundle = ("# quickprisma quotes bundle\nrecords:\n"
                  "  Smith2021_EJIS:\n"
                  "    - pages: \"12-13\"\n      text: |\n"
                  "        # not a comment\n\n          indented\n"
                  "  Wang2023:\n"
                  "    - pages: \"\"\n      text: |\n        records:\n")
        self.assertEqual(_mini_quote_parse(bundle), {"records": {
            "Smith2021_EJIS": [{"pages": "12-13",
                                "text": "# not a comment\n\n  indented"}],
            "Wang2023": [{"pages": "", "text": "records:"}]}})
        single = ("bibtex_key: K\nquotes:\n  - pages: \"9\"\n    text: |\n"
                  "      Line one\n      Line two\n")
        self.assertEqual(_mini_quote_parse(single), {
            "bibtex_key": "K",
            "quotes": [{"pages": "9", "text": "Line one\nLine two"}]})

class TestWorkspaceConfig(unittest.TestCase):
    def test_the_workspace_config_is_created_on_first_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp), {})
            self.assertTrue(workspace.workspace_config_path.exists())
            self.assertEqual(workspace.workspace_config_path,
                             workspace.manual_dir / "config.yml")
            self.assertIn("sources:", workspace.workspace_config_path.read_text())

    def test_settings_come_from_the_workspace_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp), {})
            self.assertEqual(workspace.title, "Literature review")
            workspace.workspace_config_path.write_text(
                "review:\n  title: From the workspace\n  other_label: Grey literature\n")
            workspace = open_workspace(workspace.root)
            self.assertEqual(workspace.title, "From the workspace")
            self.assertEqual(workspace.other_label, "Grey literature")
            # Keys the workspace file omits keep their defaults.
            self.assertEqual(workspace.databases_label, "Databases")

    def test_an_old_launcher_file_beside_the_workspace_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config.yml").write_text(
                "workspace: ./ws\nreview:\n  title: From the old launcher\n")
            workspace = open_workspace(Path(tmp) / "ws")
            self.assertEqual(workspace.title, "Literature review")
            self.assertEqual(legacy_launcher_configs(Path(tmp), Path(tmp)),
                             [(Path(tmp) / "config.yml").resolve()])
            # The workspace's own config.yml has no `workspace:` key, so it is
            # never mistaken for a leftover launcher file.
            self.assertEqual(legacy_launcher_configs(workspace.manual_dir), [])

    def test_a_new_folder_becomes_a_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = open_workspace(Path(tmp) / "new" / "review")
            self.assertTrue(workspace.databases_dir.is_dir())
            self.assertTrue(workspace.workspace_config_path.is_file())
            self.assertTrue(workspace.scaffolded)
            # Opening it again creates nothing new.
            self.assertEqual(open_workspace(workspace.root).scaffolded, [])

    def test_a_relative_path_resolves_against_the_current_folder(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            previous = os.getcwd()
            os.chdir(tmp)
            try:
                workspace = open_workspace(Path("ws"))
            finally:
                os.chdir(previous)
            self.assertEqual(workspace.root, (Path(tmp) / "ws").resolve())

    def test_an_unrelated_folder_is_not_scaffolded(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "notes.txt").write_text("not a workspace")
            with self.assertRaises(WorkspaceError):
                open_workspace(Path(tmp))
            self.assertFalse((Path(tmp) / "user-manual-data").exists())
            with self.assertRaises(WorkspaceError):
                open_workspace(Path(tmp) / "notes.txt")

    def test_a_partial_workspace_is_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "user-manual-data").mkdir()
            (Path(tmp) / "README.md").write_text("my review")
            workspace = open_workspace(Path(tmp))
            self.assertTrue(workspace.retrieval_dir.is_dir())

    def test_the_fallback_yaml_parser_nests_source_labels(self):
        # Without PyYAML, labels used to land beside `labels` instead of in it.
        parsed = _mini_yaml_load("review:\n  title: C# in IS research\n"
                                 "sources:\n  labels:\n"
                                 "    scopus.bib: Scopus  # a comment\n"
                                 "    databases/ebsco.bib: EBSCO\n")
        self.assertEqual(parsed, {
            "review": {"title": "C# in IS research"},
            "sources": {"labels": {"scopus.bib": "Scopus",
                                   "databases/ebsco.bib": "EBSCO"}}})

    def test_source_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp), {})
            workspace.workspace_config_path.write_text(
                "sources:\n  labels:\n"
                "    scopus.bib: Scopus\n"
                "    databases/ebsco.bib: EBSCO\n"
                "    WOS.BIB: Web of Science\n")
            workspace = open_workspace(workspace.root)
            self.assertEqual(workspace.source_label("scopus.bib", "databases"), "Scopus")
            self.assertEqual(workspace.source_label("ebsco.bib", "databases"), "EBSCO")
            # Lookups ignore case on both sides.
            self.assertEqual(workspace.source_label("wos.bib", "databases"),
                             "Web of Science")
            # Unlisted files fall back to their file name.
            self.assertEqual(workspace.source_label("handsearch.bib", "other"),
                             "handsearch.bib")

    def test_labels_group_the_identification_counts(self):
        from quickprisma.actions import action_report
        with tempfile.TemporaryDirectory() as tmp:
            workspace = make_workspace(Path(tmp), {
                "databases": {"scopus-1.bib": entry("a", "Smith, A", "One", "2020", doi="10.1/a"),
                              "scopus-2.bib": entry("b", "Jones, B", "Two", "2021", doi="10.1/b")},
                "other": {"chasing.bib": entry("c", "Patel, C", "Three", "2022", doi="10.1/c")}})
            workspace.workspace_config_path.write_text(
                "sources:\n  labels:\n    scopus-1.bib: Scopus\n    scopus-2.bib: Scopus\n")
            workspace = open_workspace(workspace.root)
            workspace.decisions_prescreening_csv.write_text(
                "bibtex_key,decision,exclusion_reason\n", encoding="utf-8")
            action_report(workspace, lambda _line: None)
            report = (workspace.final_dir / "report.html").read_text()
            body = report.split("</style>")[1]
            # Two files, one label, one line reading n = 2.
            chart = body[body.index('<div class="prisma">'):
                         body.index('<script id="qp-fate"')]
            self.assertIn('Scopus: <span class="n">n = 2</span>', chart)
            self.assertNotIn("scopus-1.bib", chart)
            self.assertNotIn("scopus-2.bib", chart)
            # An unlabelled file keeps its name, and the fate table keeps the
            # real file name for traceability.
            self.assertIn("chasing.bib", chart)
            self.assertIn('title="scopus-1.bib"', body)


class TestScreeningPageLayout(unittest.TestCase):
    """The progress strip used to share a grid row with the toolbar controls and
    spilled over them from about 150 records. These pin the two-bar layout."""

    def render(self, phase="prescreening", count=300):
        from quickprisma.html_ui import render_page
        records = [{"key": f"Key{index}", "citation_html": "Citation", "abstract": "",
                    "source_group": "databases", "haystack": "",
                    "loaded": {"decision": "", "reason": "", "classification": "",
                               "quotes": []}} for index in range(count)]
        return render_page(phase, "Review", "2026-11-29 10:00", records, [])

    def test_header_and_toolbar_are_separate_bars(self):
        for phase in ("prescreening", "screening"):
            page = self.render(phase)
            body = page[page.index("<body>"):]
            masthead = body[body.index('<header class="masthead"'):body.index("</header>")]
            titlebar = masthead[masthead.index('class="titlebar"'):
                                masthead.index('class="toolbar"')]
            toolbar = masthead[masthead.index('class="toolbar"'):]
            self.assertIn('id="spark"', titlebar)
            self.assertIn('id="tally"', titlebar)
            for control in ('id="filter"', 'id="search"', 'id="highlight"',
                            'id="highlight-prev"', 'id="highlight-next"',
                            'id="reset"', 'id="download"'):
                self.assertIn(control, toolbar)
                self.assertNotIn(control, titlebar)
            self.assertNotIn('id="spark"', toolbar)

    def test_the_abstracts_toggle_is_in_the_sticky_record_header(self):
        page = self.render()
        thead = page[page.index("<thead>"):page.index("</thead>")]
        self.assertIn('id="abstracts"', thead)
        self.assertEqual(page.count('id="abstracts"'), 1)

    def test_the_strip_cannot_outgrow_its_box(self):
        page = self.render()
        css = page[page.index("<style>"):page.index("</style>")]
        rule = css[css.index(".spark button {"):]
        rule = rule[:rule.index("}")]
        self.assertIn("min-width: 0", rule)
        self.assertNotRegex(rule, r"min-width: [1-9]")
        meter = css[css.index(".meter {"):]
        self.assertIn("min-width: 0", meter[:meter.index("}")])

    def test_table_header_follows_the_measured_masthead(self):
        page = self.render()
        self.assertIn("top: var(--masthead-height", page)
        self.assertIn('setProperty("--masthead-height"', page)
        self.assertNotIn("top: 96px", page)


class TestMenuKeys(unittest.TestCase):
    def test_key_handling(self):
        import curses

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from quickprisma import __version__  # noqa: F401  (import sanity)
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "qp_entry", Path(__file__).resolve().parent.parent / "quickprisma.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        down, up = curses.KEY_DOWN, curses.KEY_UP

        self.assertEqual(module.menu_command(down, 0, 4, down, up), (1, "move"))
        self.assertEqual(module.menu_command(ord("j"), 3, 4, down, up), (0, "move"))
        self.assertEqual(module.menu_command(up, 0, 4, down, up), (3, "move"))
        self.assertEqual(module.menu_command(ord("3"), 0, 4, down, up), (2, "move"))
        self.assertEqual(module.menu_command(ord("5"), 0, 4, down, up), (0, "none"))
        self.assertEqual(module.menu_command(10, 2, 4, down, up), (2, "run"))
        self.assertEqual(module.menu_command(ord("q"), 2, 4, down, up), (2, "quit"))
        # A stray ESC must not quit: arrow sequences can arrive split.
        self.assertEqual(module.menu_command(27, 2, 4, down, up), (2, "none"))


def _entry_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "qp_entry", Path(__file__).resolve().parent.parent / "quickprisma.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCommandLine(unittest.TestCase):
    def run_main(self, argv):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = _entry_module().main(argv)
            except SystemExit as stop:
                status = stop.code
        return status, out.getvalue(), err.getvalue()

    def test_the_workspace_argument_is_required(self):
        status, _out, err = self.run_main([])
        self.assertEqual(status, 2)
        self.assertIn("workspace", err)

    def test_the_config_option_is_gone(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, _out, err = self.run_main(["--config", str(Path(tmp) / "c.yml"),
                                               str(Path(tmp) / "ws")])
            self.assertEqual(status, 2)
            self.assertIn("--config", err)

    def test_an_action_runs_against_the_given_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "review"
            workspace = open_workspace(root)
            (workspace.databases_dir / "scopus.bib").write_text(
                entry("x", "Smith, A", "One", "2020", doi="10.1/a"), encoding="utf-8")
            status, out, _err = self.run_main([str(root), "--action", "ingest"])
            self.assertEqual(status, 0, out)
            self.assertTrue((workspace.prescreening_dir / "ui-prescreening.html").exists())
            self.assertNotIn("Set up", out)

    def test_a_new_workspace_is_announced(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, out, _err = self.run_main([str(Path(tmp) / "fresh"),
                                               "--action", "report"])
            self.assertIn("Set up", out)
            self.assertIn(str((Path(tmp) / "fresh").resolve()), out)

    def test_an_unusable_folder_is_reported_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "notes.txt").write_text("not a workspace")
            status, _out, err = self.run_main([tmp, "--action", "ingest"])
            self.assertEqual(status, 2)
            self.assertIn("doesn't look like a quickprisma workspace", err)
            self.assertNotIn("Traceback", err)


def _collect(workspace):
    from quickprisma.records import collect_entries
    return collect_entries(workspace)


if __name__ == "__main__":
    unittest.main()
