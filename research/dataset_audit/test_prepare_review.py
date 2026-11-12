"""Offline v1.1 review/sampling checks. Source snippets are never executed."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from inspect_dataset import ROOT, canonical, digest, file_digest, read_raw
from prepare_review import (REVISION, SEED, V1_FILES, annotation_protocol, generate,
                            inspect_group, problem_inventory, rank_problems, sample_groups)


QUESTION = "Read n integers; reverse them.\nPreserve the exact rubric."
CRITERIA = ["Input\n", "Reverse"]


def dataset(size=90, question=QUESTION):
    ph = digest(question)
    problem = {"problem_sha256": ph, "question": question, "records": [], "groups": []}
    for index in range(size):
        source = '#include<iostream>\nint main(){ return ' + str(index) + '; }'
        sid = digest(canonical([question, source]))
        group = {"submission_id": sid, "problem_sha256": ph, "source_sha256": digest(source),
                 "source": source, "records": [], "prior": {"audit_candidate": True}}
        for position, name in enumerate(CRITERIA):
            row = {"Question": question, "Submission": source, "criterion": name,
                   "No of Ratings": 3, "Rating A": "Exactly correct\n", "Rating B": "Some issue ",
                   "Rating C": "Major issue", "Rating D": "0",
                   "Ground Truth": "ABC"[(index // (3**position)) % 3]}
            item = {"split": "train" if index < size//2 else "test", "index": index*2 + position, "record": row}
            group["records"].append(item)
            problem["records"].append(item)
        group["refs"] = [f"{r['split']}:{r['index']}" for r in group["records"]]
        group["checks"] = inspect_group(group, CRITERIA)
        problem["groups"].append(group)
    return problem


def reviewed(problem, clarity="HIGH", alignment="CLEAR"):
    return {problem["problem_sha256"]: {"title": "Synthetic problem", "question_clarity": clarity,
            "rubric_alignment": alignment, "review_notes": "Synthetic desk-review fixture."}}


class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.pool = dataset()["groups"]

    def test_fifty_unique_sources_and_unchanged_original_labels(self):
        before = canonical(self.pool)
        selected, stages = sample_groups(self.pool)
        self.assertEqual(len(selected), 50)
        self.assertEqual(len({g["source_sha256"] for g in selected}), 50)
        self.assertEqual(len(stages), 50)
        self.assertEqual(canonical(self.pool), before)
        self.assertTrue(all(g["checks"]["strict"] for g in selected))

    def test_same_seed_and_reordered_pool_have_identical_sample(self):
        first = sample_groups(self.pool, seed=42)
        second = sample_groups(list(reversed(deepcopy(self.pool))), seed=42)
        self.assertEqual(canonical(first), canonical(second))

    def test_different_seed_changes_fill_when_alternatives_exist(self):
        one = sample_groups(self.pool, seed=42)[0]
        two = sample_groups(self.pool, seed=43)[0]
        self.assertNotEqual({g["submission_id"] for g in one}, {g["submission_id"] for g in two})

    def test_all_observed_criterion_label_pairs_are_retained_when_feasible(self):
        selected, _ = sample_groups(self.pool)
        pairs = lambda groups: {pair for g in groups for pair in g["checks"]["labels"].items()}
        self.assertEqual(pairs(selected), pairs(self.pool))

    def test_singleton_label_is_preserved(self):
        for group in self.pool:
            group["checks"]["labels"]["Reverse"] = "A"
        self.pool[-1]["checks"]["labels"]["Reverse"] = "C"
        selected, _ = sample_groups(self.pool)
        self.assertIn(self.pool[-1]["submission_id"], {g["submission_id"] for g in selected})

    def test_insufficient_pool_is_not_padded(self):
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            sample_groups(self.pool[:49])

    def test_mixed_problems_are_rejected(self):
        self.pool[-1]["problem_sha256"] = "another"
        with self.assertRaisesRegex(ValueError, "mix"):
            sample_groups(self.pool)

    def test_duplicate_sources_and_ids_are_rejected(self):
        original = self.pool[-1]["source_sha256"]
        self.pool[-1]["source_sha256"] = self.pool[0]["source_sha256"]
        with self.assertRaisesRegex(ValueError, "Source hashes"):
            sample_groups(self.pool)
        self.pool[-1]["source_sha256"] = original
        self.pool[-1]["submission_id"] = self.pool[0]["submission_id"]
        with self.assertRaisesRegex(ValueError, "Submission IDs"):
            sample_groups(self.pool)

    def test_ineligible_group_is_rejected(self):
        self.pool[-1]["checks"]["strict"] = False
        with self.assertRaisesRegex(ValueError, "strictly eligible"):
            sample_groups(self.pool)

    def test_mixed_rubrics_are_rejected(self):
        self.pool[-1]["checks"]["definitions"]["Reverse"]["Rating A"] = "Different meaning"
        with self.assertRaisesRegex(ValueError, "same complete rubric"):
            sample_groups(self.pool)

    def test_incomplete_criterion_map_is_rejected(self):
        del self.pool[-1]["checks"]["labels"]["Reverse"]
        with self.assertRaisesRegex(ValueError, "same complete rubric"):
            sample_groups(self.pool)

    def test_invalid_size_or_seed_is_rejected(self):
        for kwargs in [{"seed": True}, {"seed": "42"}, {"size": 0}, {"size": True}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                sample_groups(self.pool, **kwargs)


class IntegrityAndRankingTests(unittest.TestCase):
    def test_output_cannot_overlap_raw_snapshot(self):
        with self.assertRaisesRegex(ValueError, "immutable raw"):
            generate(output=ROOT / "raw" / "must-not-create")

    def test_inventory_preserves_exact_question_criteria_and_descriptions(self):
        problem = dataset(60)
        inventory = problem_inventory({problem["problem_sha256"]: problem}, reviewed(problem))[0]
        self.assertEqual(inventory["question"], QUESTION)
        self.assertEqual(inventory["original_criterion_names"], CRITERIA)
        self.assertEqual(inventory["original_rubric"][0]["variants"][0]["Rating A"], "Exactly correct\n")
        self.assertEqual(inventory["eligible_submissions"], 60)
        self.assertEqual(inventory["row_counts_by_split"], {"test": 60, "train": 60})

    def test_inconsistent_rubric_definitions_fail_candidate_gate(self):
        problem = dataset(60)
        problem["groups"][-1]["records"][0]["record"]["Rating B"] = "New description"
        inventory = problem_inventory({problem["problem_sha256"]: problem}, reviewed(problem))[0]
        self.assertEqual(inventory["eligible_submissions"], 60)
        self.assertFalse(inventory["rubric_consistent"])
        self.assertEqual(rank_problems([inventory]), [])

    def test_conflicting_records_incomplete_coverage_and_invalid_labels_excluded(self):
        group = dataset(1)["groups"][0]
        duplicate = deepcopy(group["records"][0])
        duplicate["record"]["Ground Truth"] = "C"
        group["records"].append(duplicate)
        check = inspect_group(group, CRITERIA)
        self.assertFalse(check["strict"])
        self.assertEqual(check["conflicts"], ["Input\n"])
        group["records"] = group["records"][:1]
        self.assertFalse(inspect_group(group, CRITERIA)["complete_coverage"])
        group["records"][0]["record"]["Ground Truth"] = "A "
        self.assertFalse(inspect_group(group, CRITERIA)["valid_labels"])

    def test_description_gaps_and_nonstandard_code_are_not_eligible(self):
        group = dataset(1)["groups"][0]
        group["records"][0]["record"]["Rating C"] = "0"
        self.assertFalse(inspect_group(group, CRITERIA)["complete_descriptions"])
        group["source"] = "#include<simplecpp>\nmain_program {}"
        self.assertNotEqual(inspect_group(group, CRITERIA)["classification"], "STANDARD_CPP_CANDIDATE")

    def test_source_identical_across_questions_stays_in_distinct_inventory_rows(self):
        one, two = dataset(60), dataset(60, "Different exact question")
        inv = problem_inventory({p["problem_sha256"]: p for p in (one,two)}, {**reviewed(one),**reviewed(two)})
        self.assertEqual(len(inv), 2)
        self.assertEqual({r["eligible_submissions"] for r in inv}, {60})

    def test_pool_size_above_gate_does_not_override_clarity(self):
        clear, bigger = dataset(60), dataset(100, "Bigger but unclear")
        inv = problem_inventory({p["problem_sha256"]:p for p in (clear,bigger)},
                                {**reviewed(clear),**reviewed(bigger,clarity="LOW")})
        self.assertEqual(rank_problems(inv)[0]["problem_sha256"], clear["problem_sha256"])

    def test_semantic_contradiction_is_deprioritized(self):
        clear, bad = dataset(60), dataset(65, "Contradictory rubric")
        inv = problem_inventory({p["problem_sha256"]:p for p in (clear,bad)},
                                {**reviewed(clear),**reviewed(bad,alignment="CONTRADICTION")})
        self.assertEqual(rank_problems(inv)[0]["problem_sha256"], clear["problem_sha256"])

    def test_v1_eligibility_mismatch_fails_closed(self):
        problem = dataset(60)
        problem["groups"][-1]["prior"]["audit_candidate"] = False
        with self.assertRaisesRegex(ValueError, "changed from"):
            problem_inventory({problem["problem_sha256"]:problem}, reviewed(problem))

    def test_protocol_does_not_attribute_two_raters_to_publisher(self):
        protocol = annotation_protocol({"problem_sha256": "x"}, "hash")
        for required in ["UNKNOWN", "NOT_RATEABLE", "E1", "E2", "ADJUDICATED", "UNRESOLVED",
                         "No publisher label", "Do NOT give evaluators", "PROPOSED_REVIEW_ONLY"]:
            self.assertIn(required, protocol)


@unittest.skipUnless((ROOT / "raw/manifest.json").exists(), "Local immutable v1.0 snapshot required; no automatic download")
class FrozenDatasetIntegrationTests(unittest.TestCase):
    def test_actual_fifty_sample_provenance_rubric_labels_and_repeatability(self):
        preserved = [ROOT / "raw/manifest.json", ROOT / "raw/records.jsonl", ROOT / "inspect_dataset.py",
                     *(ROOT / "raw/upstream").rglob("*"), *(ROOT / "reports" / name for name in V1_FILES)]
        original_hashes = {str(p):file_digest(p) for p in preserved if p.is_file()}
        with tempfile.TemporaryDirectory(prefix="audit-v11-test-", dir=ROOT) as directory:
            base = Path(directory).resolve()
            self.assertTrue(base.is_relative_to(ROOT.resolve()))
            one, two = base/"one", base/"two"
            result = generate(output=one, seed=SEED)
            repeated = generate(output=two, seed=SEED)
            self.assertEqual(canonical(result), canonical(repeated))
            hashes = lambda folder:{p.name:file_digest(p) for p in folder.iterdir()}
            self.assertEqual(hashes(one), hashes(two))
            sample = pd.read_csv(one/"pilot_sample_manifest.csv")
            inventory = pd.read_csv(one/"problem_inventory.csv")
            self.assertEqual(len(inventory), 50)
            self.assertEqual(len(sample), 50)
            self.assertEqual(sample.source_sha256.nunique(), 50)
            self.assertEqual(sample.problem_sha256.nunique(), 1)
            self.assertEqual(set(sample.language_classification), {"STANDARD_CPP_CANDIDATE"})
            self.assertEqual(set(sample.status), {"PROPOSED_REVIEW_ONLY"})
            self.assertEqual(sample.criterion_count.unique().tolist(), [6])
            self.assertEqual([r["eligible_submissions"] for r in result["ranked_candidates"][:3]], [152,167,175])
            self.assertFalse(result["approved"])
            manifest, raw = read_raw(ROOT/"raw")
            self.assertEqual(manifest["resolved_revision"], REVISION)
            by_ref = {f"{r['split']}:{r['index']}":r["record"] for r in raw}
            rubric = json.loads((one/"pilot_rubric.json").read_text(encoding="utf-8"))
            for row in sample.to_dict("records"):
                refs = json.loads(row["original_row_refs"])
                labels = json.loads(row["original_categorical_labels"])
                original = [by_ref[ref] for ref in refs]
                self.assertTrue(all(digest(r["Submission"]) == row["source_sha256"] for r in original))
                self.assertTrue(all(r["Question"] == rubric["Question"] for r in original))
                self.assertEqual(labels, {r["criterion"]:r["Ground Truth"] for r in original})
                for criterion in rubric["criteria"]:
                    matching = next(r for r in original if r["criterion"] == criterion["criterion"])
                    self.assertEqual({k:criterion[k] for k in ("No of Ratings","Rating A","Rating B","Rating C","Rating D")},
                                     {k:matching[k] for k in ("No of Ratings","Rating A","Rating B","Rating C","Rating D")})
            self.assertIsNone(rubric["numeric_mark_mapping"])
            self.assertNotIn("Ground Truth", canonical(rubric))
            for distribution in result["label_distributions"]:
                self.assertEqual(sum(distribution["proposed_counts"].values()), 50)
                self.assertEqual(set(distribution["proposed_counts"]), set(distribution["eligible_counts"]))
        self.assertEqual(original_hashes,{str(p):file_digest(p) for p in preserved if p.is_file()})


if __name__ == "__main__":
    unittest.main()
