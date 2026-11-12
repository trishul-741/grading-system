"""Synthetic schema, statistical, output and privacy tests."""

from copy import deepcopy
import subprocess
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree

from research.dataset_audit.milestone_8b.adjudication import ELIGIBILITY_POLICY
from research.dataset_audit.milestone_8b.contracts import AUDIT_ROOT, REVISION, packets
from research.dataset_audit.milestone_8b.storage import WorkflowError, json_bytes, read_json, sha
from research.dataset_audit.milestone_8c.analysis import agreement, analyze, nominal_metrics
from research.dataset_audit.milestone_8c.handoff import PRIVATE_ROOT, Snapshot
from research.dataset_audit.milestone_8c.reference import validate_reference
from research.dataset_audit.milestone_8c.reporting import artifacts, manifest_bytes, publish, run_contract, verify_run

PACKET = "a" * 64
TIME = "2030-01-01T12:00:00Z"
VERSIONS = {"dataset_revision": REVISION, "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION}


def fixture(disputed=True):
    context = {"criteria": [f"Synthetic criterion {i}" for i in reversed(range(6))],
               "ids": {f"AN-{i:024x}": 5 for i in range(50)}}
    peer_locks = {"E1": "1" * 64, "E2": "2" * 64, "initial": None, "final": None}
    rows = []
    for i, aid in enumerate(context["ids"]):
        for j, criterion in enumerate(context["criteria"]):
            label = "ABC"[(i + j) % 3]
            row = {"annotation_id": aid, "criterion_name": criterion, **VERSIONS,
                   "agreement_status": "AGREEMENT", "final_reference_label": label,
                   "final_adjudication_status": "AGREEMENT", "unresolved": False, "eligible": True,
                   "adjudicator_initial_status": None, "adjudicator_initial_label": None,
                   "resolution_reasoning": None, "lock_receipt_ids": peer_locks.copy()}
            for role in ("E1", "E2"):
                row.update({f"{role}_label": label, f"{role}_rationale": "SYNTHETIC PRIVATE rationale",
                            f"{role}_line_references": "1-2", f"{role}_status": "COMPLETED",
                            f"{role}_annotation_version": "1"})
            rows.append(row)
    locks = peer_locks
    if disputed:
        locks = {**peer_locks, "initial": "3" * 64, "final": "4" * 64}
        rows[0].update(E2_label="B", final_reference_label="C", final_adjudication_status="ADJUDICATED")
        for index in (1, 2):
            rows[index].update(E1_status="NOT_RATEABLE", E1_label=None, E1_line_references="",
                               final_reference_label=None, final_adjudication_status="UNRESOLVED",
                               unresolved=True, eligible=False)
        rows[2].update(E2_status="NOT_RATEABLE", E2_label=None, E2_line_references="")
        for row in rows[:3]:
            row.update(agreement_status="DISAGREEMENT", adjudicator_initial_status="NOT_RATEABLE",
                       resolution_reasoning="SYNTHETIC PRIVATE resolution", lock_receipt_ids=locks.copy())
    return context, rows, locks


def export_bytes(rows, locks, **overrides):
    data = b"".join(json_bytes(r) for r in rows)
    manifest = {"version": 1, "file": "reference.jsonl", "sha256": sha(data), **VERSIONS,
                "packet_manifest_sha256": PACKET, "policy": ELIGIBILITY_POLICY, "policy_evidence_sha256": "b" * 64,
                "record_count": len(rows), "eligible_records": sum(r["eligible"] for r in rows),
                "unresolved_records": sum(r["unresolved"] for r in rows), "lock_receipt_ids": locks, **overrides}
    return data, json_bytes(manifest)


def snapshot_fixture(disputed=True):
    context, rows, locks = fixture(disputed)
    data, raw_manifest = export_bytes(rows, locks)
    manifest, rows = validate_reference(data, raw_manifest, context, PACKET)
    scope = {"export_event_id": "c" * 64, "input_export_sha256": sha(data), "input_manifest_sha256": sha(raw_manifest),
             "packet_manifest_sha256": PACKET, "policy_evidence_sha256": manifest["policy_evidence_sha256"]}
    return Snapshot(tuple(rows), tuple(context["criteria"]), manifest, scope, TIME)


class ReferenceTests(unittest.TestCase):
    def test_complete_grid_keeps_unresolved_and_not_rateable(self):
        snapshot = snapshot_fixture()
        self.assertEqual(len(snapshot.rows), 300)
        self.assertEqual(len(snapshot.criteria), 6)
        self.assertEqual(len({r["annotation_id"] for r in snapshot.rows}), 50)
        self.assertEqual(snapshot.manifest["eligible_records"], 298)
        self.assertIsNone(snapshot.rows[1]["E1_label"])
        self.assertEqual(snapshot.rows[1]["E1_status"], "NOT_RATEABLE")
        self.assertTrue(snapshot.rows[1]["E1_rationale"])
        self.assertIsNone(snapshot.rows[1]["final_reference_label"])

    def test_missing_manifest_bad_checksum_and_wrong_contract_fail(self):
        context, rows, locks = fixture()
        data, manifest = export_bytes(rows, locks)
        for body, doc, message in (
            (data, None, "manifest is missing"), (None, manifest, "JSONL is missing"),
            (data + b" ", manifest, "checksum"),
            *(export_bytes(rows, locks, **{field: "invalid"}) + ("version differs",) for field in VERSIONS),
            (*export_bytes(rows, locks, policy="unreviewed"), "eligibility policy"),
            (*export_bytes(rows, {**locks, "E1": "invalid"}), "receipt references"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(WorkflowError, message):
                validate_reference(body, doc, context, PACKET)

    def test_missing_duplicate_and_unexpected_keys_fail_even_with_fresh_checksum(self):
        context, rows, locks = fixture()
        for bad, message in (
            (rows[:-1], "missing one or more"),
            ([*rows[:-1], rows[0]], "duplicate"),
            ([dict(rows[0], annotation_id="AN-" + "f" * 24), *rows[1:]], "unexpected opaque ID"),
            ([dict(rows[0], criterion_name="Unexpected"), *rows[1:]], "unexpected opaque ID"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(WorkflowError, message):
                validate_reference(*export_bytes(bad, locks), context, PACKET)

    def test_forbidden_fields_and_invalid_labels_fail(self):
        context, rows, locks = fixture()
        for change, message in (
            ({"E1_label": "D"}, "category"), ({"E1_label": 0}, "category"),
            ({"E1_status": "NOT_RATEABLE"}, "category"), ({"E1_rationale": ""}, "rationale"),
            ({"E1_line_references": "6"}, "line references"),
            ({"E1_annotation_version": "0"}, "annotation version"),
            ({"publisher_label": "A"}, "unexpected fields"), ({"LLM_label": "A"}, "unexpected fields"),
            ({"evaluator_name": "SYNTHETIC"}, "unexpected fields"), ({"numeric_grade": 10}, "unexpected fields"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(WorkflowError, message):
                validate_reference(*export_bytes([dict(rows[0], **change), *rows[1:]], locks), context, PACKET)

    def test_invalid_resolution_and_eligibility_fail(self):
        context, rows, locks = fixture()
        for change, message in (
            ({"eligible": True}, "eligibility"), ({"unresolved": False}, "unresolved"),
            ({"final_reference_label": "C"}, "outcome or label"),
            ({"adjudicator_initial_status": None}, "complete adjudication"),
            ({"resolution_reasoning": ""}, "complete adjudication"),
            ({"lock_receipt_ids": {**locks, "final": "f" * 64}}, "row lock"),
        ):
            bad = [rows[0], dict(rows[1], **change), *rows[2:]]
            with self.subTest(change=change), self.assertRaisesRegex(WorkflowError, message):
                validate_reference(*export_bytes(bad, locks), context, PACKET)


class AgreementTests(unittest.TestCase):
    def test_hand_calculated_partial_agreement(self):
        stats = nominal_metrics([[2, 1, 0], [1, 1, 0], [0, 0, 1]])
        self.assertEqual(stats["mutually_rateable_pairs"], 6)
        self.assertEqual(stats["exact_agreement_count"], 4)
        self.assertAlmostEqual(stats["observed_agreement"], 2 / 3)
        self.assertAlmostEqual(stats["expected_agreement"], 7 / 18)
        self.assertAlmostEqual(stats["cohens_kappa"], 5 / 11)

    def test_perfect_zero_and_negative_agreement(self):
        for matrix, exact, kappa in (
            ([[1, 0, 0], [0, 1, 0], [0, 0, 1]], 1, 1),
            ([[0, 2, 0], [2, 0, 0], [0, 0, 0]], 0, -1),
            ([[0, 1, 0], [0, 0, 0], [0, 0, 0]], 0, 0),
            ([[1, 1, 0], [0, 0, 0], [0, 0, 0]], 0.5, 0),
        ):
            with self.subTest(matrix=matrix):
                stats = nominal_metrics(matrix)
                self.assertEqual(stats["observed_agreement"], exact)
                self.assertEqual(stats["cohens_kappa"], kappa)

    def test_undefined_for_zero_pairs_and_single_shared_category(self):
        empty = nominal_metrics([[0] * 3 for _ in range(3)])
        self.assertEqual(empty["kappa_undefined_reason"], "NO_MUTUALLY_RATEABLE_PAIRS")
        self.assertIsNone(empty["observed_agreement"])
        self.assertIsNone(empty["cohens_kappa"])
        constant = nominal_metrics([[3, 0, 0], [0, 0, 0], [0, 0, 0]])
        self.assertEqual(constant["observed_agreement"], 1)
        self.assertEqual(constant["expected_agreement"], 1)
        self.assertEqual(constant["kappa_undefined_reason"], "EXPECTED_AGREEMENT_IS_ONE")
        self.assertIsNone(constant["cohens_kappa"])

    def test_all_rateability_combinations_keep_separate_denominators(self):
        rows = [{"E1_label": a, "E2_label": b, "annotation_id": str(i)}
                for i, (a, b) in enumerate([("A", "A"), ("C", None), (None, "B"), (None, None)])]
        stats = agreement(rows)
        self.assertEqual(stats["rateability_counts"], dict.fromkeys(
            ("both_rateable", "E1_only_rateable", "E2_only_rateable", "neither_rateable"), 1,
        ))
        self.assertEqual(stats["mutually_rateable_pairs"], 1)
        self.assertEqual(stats["rateability_exact_agreement"], 0.5)
        self.assertEqual(stats["excluded_from_grade_agreement"], 3)
        self.assertEqual(stats["not_rateable_assessments"], {"E1": 2, "E2": 2, "total": 4})

    def test_per_criterion_metrics_and_outcomes_do_not_mix_with_agreement(self):
        snapshot = snapshot_fixture()
        results = analyze(snapshot)
        self.assertEqual([r["criterion"] for r in results["criteria"]], list(snapshot.criteria))
        self.assertTrue(all(r["agreement"]["paired_criteria"] == 50 for r in results["criteria"]))
        self.assertEqual(results["agreement"]["confusion_matrix"]["labels"], ["A", "B", "C"])
        self.assertEqual(results["agreement"]["exact_disagreement_count"], 1)
        self.assertEqual(results["adjudication"]["disputed_criteria"], 3)
        self.assertEqual(results["adjudication"]["adjudicated_criteria"], 1)
        self.assertEqual(results["adjudication"]["unresolved_criteria"], 2)
        self.assertEqual(results["adjudication"]["resolution_fraction_of_disputes"], 1 / 3)
        self.assertEqual(results["highest_observed_disagreement"]["criteria"], [snapshot.criteria[0]])
        perfect = analyze(snapshot_fixture(disputed=False))
        self.assertEqual(perfect["adjudication"]["disputed_criteria"], 0)
        self.assertIsNone(perfect["adjudication"]["resolution_fraction_of_disputes"])


class OutputTests(unittest.TestCase):
    def test_reproducible_outputs_and_aggregate_privacy(self):
        snapshot = snapshot_fixture()
        files = artifacts(snapshot, origin="SYNTHETIC TEST ONLY")
        self.assertEqual(files, artifacts(snapshot, origin="SYNTHETIC TEST ONLY"))
        self.assertEqual(len(files["reference_all.jsonl"].splitlines()), 300)
        eligible = [read_json(line) for line in files["reference_eligible.jsonl"].splitlines()]
        self.assertEqual(len(eligible), 298)
        self.assertTrue(all(r["eligible"] and r["final_reference_label"] in "ABC" for r in eligible))
        for name, data in files.items():
            self.assertNotIn(b"id_key", data)
            self.assertNotIn(b"source_sha256", data)
            self.assertNotIn(b"participant_id", data)
            if not name.endswith(".jsonl"):
                self.assertNotIn(b"SYNTHETIC PRIVATE", data)
            if name.endswith(".svg"):
                self.assertIn(b"SYNTHETIC TEST ONLY", data)
                self.assertTrue(ElementTree.fromstring(data).tag.endswith("svg"))
        contract = run_contract(snapshot, "d" * 64, "e" * 64, "f" * 64)
        self.assertEqual(manifest_bytes(contract, files, TIME), manifest_bytes(contract, files, TIME))
        self.assertNotIn(b"SYNTHETIC PRIVATE", manifest_bytes(contract, files, TIME))

    def test_immutable_publication_verifies_every_byte_and_refuses_tampering(self):
        snapshot = snapshot_fixture()
        files = artifacts(snapshot, origin="SYNTHETIC TEST ONLY")
        contract = run_contract(snapshot, "d" * 64, "e" * 64, "f" * 64)
        with tempfile.TemporaryDirectory(prefix="synthetic-8c-output-") as directory:
            root = Path(directory).resolve()
            (root / "staging").mkdir()
            target = root / "run"
            publish(root, target, contract, files, TIME)
            manifest, digest = verify_run(target, contract, files, not_before=TIME, now=TIME)
            self.assertEqual(digest, sha(manifest_bytes(contract, files, TIME)))
            self.assertEqual(manifest["output_sha256"]["metrics.json"], sha(files["metrics.json"]))
            with self.assertRaisesRegex(WorkflowError, "already exists"):
                publish(root, target, contract, files, TIME)
            (target / "metrics.json").write_bytes(b"tampered")
            with self.assertRaisesRegex(WorkflowError, "metrics.json"):
                verify_run(target, contract, files, not_before=TIME, now=TIME)

    def test_private_reports_and_review_evidence_are_ignored_and_untracked(self):
        relative = PRIVATE_ROOT.relative_to(AUDIT_ROOT.parents[1]).as_posix()
        paths = [f"{relative}/{name}" for name in ("approvals/handoff-review.json", "approvals/evidence/review.pdf",
                                                   "runs/synthetic/reference_all.jsonl", "runs/synthetic/metrics.json")]
        result = subprocess.run(["git", "check-ignore", "-z", "--stdin"], input=("\0".join(paths) + "\0").encode(),
                                cwd=AUDIT_ROOT.parents[1], check=True, capture_output=True)
        self.assertEqual(result.stdout.decode().rstrip("\0").split("\0"), paths)
        tracked = subprocess.run(["git", "ls-files", "--", relative], cwd=AUDIT_ROOT.parents[1],
                                 check=True, capture_output=True)
        self.assertEqual(tracked.stdout, b"")
