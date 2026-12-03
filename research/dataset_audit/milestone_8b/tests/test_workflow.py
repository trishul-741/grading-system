"""Exercise the coordinator workflow with independently generated synthetic data."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from research.dataset_audit.milestone_8b import storage
from research.dataset_audit.milestone_8b.adjudication import ELIGIBILITY_POLICY, Workflow
from research.dataset_audit.milestone_8b.approvals import (
    APPROVED, ITEMS, PENDING, ROLES, authorization_scope, initial_register, initial_registry,
)
from research.dataset_audit.milestone_8b.contracts import AUDIT_ROOT, PACKET_ROOT, REVISION, packets, validator
from research.dataset_audit.milestone_8b.storage import WorkflowError, json_bytes, read_json, sha
from research.dataset_audit.milestone_8b.workflow import parse_csv


def synthetic_pilot():
    from prepare_annotations import prepare

    criteria = [f"Synthetic criterion {i}" for i in range(6)]
    rubric = {"criteria": [{"criterion": criterion, "active_labels": ["A", "B", "C"], "Rating D": "0"}
                           for criterion in criteria]}
    sources = []
    for i in range(50):
        source = f"// Synthetic fixture {i}\nint main() {{ return {i}; }}\n"
        sources.append({"submission_id": f"synthetic-{i}", "source": source,
                        "source_sha256": packets.digest(source), "problem_sha256": packets.PROBLEM,
                        "original_splits": '["synthetic"]', "original_row_refs": "[]",
                        "rubric_sha256": packets.RUBRIC_HASH, "dataset_revision": REVISION,
                        "sampling_seed": "synthetic", "sampling_method": "synthetic"})
    return prepare, {"criteria": criteria, "rubric": rubric, "sources": sources,
                     "question": "Synthetic question", "input_hashes": {}}


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Compatibility with both package invocation and the existing discovery root.
        import sys
        sys.path.insert(0, str(AUDIT_ROOT))
        try:
            prepare, pilot = synthetic_pilot()
            temp = tempfile.TemporaryDirectory(prefix="synthetic-8b-packets-")
            cls.addClassCleanup(temp.cleanup)
            cls.packet_root = Path(temp.name).resolve() / "packets"
            prepare(private=cls.packet_root, pilot=pilot, key=b"S" * 32)
            cls.manifest = Workflow(cls.packet_root, cls.packet_root.parent / "unused").verify_packets()
        finally:
            sys.path.pop(0)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="synthetic-8b-work-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "workspace"
        self.time = datetime(2030, 1, 2, tzinfo=timezone.utc)
        self.work = Workflow(self.packet_root, self.root, clock=self.clock)
        for name in ("storage.restricted_root", "workflow.restricted_root", "workflow.local_account"):
            result = "uid-synthetic" if name.endswith("account") else None
            self.enterContext(patch(f"research.dataset_audit.milestone_8b.{name}", return_value=result))
        # The immutable synthetic package is verified once per fixture class.
        # Staging still reads the selected bytes and verifies each checksum.
        self.enterContext(patch.object(Workflow, "verify_packets", return_value=self.manifest))
        self.work.initialize()
        self.context = packets.context_from_manifest(self.manifest)

    def clock(self):
        self.time += timedelta(seconds=1)
        return self.time.isoformat(timespec="seconds")

    def proof(self, name, document=b"SYNTHETIC TEST EVIDENCE ONLY"):
        data = document if isinstance(document, bytes) else json_bytes(document)
        (self.root / "approvals/evidence" / name).write_bytes(data)
        return {"reference": name, "sha256": sha(data)}

    def approve(self, modify=None, record=True):
        root = self.root / "approvals"
        register, registry = initial_register(self.manifest["manifest_sha256"]), initial_registry()
        for i, role in enumerate(ROLES):
            registry["participants"][role].update(
                participant_id=f"R-{i:016x}", person_ref=f"person-synthetic-{i}",
                account_ref="uid-synthetic" if role == "COORDINATOR" else f"synthetic-account-{i}",
                qualification=self.proof(f"qualification-{i}.txt"),
                conflict_declaration=self.proof(f"conflicts-{i}.txt"),
                prior_exposure_declaration=self.proof(f"exposure-{i}.txt"),
                approval_status="APPROVED", access_start_utc="2030-01-01T00:00:00Z",
                access_end_utc="2030-01-03T00:00:00Z",
                packet_assignment={"COORDINATOR": "COORDINATOR_ONLY", "ADJ": "DISPUTES_ONLY"}.get(role, role),
            )
        self.people = registry["participants"]
        self.channel = "channel-synthetic"
        for item in ITEMS:
            if item != "release":
                register["decisions"][item].update(status="APPROVED", reviewer_ref="person-synthetic-reviewer",
                                                    decision_at_utc=self.clock(), evidence=self.proof(f"{item}.txt"))
        register["decisions"]["manual_privacy"]["evidence"] = self.proof("manual.json", {
            "packet_manifest_sha256": self.manifest["manifest_sha256"],
            "source_reviews": dict.fromkeys(self.context["ids"], "CLEARED"),
        })
        register["decisions"]["evaluator_access"]["evidence"] = self.proof("access.json", {
            "method": "VERIFIED_ROLE_SEPARATED_MANUAL_HANDOFF", "channel_id": self.channel,
            "account_refs": {r: p["account_ref"] for r, p in self.people.items()},
            "access_test": self.proof("access-test.txt"),
        })
        register["decisions"]["calibration_memo"]["evidence"] = self.proof("calibration.json", {
            "memo": self.proof("memo.txt", b"Synthetic evaluator-safe interpretation memo"),
            "calibration_record": self.proof("calibration-review.txt"),
        })
        register["decisions"]["release"].update(
            status="APPROVED", reviewer_ref=self.people["COORDINATOR"]["person_ref"], decision_at_utc=self.clock(),
            evidence=self.proof("release.json", {
                "scope_sha256": authorization_scope(register, registry),
                "coordinator_id": self.people["COORDINATOR"]["participant_id"],
                "authority_verification": self.proof("authority.txt"),
            }),
        )
        if modify:
            modify(register, registry)
        (root / "register.json").write_bytes(json_bytes(register))
        (root / "registry.json").write_bytes(json_bytes(registry))
        return self.work.record_approvals() if record else None

    def handoff(self, stage, role, **change):
        proof = self.proof(f"handoff-{stage['sequence']}.json", {
            "kind": "RECIPIENT_CONFIRMATION", "stage_id": stage["event_id"], "role": role,
            "participant_id": self.people[role]["participant_id"], "bundle_sha256": stage["details"]["bundle_sha256"],
            "channel_id": self.channel, "confirmed_at_utc": self.clock(), **change,
        })
        return self.work.confirm_handoff(stage["event_id"], proof)

    def peer(self, role, *, changes=0, not_rateable=False):
        rows = packets.evaluator_template(self.context["ids"], role, self.context["criteria"])
        for index, row in enumerate(rows):
            row.update(categorical_label="B" if index < changes else "A", annotation_status="COMPLETED",
                       rationale="Synthetic rationale", source_line_references="1-2", timestamp_utc=self.clock())
        if not_rateable:
            rows[0].update(categorical_label="", annotation_status="NOT_RATEABLE", rationale="Synthetic ambiguity")
        return rows

    def submission(self, release, role, rows, fields=packets.EVAL_FIELDS, *, data=None, **change):
        data = packets.csv_bytes(rows, fields) if data is None else data
        name = "synthetic.csv"
        (self.root / "inbox" / role / name).write_bytes(data)
        proof = self.proof(f"submission-{self.clock().replace(':','_')}.json".replace("+", "_"), {
            "kind": "SUBMISSION_ORIGIN", "release_id": release["event_id"], "role": role,
            "participant_id": self.people[role]["participant_id"], "submission_sha256": sha(data),
            "channel_id": self.channel, "confirmed_at_utc": self.clock(), **change,
        })
        return name, proof

    def receive_peer(self, role, **kwargs):
        handoff = self.handoff(self.work.stage_evaluator(role), role)
        rows = self.peer(role, **kwargs)
        name, proof = self.submission(handoff, role, rows)
        received, report = self.work.receive(role, name, proof)
        self.assertEqual(report["validation_status"], "VALID")
        return handoff, rows, received

    def both(self, **kwargs):
        for role in ("E1", "E2"):
            _, _, received = self.receive_peer(role, **(kwargs if role == "E2" else {}))
            self.work.lock(received["event_id"])
        return self.work.disagreements()

    def archive(self, stage):
        directory = self.root / "audit" / f"{stage['sequence']:08d}"
        return zipfile.ZipFile(io.BytesIO((directory / "handoff.zip").read_bytes()))

    def policy(self):
        return self.proof("policy.json", {
            "policy": ELIGIBILITY_POLICY, "packet_manifest_sha256": self.manifest["manifest_sha256"],
            "reviewer_ref": "person-synthetic-policy", "approved_at_utc": self.clock(),
            "review_evidence": self.proof("policy-review.txt"),
        })


class ApprovalTests(Fixture):
    def test_pending_approval_blocks_every_execution_entry_point(self):
        status = self.work.status()
        self.assertFalse(status["annotation_release_authorized"])
        self.assertEqual(status["status"], PENDING)
        for action in (
            lambda: self.work.stage_evaluator("E1"), lambda: self.work.confirm_handoff("missing", {}),
            lambda: self.work.validate_submission("E1", "missing.csv"), lambda: self.work.receive("E1", "missing.csv", {}),
            lambda: self.work.lock("missing"), lambda: self.work.verify_lock("missing"), self.work.disagreements,
            self.work.stage_initial, self.work.stage_review, lambda: self.work.build_export({}), self.work.verify_export,
        ):
            with self.subTest(action=action), self.assertRaisesRegex(WorkflowError, "approval gate"):
                action()
        self.assertEqual(len(list((self.root / "audit").iterdir())), 1)

    def test_incomplete_rejected_or_ambiguous_register_fails_closed(self):
        cases = [
            lambda r, p: r["decisions"].pop("research_rights"),
            lambda r, p: r["decisions"]["research_rights"].update(status="REJECTED"),
            lambda r, p: r["decisions"]["institutional_privacy"].update(status="NOT_APPLICABLE"),
            lambda r, p: r["decisions"]["retention"].update(decision_at_utc="2030-01-02T10:00:00+01:00"),
            lambda r, p: r["decisions"]["conflicts"].update(evidence={"reference": "../elsewhere", "sha256": "a" * 64}),
            lambda r, p: r["decisions"]["release"].update(status="PENDING"),
            lambda r, p: p["participants"]["E1"].update(person_ref=p["participants"]["COORDINATOR"]["person_ref"]),
            lambda r, p: p["participants"]["E2"].update(account_ref=p["participants"]["E1"]["account_ref"]),
        ]
        for corrupt in cases:
            with self.subTest(corrupt=corrupt):
                self.assertEqual(self.approve(corrupt), PENDING)
                self.assertFalse(self.work.status()["annotation_release_authorized"])

    def test_complete_register_needs_recording_and_revocation_is_immediate(self):
        self.approve(record=False)
        self.assertFalse(self.work.status()["annotation_release_authorized"])
        self.assertEqual(self.work.record_approvals(), APPROVED)
        self.assertTrue(self.work.status()["annotation_release_authorized"])
        (self.root / "approvals/evidence/research_rights.txt").write_bytes(b"changed")
        with self.assertRaisesRegex(WorkflowError, "approval gate"):
            self.work.stage_evaluator("E1")

    def test_manual_handoff_confirmation_cannot_swap_role_or_checksum(self):
        self.assertEqual(self.approve(), APPROVED)
        stage = self.work.stage_evaluator("E1")
        with self.assertRaisesRegex(WorkflowError, "confirmation scope"):
            self.handoff(stage, "E2")
        with self.assertRaisesRegex(WorkflowError, "confirmation scope"):
            self.handoff(stage, "E1", bundle_sha256="0" * 64)
        self.handoff(stage, "E1")
        with self.assertRaisesRegex(WorkflowError, "already confirmed"):
            self.handoff(stage, "E1")


class IntakeTests(Fixture):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.approve(), APPROVED)

    def test_peer_bundles_are_blinded_and_ordered(self):
        contents = []
        for role in ("E1", "E2"):
            stage = self.work.stage_evaluator(role)
            with self.archive(stage) as archive:
                self.assertEqual(len(archive.namelist()), 53)
                payload = [read_json(archive.read(n)) for n in archive.namelist() if n.endswith(".json")]
                for packet in payload:
                    self.assertEqual(set(packet), {"annotation_id", "question", "rubric", "source"})
                    self.assertNotIn(packets.digest(packet["source"]), str(packet))
                self.assertIn(f"evaluator_{role}_template.csv", archive.namelist())
                self.assertEqual(archive.read("interpretation_memo.txt"), b"Synthetic evaluator-safe interpretation memo")
                contents.append(payload)
        self.assertEqual(sorted(contents[0], key=lambda p: p["annotation_id"]),
                         sorted(contents[1], key=lambda p: p["annotation_id"]))
        self.assertNotEqual(contents[0], contents[1])

    def test_intake_rejects_invalid_fields_and_complete_coverage_failures(self):
        release = self.handoff(self.work.stage_evaluator("E1"), "E1")
        rows = self.peer("E1")
        defects = [
            {"annotation_id": ""}, {"annotation_id": "AN-unknown"}, {"criterion_name": "unexpected"},
            {"categorical_label": "D"}, {"categorical_label": "1"}, {"annotation_status": "NOT_RATEABLE"},
            {"rationale": ""}, {"source_line_references": "3"}, {"protocol_version": "1.1"},
            {"rubric_version": "wrong"}, {"timestamp_utc": "not UTC"}, {"evaluator_pseudonym": "E2"},
            {"annotation_version": "2"},
        ]
        for defect in defects:
            with self.subTest(defect=defect):
                invalid = [dict(rows[0], **defect), *rows[1:]]
                name, proof = self.submission(release, "E1", invalid)
                event, report = self.work.receive("E1", name, proof)
                self.assertIsNone(event)
                self.assertEqual(report["validation_status"], "INVALID")
        for invalid in (rows[:-1], [rows[0], *rows]):
            name, proof = self.submission(release, "E1", invalid)
            self.assertIsNone(self.work.receive("E1", name, proof)[0])
        for column in ("publisher_label", "LLM_score"):
            extra = [dict(row, **{column: "SYNTHETIC"}) for row in rows]
            name, proof = self.submission(release, "E1", extra, [*packets.EVAL_FIELDS, column])
            self.assertIsNone(self.work.receive("E1", name, proof)[0])

    def test_origin_and_role_inbox_cannot_be_reused_for_peer(self):
        release, rows, _ = self.receive_peer("E1")
        name, proof = self.submission(release, "E1", rows)
        self.handoff(self.work.stage_evaluator("E2"), "E2")
        with self.assertRaisesRegex(WorkflowError, "missing"):
            self.work.receive("E2", name, proof)
        (self.root / "inbox/E2" / name).write_bytes(packets.csv_bytes(rows, packets.EVAL_FIELDS))
        with self.assertRaisesRegex(WorkflowError, "confirmation scope"):
            self.work.receive("E2", name, proof)
        with self.assertRaisesRegex(WorkflowError, "basename"):
            self.work.validate_submission("E2", "../E1/synthetic.csv")

    def test_corrected_submission_preserves_previous_exact_bytes_and_receipt(self):
        release, rows, received = self.receive_peer("E1")
        old = self.work.lock(received["event_id"])
        old_receipt = self.work.verify_lock(old["event_id"])
        self.assertEqual(old_receipt["submission_sha256"], sha(packets.csv_bytes(rows, packets.EVAL_FIELDS)))
        updated = deepcopy(rows)
        updated[0].update(categorical_label="C", annotation_version="2", timestamp_utc=self.clock(),
                          supersedes_annotation_id=validator.record_ref(rows[0], self.context))
        data = b"\xef\xbb\xbf" + packets.csv_bytes(updated, packets.EVAL_FIELDS).replace(b"\n", b"\r\n")
        name, proof = self.submission(release, "E1", updated, data=data)
        with self.assertRaisesRegex(WorkflowError, "latest lock ID"):
            self.work.receive("E1", name, proof, "invalid", "Synthetic correction")
        correction, _ = self.work.receive("E1", name, proof, old["event_id"], "Synthetic correction")
        new = self.work.lock(correction["event_id"])
        new_receipt = self.work.verify_lock(new["event_id"])
        self.assertEqual(new_receipt["previous_lock_id"], old_receipt["lock_id"])
        self.assertEqual(new_receipt["submission_sha256"], sha(data))
        self.assertEqual(self.work.verify_lock(old["event_id"]), old_receipt)

    def test_lock_transaction_recovers_and_only_one_concurrent_attempt_succeeds(self):
        _, _, received = self.receive_peer("E1")
        reference = received["event_id"]
        original = storage.write_new

        def interrupted(path, data):
            if path.name == "event.json":
                original(path, b"interrupted")
                raise OSError("synthetic interrupt")
            return original(path, data)

        with patch.object(storage, "write_new", side_effect=interrupted), self.assertRaises(OSError):
            self.work.lock(reference)
        self.assertEqual(list((self.root / "staging").iterdir()), [])
        barrier = threading.Barrier(2)

        def attempt():
            other = Workflow(self.packet_root, self.root, clock=self.clock)
            barrier.wait()
            try:
                return other.lock(reference)["event_id"]
            except (WorkflowError, OSError):
                return None

        with ThreadPoolExecutor(max_workers=2) as threads:
            results = list(threads.map(lambda _: attempt(), range(2)))
        locks = [value for value in results if value]
        self.assertEqual(len(locks), 1)
        self.assertEqual(self.work.verify_lock(locks[0])["record_count"], 300)
        with self.assertRaisesRegex(WorkflowError, "already locked"):
            self.work.lock(reference)

    def test_missing_modified_snapshot_and_modified_receipt_are_detected(self):
        _, _, received = self.receive_peer("E2")
        event = self.work.lock(received["event_id"])
        folder = self.root / "audit" / f"{event['sequence']:08d}"
        for name, replacement in (("submission.csv", None), ("submission.csv", b"changed"), ("receipt.json", b"{}")):
            with self.subTest(name=name, replacement=replacement):
                path = folder / name
                original = path.read_bytes()
                if replacement is None:
                    path.unlink()
                else:
                    path.write_bytes(replacement)
                with self.assertRaises(WorkflowError):
                    self.work.verify_lock(event["event_id"])
                path.write_bytes(original)


class AdjudicationTests(Fixture):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.approve(), APPROVED)

    def test_no_disagreements_requires_reviewed_policy_but_no_adjudicator_labels(self):
        register = self.both()
        self.assertEqual(register["details"]["disputed_records"], 0)
        with self.assertRaisesRegex(WorkflowError, "No disputed"):
            self.work.stage_initial()
        with self.assertRaises(WorkflowError):
            self.work.build_export({})
        self.work.build_export(self.policy())
        self.assertEqual(self.work.verify_export()["eligible_records"], 300)

    def test_one_disagreement_blocks_early_reveal_and_unfinished_export(self):
        register = self.both(changes=1)
        self.assertEqual(register["details"]["disputed_records"], 1)
        with self.assertRaisesRegex(WorkflowError, "independent adjudicator lock"):
            self.work.stage_review()
        with self.assertRaisesRegex(WorkflowError, "independent adjudicator lock"):
            self.work.build_export(self.policy())

    def test_multiple_disputes_lock_blind_assessment_and_export_unresolved_as_null(self):
        register = self.both(changes=2, not_rateable=True)
        self.assertEqual(register["details"]["disputed_records"], 2)
        initial_stage = self.work.stage_initial()
        self.assertNotIn("E1_label", str(initial_stage["files"]))
        with self.archive(initial_stage) as archive:
            fields, initial = parse_csv(archive.read("initial_template.csv"))
            self.assertEqual(set(fields), set(packets.EVAL_FIELDS))
            self.assertEqual(len(initial), 2)
            self.assertTrue(all(not r["categorical_label"] for r in initial))
            self.assertFalse(any(b"Synthetic rationale" in archive.read(n) for n in archive.namelist()))
        release = self.handoff(initial_stage, "ADJ")
        for row in initial:
            row.update(categorical_label="C", annotation_status="COMPLETED", rationale="Synthetic initial reasoning",
                       source_line_references="1", timestamp_utc=self.clock())
        name, proof = self.submission(release, "ADJ", initial)
        received, _ = self.work.receive("initial", name, proof)
        self.work.lock(received["event_id"])
        review = self.work.stage_review()
        with self.archive(review) as archive:
            revealed = read_json(archive.read("peer_review.json"))
            self.assertEqual(len(revealed), 2)
            self.assertEqual(set(revealed[0]), {"annotation_id", "criterion_name", "E1", "E2"})
            fields, resolution = parse_csv(archive.read("resolution_template.csv"))
        review_release = self.handoff(review, "ADJ")
        for index, row in enumerate(resolution):
            row.update(adjudication_status="UNRESOLVED" if index == 0 else "ADJUDICATED",
                       final_resolution="" if index == 0 else "B", reasoning="Synthetic resolution",
                       timestamp_utc=self.clock())
        for invalid in (resolution[:-1], [dict(resolution[0], reasoning=""), resolution[1]],
                        [dict(resolution[0], E1_label="D"), resolution[1]]):
            name, proof = self.submission(review_release, "ADJ", invalid, fields)
            self.assertIsNone(self.work.receive("final", name, proof)[0])
        name, proof = self.submission(review_release, "ADJ", resolution, fields)
        received, _ = self.work.receive("final", name, proof)
        self.work.lock(received["event_id"])
        export = self.work.build_export(self.policy())
        manifest = self.work.verify_export()
        self.assertEqual(self.work.verify_export(), manifest)
        self.assertEqual((manifest["eligible_records"], manifest["unresolved_records"]), (299, 1))
        path = self.root / "audit" / f"{export['sequence']:08d}" / "reference.jsonl"
        self.assertEqual(sha(path.read_bytes()), manifest["sha256"])
        rows = [read_json(line) for line in path.read_bytes().splitlines()]
        self.assertEqual({r["final_adjudication_status"] for r in rows}, {"AGREEMENT", "ADJUDICATED", "UNRESOLVED"})
        unresolved = next(r for r in rows if r["unresolved"])
        self.assertIsNone(unresolved["final_reference_label"])
        self.assertEqual(unresolved["adjudicator_initial_label"], "C")
        self.assertEqual(unresolved["E1_rationale"], "Synthetic rationale")
        self.assertNotIn("person-synthetic", path.read_text(encoding="utf-8"))
        self.assertNotIn("participant_id", rows[0])
        self.assertNotIn("publisher_label", rows[0])
        self.assertNotIn("numeric_grade", rows[0])


class RepositoryPrivacyTests(unittest.TestCase):
    def test_private_data_paths_are_ignored_and_untracked(self):
        relative = PACKET_ROOT.relative_to(AUDIT_ROOT.parents[1]).as_posix()
        paths = [f"{relative}/{p}" for p in (
            "coordinator_mapping.csv", "id_key.key", "E1/example.json", "milestone_8b/approvals/register.json",
            "milestone_8b/inbox/E1/synthetic.csv", "milestone_8b/audit/00000002/receipt.json",
            "milestone_8b/audit/00000003/reference.jsonl", "milestone_8b/staging/uncommitted.csv",
        )]
        ignored = subprocess.run(["git", "check-ignore", "-z", "--stdin"], input=("\0".join(paths) + "\0").encode(),
                                 cwd=AUDIT_ROOT.parents[1], check=True, capture_output=True)
        self.assertEqual(set(ignored.stdout.decode().rstrip("\0").split("\0")), set(paths))
        tracked = subprocess.run(["git", "ls-files", "--", relative], cwd=AUDIT_ROOT.parents[1],
                                 check=True, capture_output=True, text=True)
        self.assertTrue(all(path == f"{relative}/.gitignore" for path in tracked.stdout.splitlines()))
