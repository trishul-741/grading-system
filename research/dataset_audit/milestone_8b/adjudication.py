"""Blinded adjudication and provenance-verified private reference export."""

from .approvals import check_evidence, matches, object_fields
from .contracts import REVISION, packets, validator
from .storage import json_bytes, read_json, require, sha
from .workflow import PEERS, Workflow as IntakeWorkflow, parse_csv

ELIGIBILITY_POLICY = "v1.2-agreed-or-adjudicated-retain-unresolved-v1"


class Workflow(IntakeWorkflow):
    def comparison(self, basis):
        return validator.comparison(*self.peer_rows(basis))

    def disagreements(self):
        with self.operation():
            basis = self.peer_basis()
            require(not self.journal.latest("DISAGREEMENTS_GENERATED", basis=basis),
                    "Disagreement register already exists for this lock basis")
            e1, e2, disputes = self.comparison(basis)
            rows = []
            for key in sorted(e1):
                rows.append({
                    "annotation_id": key[0], "criterion_name": key[1],
                    "comparison": "DISAGREEMENT" if key in disputes else "AGREEMENT",
                    "E1_label": e1[key]["categorical_label"] or None, "E2_label": e2[key]["categorical_label"] or None,
                    "E1_not_rateable": e1[key]["annotation_status"] == "NOT_RATEABLE",
                    "E2_not_rateable": e2[key]["annotation_status"] == "NOT_RATEABLE",
                    "rationale_review_required": key in disputes,
                })
            return self.append("DISAGREEMENTS_GENERATED", {"basis": basis, "disputed_records": len(disputes)},
                               {"disagreements.json": json_bytes(rows)})

    def stage_initial(self):
        with self.operation():
            basis = self.peer_basis()
            require(self.journal.latest("DISAGREEMENTS_GENERATED", basis=basis),
                    "Generate the coordinator's disagreement register first")
            _, _, disputes = self.comparison(basis)
            require(disputes, "No disputed criteria require an adjudicator packet")
            ids = sorted({key[0] for key in disputes})
            evidence = self.packet_files("E1", set(ids))
            by_id = {read_json(data)["annotation_id"]: data for data in evidence.values()}
            files = {f"{i:03d}_{aid}.json": by_id[aid] for i, aid in enumerate(ids, 1)}
            template = [r for r in packets.evaluator_template(ids, "ADJ", self.context["criteria"])
                        if (r["annotation_id"], r["criterion_name"]) in disputes]
            files["initial_template.csv"] = packets.csv_bytes(template, packets.EVAL_FIELDS)
            return self.stage_bundle("ADJ", "independent", files, basis)

    def initial_rows(self, basis, disputes):
        lock = self.latest_lock("initial", basis)
        require(lock is not None, "An independent adjudicator lock on the current basis is required")
        self.verify_receipt(lock)
        fields, rows = parse_csv(self.journal.artifact(lock, "submission.csv"))
        report = validator.validate_records(rows, "ADJ", self.context, fields=fields, expected=disputes)
        require(report["validation_status"] == "VALID", "Locked adjudicator assessment is invalid")
        return lock, {(r["annotation_id"], r["criterion_name"]): r for r in rows}

    def stage_review(self):
        with self.operation():
            basis = self.peer_basis()
            e1, e2, disputes = self.comparison(basis)
            require(disputes, "No disputed criteria require peer review")
            lock, initial = self.initial_rows(basis, disputes)
            payload, template = [], []
            for key in sorted(disputes):
                payload.append({
                    "annotation_id": key[0], "criterion_name": key[1],
                    **{role: {field: row[field] for field in (
                        "categorical_label", "annotation_status", "rationale", "source_line_references",
                    )} for role, row in (("E1", e1[key]), ("E2", e2[key]))},
                })
                template.append(self.resolution_record(key, e1, e2, initial))
            return self.stage_bundle("ADJ", "peer-review", {
                "peer_review.json": json_bytes(payload),
                "resolution_template.csv": packets.csv_bytes(template, packets.ADJ_FIELDS),
            }, basis)

    @staticmethod
    def resolution_record(key, e1, e2, initial):
        return {
            "annotation_id": key[0], "criterion_name": key[1],
            "E1_label": e1[key]["categorical_label"], "E2_label": e2[key]["categorical_label"],
            "adjudicator_initial_label": initial.get(key, {}).get("categorical_label", ""),
            "adjudication_status": "", "final_resolution": "", "reasoning": "",
            "adjudicator_pseudonym": "ADJ", "E1_annotation_version": e1[key]["annotation_version"],
            "E2_annotation_version": e2[key]["annotation_version"], "adjudicator_annotation_version": "1",
            "timestamp_utc": "",
        }

    def validate_resolution(self, fields, rows, basis, effective_at):
        a, b, disputes = self.comparison(basis)
        lock, initial = self.initial_rows(basis, disputes)
        release = self.active_release("final", basis)
        supplied = {(r.get("annotation_id"), r.get("criterion_name")) for r in rows}
        if supplied - disputes:
            return {"validation_status": "INVALID", "validation_errors": [{"code": "NON_DISPUTED_RESOLUTION_KEY"}]}
        # 8A validates a complete resolution view. Agreement records here are
        # mechanical inputs to the validator and are never stored as ADJ work.
        agreements = []
        for key in sorted(a.keys() - disputes):
            record = self.resolution_record(key, a, b, {})
            record.update(adjudication_status="AGREEMENT", final_resolution=a[key]["categorical_label"],
                          reasoning="Both independent completed labels agree.", timestamp_utc=effective_at)
            agreements.append(record)
        return validator.validate_adjudication(
            [*rows, *agreements], list(a.values()), list(b.values()), list(initial.values()), self.context,
            initial_locked=True, fields=fields, not_before=max(
                validator.utc(lock["timestamp_utc"]), validator.utc(release["details"]["release_timestamp_utc"]),
            ),
        )

    def reviewed_policy(self, reference):
        policy = read_json(check_evidence(self.root, reference))
        require(object_fields(policy, {"policy", "packet_manifest_sha256", "reviewer_ref",
                                       "approved_at_utc", "review_evidence"})
                and policy["policy"] == ELIGIBILITY_POLICY
                and policy["packet_manifest_sha256"] == self.manifest["manifest_sha256"]
                and matches(policy["reviewer_ref"], r"person-[a-z0-9-]{1,64}")
                and policy["review_evidence"] != reference, "Reviewed reference eligibility policy is required")
        when = validator.utc(policy["approved_at_utc"])
        require(when is not None and when <= validator.utc(self.now), "Invalid eligibility review timestamp")
        check_evidence(self.root, policy["review_evidence"])

    def export_artifacts(self, reference, basis):
        self.reviewed_policy(reference)
        a, b, disputes = self.comparison(basis)
        require(self.journal.latest("DISAGREEMENTS_GENERATED", basis=basis),
                "Generate the coordinator's disagreement register first")
        initial = final = {}
        initial_receipt = final_receipt = None
        if disputes:
            initial_event, initial = self.initial_rows(basis, disputes)
            final_event = self.latest_lock("final", basis)
            require(final_event is not None, "The complete final resolution must be locked before export")
            initial_receipt = self.verify_receipt(initial_event)["lock_id"]
            final_receipt = self.verify_receipt(final_event)["lock_id"]
            fields, final_rows = parse_csv(self.journal.artifact(final_event, "submission.csv"))
            report = self.validate_resolution(fields, final_rows, basis, final_event["details"]["received_at_utc"])
            require(report["validation_status"] == "VALID", "Final resolution is incomplete or invalid")
            final = {(r["annotation_id"], r["criterion_name"]): r for r in final_rows}
        peer_receipts = {role: self.verify_receipt(self.event(basis[role], "SUBMISSION_LOCKED"))["lock_id"]
                         for role in PEERS}
        rows = []
        for key in sorted(a):
            outcome = final[key]["adjudication_status"] if key in disputes else "AGREEMENT"
            label = final[key]["final_resolution"] if key in disputes else a[key]["categorical_label"]
            row = {
                "annotation_id": key[0], "criterion_name": key[1], "agreement_status":
                    "DISAGREEMENT" if key in disputes else "AGREEMENT",
                "final_reference_label": label or None, "final_adjudication_status": outcome,
                "unresolved": outcome == "UNRESOLVED", "eligible": outcome != "UNRESOLVED",
                "adjudicator_initial_label": initial.get(key, {}).get("categorical_label") or None,
                "adjudicator_initial_status": initial.get(key, {}).get("annotation_status"),
                "resolution_reasoning": final.get(key, {}).get("reasoning"),
                "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION,
                "dataset_revision": REVISION, "lock_receipt_ids": {
                    **peer_receipts, "initial": initial_receipt if key in disputes else None,
                    "final": final_receipt if key in disputes else None,
                },
            }
            for role, peer in (("E1", a[key]), ("E2", b[key])):
                row[f"{role}_label"] = peer["categorical_label"] or None
                row[f"{role}_rationale"] = peer["rationale"]
                row[f"{role}_line_references"] = peer["source_line_references"]
                row[f"{role}_status"] = peer["annotation_status"]
                row[f"{role}_annotation_version"] = peer["annotation_version"]
            rows.append(row)
        require(len(rows) == 300 and all(r["final_reference_label"] in (
            ("A", "B", "C") if r["eligible"] else (None,)
        ) for r in rows), "Reference coverage or eligibility mismatch")
        data = b"".join(json_bytes(r) for r in rows)
        manifest = {
            "version": 1, "file": "reference.jsonl", "sha256": sha(data), "record_count": len(rows),
            "eligible_records": sum(row["eligible"] for row in rows),
            "unresolved_records": sum(row["unresolved"] for row in rows), "policy": ELIGIBILITY_POLICY,
            "policy_evidence_sha256": reference["sha256"], "packet_manifest_sha256": self.manifest["manifest_sha256"],
            "dataset_revision": REVISION, "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION,
            "lock_receipt_ids": {**peer_receipts, "initial": initial_receipt, "final": final_receipt},
        }
        return {"reference.jsonl": data, "reference_manifest.json": json_bytes(manifest)}

    def build_export(self, reference):
        with self.operation():
            basis = self.peer_basis()
            require(not self.journal.latest("REFERENCE_EXPORTED", basis=basis), "Reference export already exists")
            files = self.export_artifacts(reference, basis)
            return self.append("REFERENCE_EXPORTED", {"basis": basis, "eligibility_review": reference}, files)

    def verify_export(self):
        with self.operation():
            basis = self.peer_basis()
            event = self.journal.latest("REFERENCE_EXPORTED", basis=basis)
            require(event is not None, "No reference export exists for the active evaluator locks")
            files = self.export_artifacts(event["details"]["eligibility_review"], basis)
            require(all(self.journal.artifact(event, name) == data for name, data in files.items()),
                    "Reference export differs from current locked provenance")
            return read_json(files["reference_manifest.json"])
