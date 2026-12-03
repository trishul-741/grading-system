"""Synthetic tests of the original 8B implementation and the 8C boundary."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research.dataset_audit.milestone_8b.contracts import validator
from research.dataset_audit.milestone_8b.storage import WorkflowError, json_bytes, read_json, sha
from research.dataset_audit.milestone_8b.tests import test_workflow as synthetic8b
from research.dataset_audit.milestone_8b.workflow import parse_csv
from research.dataset_audit.milestone_8c import __main__ as cli
from research.dataset_audit.milestone_8c.handoff import reconstruct, review
from research.dataset_audit.milestone_8c.tests.test_reference_and_analysis import TIME, snapshot_fixture


class HandoffTests(synthetic8b.Fixture):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.approve(), synthetic8b.APPROVED)

    def test_missing_export_blocks_after_both_peer_locks(self):
        self.both()
        with self.work.operation(), self.assertRaisesRegex(WorkflowError, "export is missing"):
            reconstruct(self.work)

    def test_exact_reconstruction_verifies_peer_history_and_detects_fresh_checksum_forgery(self):
        release, rows, received = self.receive_peer("E1")
        previous = self.work.lock(received["event_id"])
        rows[0].update(annotation_version="2", supersedes_annotation_id=validator.record_ref(rows[0], self.context),
                       timestamp_utc=self.clock(), rationale="SYNTHETIC correction")
        name, evidence = self.submission(release, "E1", rows)
        correction, _ = self.work.receive("E1", name, evidence, previous["event_id"], "Synthetic reason")
        self.work.lock(correction["event_id"])
        _, _, e2 = self.receive_peer("E2")
        self.work.lock(e2["event_id"])
        self.work.disagreements()
        export = self.work.build_export(self.policy())
        with self.work.operation():
            snapshot = reconstruct(self.work)
            self.assertEqual(len(snapshot.rows), 300)
            self.assertEqual(sum(r["E1_annotation_version"] == "2" for r in snapshot.rows), 1)
            self.assertEqual(snapshot.manifest["eligible_records"], 300)
            original = self.work.journal.artifact
            forged = [dict(r) for r in snapshot.rows]
            forged[0]["E1_rationale"] = "SYNTHETIC unauthorized change"
            data = b"".join(json_bytes(row) for row in forged)
            manifest = json_bytes({**snapshot.manifest, "sha256": sha(data)})

            def replaced(event, name):
                if event["event_id"] == export["event_id"]:
                    return {"reference.jsonl": data, "reference_manifest.json": manifest}[name]
                return original(event, name)

            with patch.object(self.work.journal, "artifact", side_effect=replaced):
                with self.assertRaisesRegex(WorkflowError, "differs from the independently revalidated"):
                    reconstruct(self.work)

    def test_adjudication_order_and_unresolved_lock_are_verified(self):
        self.both(changes=1)
        independent = self.work.stage_initial()
        with self.archive(independent) as archive:
            fields, initial = parse_csv(archive.read("initial_template.csv"))
        release = self.handoff(independent, "ADJ")
        initial[0].update(annotation_status="NOT_RATEABLE", categorical_label="", rationale="SYNTHETIC ambiguity",
                          timestamp_utc=self.clock())
        name, proof = self.submission(release, "ADJ", initial, fields)
        intake, _ = self.work.receive("initial", name, proof)
        self.work.lock(intake["event_id"])
        staged = self.work.stage_review()
        release = self.handoff(staged, "ADJ")
        with self.archive(staged) as archive:
            fields, final = parse_csv(archive.read("resolution_template.csv"))
        final[0].update(adjudication_status="UNRESOLVED", reasoning="SYNTHETIC evidence insufficient",
                        timestamp_utc=self.clock())
        name, proof = self.submission(release, "ADJ", final, fields)
        intake, _ = self.work.receive("final", name, proof)
        self.work.lock(intake["event_id"])
        export = self.work.build_export(self.policy())
        with self.work.operation():
            snapshot = reconstruct(self.work)
            self.assertEqual(snapshot.manifest["unresolved_records"], 1)
            unresolved = next(r for r in snapshot.rows if r["unresolved"])
            self.assertEqual(unresolved["adjudicator_initial_status"], "NOT_RATEABLE")
            self.assertIsNone(unresolved["final_reference_label"])
            self.assertIsNotNone(unresolved["lock_receipt_ids"]["final"])
        evidence = export["details"]["eligibility_review"]["reference"]
        (self.root / "approvals/evidence" / evidence).write_bytes(b"SYNTHETIC revoked evidence")
        with self.work.operation(), self.assertRaisesRegex(WorkflowError, "approval evidence"):
            reconstruct(self.work)

    def test_modified_receipt_is_rejected_before_analysis(self):
        self.both()
        self.work.build_export(self.policy())
        lock = self.work.latest_lock("E1")
        (self.root / "audit" / f"{lock['sequence']:08d}" / "receipt.json").write_bytes(b"{}")
        with self.assertRaisesRegex(WorkflowError, "artifact checksum"):
            with self.work.operation():
                reconstruct(self.work)

    def test_scope_and_supporting_evidence_are_required_for_review(self):
        now = self.clock()
        scope = {"input_manifest_sha256": "e" * 64}
        args = {"now": now, "not_before": now}
        kind = "handoff-review"
        with self.assertRaisesRegex(WorkflowError, "missing"):
            review(self.root, kind, scope, **args)
        document = {"kind": kind, "scope": scope, "reviewer_ref": "person-synthetic-reviewer",
                    "approved_at_utc": now, "evidence": self.proof("synthetic-review.txt")}
        (self.root / f"approvals/{kind}.json").write_bytes(json_bytes(document))
        self.assertEqual(review(self.root, kind, scope, **args), (sha(json_bytes(document)), now))
        with self.assertRaisesRegex(WorkflowError, "scope"):
            review(self.root, kind, {"input_manifest_sha256": "f" * 64}, **args)
        (self.root / "approvals/evidence/synthetic-review.txt").write_bytes(b"invalid")
        with self.assertRaisesRegex(WorkflowError, "evidence"):
            review(self.root, kind, scope, **args)


class CliGateTests(unittest.TestCase):
    def test_every_analysis_entry_checks_handoff_before_computing(self):
        with (
            patch.object(cli, "live_handoff", side_effect=WorkflowError("SYNTHETIC gate closed")),
            patch.object(cli, "analyze", side_effect=AssertionError("analysis ran while blocked")),
        ):
            for command in ("verify-handoff", "validate-reference", "analyze-agreement", "analyze-adjudication",
                            "analyze-quality", "build-reports", "verify-outputs"):
                with self.subTest(command=command), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main([command]), 2)
                    self.assertIn("SYNTHETIC gate closed", output.getvalue())
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(cli.main(["status"]), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], cli.WAITING)

    def test_status_advances_only_with_verified_outputs_and_scoped_review(self):
        snapshot = snapshot_fixture()
        with tempfile.TemporaryDirectory(prefix="synthetic-8c-state-") as folder:
            root = Path(folder).resolve()
            for name in ("approvals/evidence", "runs", "staging"):
                (root / name).mkdir(parents=True)
            with (
                patch.object(cli, "PRIVATE_ROOT", root),
                patch.object(cli, "ORIGIN", "SYNTHETIC TEST ONLY"),
                patch.object(cli, "utc_now", return_value=TIME),
                patch.object(cli, "reviewed_plan", return_value=("d" * 64, "e" * 64, TIME)),
            ):
                args = (snapshot, "f" * 64, TIME, TIME)
                self.assertEqual(cli.analysis_command("status", *args)["status"], cli.READY)
                built = cli.analysis_command("build-reports", *args)
                self.assertEqual(built["status"], cli.COMPLETE)
                run_id = built["run_id"]
                path = root / "runs" / run_id / "analysis_manifest.json"
                self.assertTrue(cli.analysis_command("verify-outputs", *args)["verified"])
                evidence = b"SYNTHETIC TEST ONLY approval"
                (root / "approvals/evidence/review.txt").write_bytes(evidence)
                document = {"kind": "analysis-review", "approved_at_utc": TIME,
                            "reviewer_ref": "person-synthetic-reviewer",
                            "scope": {"run_id": run_id, "analysis_manifest_sha256": sha(path.read_bytes())},
                            "evidence": {"reference": "review.txt", "sha256": sha(evidence)}}
                (root / "approvals/analysis-review.json").write_bytes(json_bytes(document))
                self.assertEqual(cli.analysis_command("status", *args)["status"], cli.APPROVED)
