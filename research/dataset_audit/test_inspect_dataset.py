"""Synthetic, offline tests. Never execute or compile source fixtures."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from inspect_dataset import (analyze, canonical, classify_source, digest, file_digest,
                             main, read_raw, validate_label, write_reports)


SOURCE = '#include <iostream>\nint main(){ std::cout << "hello"; }'


def row(problem="Question 1", source=SOURCE, criterion="Correctness", label="A", **kwargs):
    return {"Question": problem, "Submission": source, "criterion": criterion,
            "Ground Truth": label, "No of Ratings": 3,
            "Rating A": "Correct", "Rating B": "Some issue", "Rating C": "Major issue", "Rating D": "0", **kwargs}


def records(*rows):
    return [{"split": "train", "index": index, "record": value} for index, value in enumerate(rows)]


class GroupingTests(unittest.TestCase):
    def test_hash_is_exact_utf8_and_preserves_newlines(self):
        self.assertEqual(digest("é"), hashlib.sha256("é".encode()).hexdigest())
        self.assertNotEqual(digest("a\n"), digest("a\r\n"))
        self.assertNotEqual(digest("x"), digest("x "))

    def test_grouping_is_problem_and_exact_source_not_each_criterion(self):
        data = records(row(), row(criterion="Style"), row(problem="Different problem"))
        original = deepcopy(data)
        report, inventory, _, _ = analyze(data)
        self.assertEqual(report["counts"]["total_rows"], 3)
        self.assertEqual(report["counts"]["unique_source_hashes_including_empty"], 1)
        self.assertEqual(report["counts"]["unique_problem_source_combinations"], 2)
        self.assertEqual(sorted(inventory.criteria_count), [1, 2])
        self.assertEqual(data, original)

    def test_duplicates_are_distinct_from_criterion_records(self):
        report, inventory, _, log = analyze(records(row(), row(), row(criterion="Style")))
        self.assertEqual(report["counts"]["exact_duplicate_rows"], 1)
        self.assertEqual(report["counts"]["repeated_submission_criterion_rows"], 1)
        self.assertEqual(inventory.iloc[0].criteria_count, 2)
        self.assertTrue(any(log.reason.str.startswith("exact_duplicate")))

    def test_cross_split_duplicates_keep_both_indices(self):
        data = records(row(), row())
        data[1].update(split="test", index=0)
        report, inventory, _, _ = analyze(data)
        self.assertEqual(report["counts"]["exact_duplicate_rows"], 1)
        self.assertEqual(json.loads(inventory.iloc[0].row_refs), ["train:0", "test:0"])

    def test_conflicting_labels_do_not_become_consensus_or_extra_submissions(self):
        report, inventory, _, _ = analyze(records(row(label="A"), row(label="B")))
        self.assertEqual(report["counts"]["conflicting_submission_criteria"], 1)
        self.assertFalse(inventory.iloc[0].audit_candidate)
        self.assertEqual(report["human_annotation_provenance"]["independent_evaluator_count"], "UNKNOWN")

    def test_incomplete_criterion_union(self):
        report, inventory, _, _ = analyze(records(row(), row(criterion="Style"), row(source=SOURCE + "\n")))
        self.assertEqual(report["counts"]["incomplete_submission_criterion_sets"], 1)
        self.assertEqual(report["counts"]["audit_candidates"], 1)

    def test_missing_values_are_not_stringified_into_submissions(self):
        report, inventory, _, _ = analyze(records(row(source=None), row(problem=None),
                                                  row(label=float("nan")), row(criterion=None)))
        self.assertEqual(report["counts"]["ungroupable_rows"], 2)
        self.assertEqual(len(inventory), 1)
        self.assertEqual(report["counts"]["audit_candidates"], 0)
        self.assertEqual(canonical(pd.NA), "null")

    def test_empty_dataset_and_exact_processing_are_deterministic(self):
        report, *_ = analyze([])
        self.assertEqual(report["counts"]["audit_candidates"], 0)
        self.assertEqual(report["compatibility_counts"]["UNKNOWN"], 0)
        data = records(row(), row(criterion="Style"))
        one = analyze(data)
        two = analyze(deepcopy(data))
        self.assertEqual(canonical(one[0]), canonical(two[0]))
        self.assertEqual(one[1].to_csv(index=False), two[1].to_csv(index=False))


class LabelTests(unittest.TestCase):
    def test_valid_label_preserved_without_numeric_mapping(self):
        result = validate_label(row(label="C"))
        self.assertTrue(result["valid_label"])
        self.assertEqual(result["allowed_labels"], list("ABC"))
        self.assertNotIn("marks", result)

    def test_missing_and_invalid_labels_and_counts(self):
        for label in [None, "", "a", " A ", "D", 1, pd.NA]:
            with self.subTest(label=str(label)):
                self.assertFalse(validate_label(row(label=label))["valid_label"])
        for n in [None, "3", 3.0, True, 0, 5]:
            self.assertFalse(validate_label(row(**{"No of Ratings": n}))["levels_valid"])

    def test_unused_zero_descriptions_are_allowed_but_active_zero_is_missing(self):
        self.assertTrue(validate_label(row())["rubric_complete"])
        for value in [None, "", " ", "0", 0]:
            self.assertFalse(validate_label(row(**{"Rating B": value}))["rubric_complete"])

    def test_problem_scoped_criterion_distributions_include_original_labels(self):
        _, _, inventory, _ = analyze(records(row(label="A"), row(label="B"), row(problem="Second", label="C")))
        self.assertEqual(len(inventory), 2)
        distributions = [json.loads(value) for value in inventory.label_distribution_including_duplicates]
        self.assertIn({'"A"': 1, '"B"': 1}, distributions)

    def test_description_gaps_are_reported_by_active_level(self):
        report, _, inventory, _ = analyze(records(row(**{"Rating C": "0"})))
        self.assertEqual(report["counts"]["complete_rubric_description_rows"], 0)
        self.assertEqual(json.loads(inventory.iloc[0].missing_active_rating_descriptions_by_level), {"C": 1})


class LanguageTests(unittest.TestCase):
    def test_standard_candidate_is_not_a_compile_claim(self):
        self.assertEqual(classify_source(SOURCE)["classification"], "STANDARD_CPP_CANDIDATE")

    def test_simplecpp_and_educational_macros(self):
        for source in ['#include<simplecpp>\nmain_program { repeat(3) {} }', '#include<simplecpp>\nint main(){}', 'main_program {}']:
            self.assertEqual(classify_source(source)["classification"], "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY")

    def test_custom_and_gnu_headers(self):
        for header in ['bits/stdc++.h', 'course.hpp', 'conio.h']:
            result = classify_source(f'#include "{header}"\nint main(){{}}')
            self.assertEqual(result["classification"], "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY")
            self.assertIn(header, result["nonstandard_headers"])

    def test_empty_entryless_and_truncated_sources(self):
        for source in [None, "", " ", "#include<iostream>", '#include<iostream>\nint main(){', SOURCE + "\n...", SOURCE + "/* unfinished"]:
            self.assertEqual(classify_source(source)["classification"], "INCOMPLETE_SOURCE")

    def test_comment_and_string_instructions_do_not_change_language_flags(self):
        source = SOURCE + '\n// #include<simplecpp> main_program {\n' + '/* #include<bad.hpp> */\n'
        self.assertEqual(classify_source(source)["classification"], "STANDARD_CPP_CANDIDATE")
        self.assertEqual(classify_source(source)["nonstandard_headers"], [])
        source = '#include<iostream>\nint main(){const char* x=R"tag(\n#include<simplecpp>\n{{\n)tag";}'
        self.assertEqual(classify_source(source)["classification"], "STANDARD_CPP_CANDIDATE")

    def test_main_inside_literal_or_comment_is_not_an_entrypoint(self):
        for source in ['// int main() {}', 'const char* x="int main() {}";']:
            self.assertEqual(classify_source(source)["classification"], "INCOMPLETE_SOURCE")

    def test_main_declaration_without_definition_is_incomplete(self):
        self.assertEqual(classify_source('#include<iostream>\nint main();')["classification"], "INCOMPLETE_SOURCE")
        self.assertEqual(classify_source('#include<iostream>\nauto main() -> int {}')["classification"], "STANDARD_CPP_CANDIDATE")

    def test_python_java_and_c_ambiguous_are_unknown(self):
        for source in ['def main():\n print("hello")', 'public class Main { public static void main(String[] args) {} }', '#include<stdio.h>\nint main(){return 0;}']:
            self.assertEqual(classify_source(source)["classification"], "UNKNOWN")

    def test_digit_separators_and_variadic_ellipsis_are_not_truncation(self):
        source = '#include<iostream>\ntemplate<class... T> void f(T... args) {}\nint main(){ auto n=1\'000; }'
        self.assertEqual(classify_source(source)["classification"], "STANDARD_CPP_CANDIDATE")


class ReproducibilityTests(unittest.TestCase):
    def test_empty_split_is_a_valid_raw_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            (raw / "records.jsonl").write_text("", encoding="utf-8")
            manifest = {"repository": "CodeGraderBench/CodeGraderBench", "upstream_files": [],
                        "splits": {"train": {"actual_rows": 0}}, "records_sha256": file_digest(raw / "records.jsonl")}
            (raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(read_raw(raw)[1], [])

    def test_schema_changes_require_review_instead_of_silent_defaults(self):
        data = records(row())
        del data[0]["record"]["Ground Truth"]
        with self.assertRaisesRegex(ValueError, "Required dataset columns"):
            analyze(data)

    def test_split_mismatch_is_rejected_even_if_record_hash_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            (raw / "records.jsonl").write_text(canonical(records(row())[0]) + "\n", encoding="utf-8")
            manifest = {"repository": "CodeGraderBench/CodeGraderBench", "upstream_files": [],
                        "splits": {"train": {"actual_rows": 2}}, "records_sha256": file_digest(raw / "records.jsonl")}
            (raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "split counts"):
                read_raw(raw)

    def test_overlapping_directories_are_rejected_without_writes(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(["--raw-dir", directory, "--reports-dir", directory, "--offline"])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_raw_hash_tampering_and_split_mismatch_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            values = records(row())
            (raw / "records.jsonl").write_text(canonical(values[0]) + "\n", encoding="utf-8")
            manifest = {"repository": "CodeGraderBench/CodeGraderBench", "upstream_files": [],
                        "splits": {"train": {"actual_rows": 1}}, "records_sha256": file_digest(raw / "records.jsonl")}
            (raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(read_raw(raw)[1], values)
            (raw / "records.jsonl").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity"):
                read_raw(raw)

    def test_reports_omit_source_and_neutralize_csv_formulas(self):
        report, submissions, criteria, exclusions = analyze(records(row(criterion="=1+1")))
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            write_reports(report, submissions, criteria, exclusions, out)
            first = {p.name: p.read_bytes() for p in out.iterdir()}
            write_reports(report, submissions, criteria, exclusions, out)
            self.assertEqual(first, {p.name: p.read_bytes() for p in out.iterdir()})
            self.assertIn("'=1+1", (out / "criterion_inventory.csv").read_text(encoding="utf-8"))
            self.assertNotIn(SOURCE, (out / "submission_inventory.csv").read_text(encoding="utf-8"))
            self.assertEqual(len(first), 5)

    def test_publisher_citation_cannot_break_outer_code_fence(self):
        report, submissions, criteria, exclusions = analyze(records(row()),
            {"citation_from_card": "```bibtex\n@dataset{example}\n```"})
        with tempfile.TemporaryDirectory() as directory:
            write_reports(report, submissions, criteria, exclusions, Path(directory))
            markdown = (Path(directory)/"dataset_audit_report.md").read_text(encoding="utf-8")
            self.assertIn("````text\n```bibtex\n@dataset{example}\n```\n````", markdown)


if __name__ == "__main__":
    unittest.main()
