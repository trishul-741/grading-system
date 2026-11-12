"""Approval-gated release, submission validation and exact-byte locking."""

from contextlib import contextmanager
import csv
import io
from pathlib import Path
import zipfile

from .approvals import (
    APPROVED, PENDING, approval_state, check_evidence, initial_register, initial_registry,
    matches, object_fields,
)
from .contracts import PACKET_ROOT, REVISION, WORK_ROOT, packets, validator
from .storage import (
    Journal, WorkflowError, json_bytes, local_account, private_path, read_bytes, read_json,
    require, restricted_root, sha, utc_now, write_new,
)

PEERS = ("E1", "E2")
SUBMISSION_ROLES = {"E1": "E1", "E2": "E2", "initial": "ADJ", "final": "ADJ"}
MAX_CSV = 5 * 1024 * 1024
INSTRUCTIONS = b"""Review the frozen question, rubric and original source statically.
Use only A, B or C for COMPLETED. Provide a rationale and original source lines.
Use NOT_RATEABLE with a blank label and an explanation when evidence is insufficient.
Keep the template fields, role and versions. Record UTC ISO 8601 timestamps.
Keep the approved material private. Use the assigned secure channel for return.
Do not run the source, search for solutions, use a model, or consult other ratings.
"""


def parse_csv(data):
    require(len(data) <= MAX_CSV, "Annotation CSV exceeds five MiB")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        fields = reader.fieldnames or []
        rows = list(reader)
    except (csv.Error, UnicodeError):
        raise WorkflowError("Invalid annotation CSV encoding or syntax") from None
    require(len(fields) == len(set(fields)) and all(
        None not in row and None not in row.values() for row in rows
    ), "Duplicate CSV headers or malformed record widths")
    return fields, rows


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            # Explicit, fixed metadata avoids leaking filesystem times or owner.
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


class Workflow:
    def __init__(self, packet_root=PACKET_ROOT, root=WORK_ROOT, *, clock=utc_now):
        self.packet_root = Path(packet_root).absolute()
        self.root = Path(root).absolute()
        self.clock = clock
        self.journal = Journal(self.root)

    def verify_packets(self):
        if self.packet_root == PACKET_ROOT:
            restricted_root(self.packet_root, inspect_tree=True)
        manifest = packets.verify_package(self.packet_root)
        require(manifest["protocol_version"] == packets.PROTOCOL
                and manifest["rubric_version"] == packets.RUBRIC_VERSION
                and manifest["packet_version"] == packets.PACKET_VERSION
                and manifest["original_rubric_checksum"] == packets.RUBRIC_HASH
                and len(manifest["rubric"]["criteria"]) == 6
                and all(c["active_labels"] == ["A", "B", "C"] and c["Rating D"] == "0"
                        for c in manifest["rubric"]["criteria"]), "Frozen packet contract mismatch")
        if self.packet_root == PACKET_ROOT:
            require(packets.digest(manifest["question"]) == packets.PROBLEM,
                    "Frozen problem checksum mismatch")
        return manifest

    def initialize(self):
        manifest = self.verify_packets()
        require(self.root == self.root.resolve(), "Workspace root must not redirect")
        if not self.root.exists():
            self.root.mkdir(mode=0o700)
        restricted_root(self.root, initialize=True)
        for folder in ("audit", "staging", "approvals/evidence", "inbox/E1", "inbox/E2", "inbox/ADJ"):
            private_path(self.root, folder).mkdir(parents=True, exist_ok=True)
        with self.journal.transaction():
            templates = {
                "register": initial_register(manifest["manifest_sha256"]),
                "registry": initial_registry(),
            }
            for name, document in templates.items():
                path = private_path(self.root, f"approvals/{name}.json")
                if not path.exists() and not self.journal.events:
                    write_new(path, json_bytes(document))
            if not self.journal.events:
                self.journal.append("APPROVAL_REGISTER_CREATED", self.clock(), None,
                                    {"packet_manifest_sha256": manifest["manifest_sha256"]}, outcome=PENDING)

    @contextmanager
    def operation(self, *, gated=True):
        require(self.root == self.root.resolve(), "Workspace root must not redirect")
        with self.journal.transaction():
            self.manifest = self.verify_packets()
            initial = self.journal.latest("APPROVAL_REGISTER_CREATED")
            require(initial is not None and initial["details"]["packet_manifest_sha256"] == self.manifest["manifest_sha256"],
                    "Frozen packet package differs from the initialized workflow")
            self.context = packets.context_from_manifest(self.manifest)
            self.now = self.clock()
            now = validator.utc(self.now)
            require(now is not None, "Invalid coordinator clock")
            self.approval, blockers = approval_state(self.root, self.manifest, now, local_account())
            registered = self.journal.latest("APPROVAL_REGISTER_RECORDED")
            staged = self.journal.latest("PACKET_STAGED")
            if self.approval and staged and staged["details"]["approval_fingerprint"] != self.approval["fingerprint"]:
                self.approval = None
                blockers.append("EXECUTION_SCOPE_CHANGED_RESEARCH_REVIEW_REQUIRED")
            if self.approval and (not registered or registered["outcome"] != APPROVED
                                  or registered["details"]["fingerprint"] != self.approval["fingerprint"]):
                blockers.append("APPROVAL_EVIDENCE_HAS_NOT_BEEN_RECORDED")
            if gated:
                require(not blockers and self.approval, "Annotation release is blocked by the approval gate")
            yield blockers

    def status(self):
        with self.operation(gated=False) as blockers:
            locks = {role: self.latest_lock(role) for role in PEERS}
            basis = {role: lock["event_id"] for role, lock in locks.items()} if all(locks.values()) else None
            completion = {}
            for phase in SUBMISSION_ROLES:
                phase_basis = None if phase in PEERS else basis
                if self.latest_lock(phase, phase_basis):
                    completion[phase] = "LOCKED"
                elif self.journal.latest("SUBMISSION_RECEIVED", phase=phase, basis=phase_basis):
                    completion[phase] = "RECEIVED"
                else:
                    completion[phase] = "NOT_STARTED"
            return {"status": PENDING if blockers else APPROVED,
                    "annotation_release_authorized": not blockers, "blockers": blockers,
                    "submission_completion": completion}

    def scope_digest(self):
        """Provide the hash an authorized coordinator must place in final evidence."""
        from .approvals import authorization_scope
        with self.operation(gated=False):
            register = read_json(read_bytes(private_path(self.root, "approvals/register.json")))
            registry = read_json(read_bytes(private_path(self.root, "approvals/registry.json")))
            return authorization_scope(register, registry)

    def record_approvals(self):
        with self.operation(gated=False) as blockers:
            result = APPROVED if self.approval else PENDING
            details = {"packet_manifest_sha256": self.manifest["manifest_sha256"], "blockers": blockers}
            files = {}
            if self.approval:
                details.update(fingerprint=self.approval["fingerprint"],
                               authorization_scope_sha256=self.approval["scope_sha256"], blockers=[])
                files["reviewed_register.json"] = json_bytes(self.approval["documents"]["register"])
                files["reviewed_registry.json"] = json_bytes(self.approval["documents"]["registry"])
            self.journal.append("APPROVAL_REGISTER_RECORDED", self.now,
                                self.approval["coordinator_id"] if self.approval else None, details, files, outcome=result)
            return result

    def append(self, kind, details, files=None, outcome="OK"):
        return self.journal.append(kind, self.now, self.approval["coordinator_id"],
                                   {**details, "approval_fingerprint": self.approval["fingerprint"]}, files, outcome)

    def participant(self, role):
        return self.approval["people"][role]["participant_id"]

    def manual_evidence(self, reference, expected, not_before):
        proof = read_json(check_evidence(self.root, reference))
        require(object_fields(proof, {*expected, "confirmed_at_utc"})
                and all(proof[k] == v for k, v in expected.items()), "Manual confirmation scope mismatch")
        when = validator.utc(proof["confirmed_at_utc"])
        require(when is not None and validator.utc(not_before) <= when <= validator.utc(self.now),
                "Manual confirmation timestamp is invalid")
        return proof["confirmed_at_utc"]

    def packet_files(self, role, selected=None):
        result = {}
        for entry in self.manifest["packets"][role]:
            if selected is None or entry["annotation_id"] in selected:
                data = read_bytes(private_path(self.packet_root, entry["path"]))
                require(sha(data) == entry["file_sha256"], "Packet bytes changed during staging")
                result[Path(entry["path"]).name] = data
        return result

    def stage_bundle(self, role, phase, files, basis=None):
        recipient = self.participant(role)
        require(not self.journal.latest("PACKET_STAGED", role=role, phase=phase, basis=basis,
                                       participant_id=recipient), "This packet has already been staged")
        packet_count = sum(name.endswith(".json") for name in files) if phase != "peer-review" else 0
        if phase in {"evaluation", "independent"}:
            files = {**files, "instructions.txt": INSTRUCTIONS, "interpretation_memo.txt": self.approval["memo"]}
        bundle = zip_bytes(files)
        manifest = {
            "role": role, "phase": phase, "participant_id": recipient, "basis": basis,
            "packet_version": packets.PACKET_VERSION, "packet_count": packet_count,
            "packet_checksums": {n: sha(data) for n, data in files.items()}, "bundle_sha256": sha(bundle),
            "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION,
            "dataset_revision": REVISION, "authorization_reference": self.approval["authorization"],
            "coordinator_id": self.approval["coordinator_id"], "recipient_confirmation": None,
        }
        return self.append("PACKET_STAGED", manifest, {"handoff.zip": bundle})

    def stage_evaluator(self, role):
        require(role in PEERS, "Only E1 and E2 receive full evaluator packets")
        with self.operation():
            files = self.packet_files(role)
            name = f"evaluator_{role}_template.csv"
            data = read_bytes(private_path(self.packet_root, f"templates/{name}"))
            require(sha(data) == self.manifest["private_file_sha256"][f"templates/{name}"],
                    "Evaluator template changed during staging")
            files[name] = data
            return self.stage_bundle(role, "evaluation", files)

    def confirm_handoff(self, stage_id, evidence):
        with self.operation():
            stage = self.event(stage_id, "PACKET_STAGED")
            details = stage["details"]
            role = details["role"]
            require(details["participant_id"] == self.participant(role)
                    and details["approval_fingerprint"] == self.approval["fingerprint"],
                    "Handoff was staged for a different approval or participant")
            if details["phase"] != "evaluation":
                require(details["basis"] == self.peer_basis(), "Adjudicator handoff has a stale evaluator basis")
            require(not self.journal.latest("PACKET_RELEASED", stage_id=stage_id), "Handoff is already confirmed")
            when = self.manual_evidence(evidence, {
                "kind": "RECIPIENT_CONFIRMATION", "stage_id": stage_id, "role": role,
                "participant_id": self.participant(role), "bundle_sha256": details["bundle_sha256"],
                "channel_id": self.approval["channel_id"],
            }, stage["timestamp_utc"])
            return self.append("PACKET_RELEASED", {
                **details, "stage_id": stage_id, "release_timestamp_utc": when, "recipient_confirmation": evidence,
            })

    def event(self, event_id, kind):
        event = next((e for e in self.journal.events if e["event_id"] == event_id and e["event_type"] == kind), None)
        require(event is not None, "Required workflow event was not found")
        return event

    def latest_lock(self, phase, basis=None):
        return self.journal.latest("SUBMISSION_LOCKED", phase=phase, basis=basis)

    def peer_locks(self):
        locks = {role: self.latest_lock(role) for role in PEERS}
        require(all(locks.values()), "Both evaluator locks are required")
        for lock in locks.values():
            self.verify_receipt(lock)
        return locks

    def peer_basis(self):
        return {role: event["event_id"] for role, event in self.peer_locks().items()}

    def peer_rows(self, basis):
        return [parse_csv(self.journal.artifact(self.event(basis[role], "SUBMISSION_LOCKED"), "submission.csv"))[1]
                for role in PEERS]

    def active_release(self, phase, basis):
        role = SUBMISSION_ROLES[phase]
        packet_phase = {"initial": "independent", "final": "peer-review"}.get(phase, "evaluation")
        event = self.journal.latest("PACKET_RELEASED", role=role, phase=packet_phase, basis=basis,
                                    participant_id=self.participant(role))
        require(event is not None and event["details"]["approval_fingerprint"] == self.approval["fingerprint"],
                "Required verified recipient handoff is missing")
        return event

    def prior_locks(self, phase):
        chain = [e for e in self.journal.events
                 if e["event_type"] == "SUBMISSION_LOCKED" and e["details"]["phase"] == phase]
        previous = None
        for lock in chain:
            receipt = self.verify_receipt(lock)
            require(receipt["previous_lock_id"] == previous, "Lock correction chain is broken")
            previous = receipt["lock_id"]
        return chain

    def validate_snapshot(self, phase, data, basis, effective_at):
        fields, rows = parse_csv(data)
        role = SUBMISSION_ROLES[phase]
        if phase in PEERS:
            history = [parse_csv(self.journal.artifact(e, "submission.csv"))[1] for e in self.prior_locks(phase)]
            report = validator.validate_records(rows, role, self.context, fields=fields, history=history)
        else:
            e1, e2 = self.peer_rows(basis)
            _, _, disputes = validator.comparison(e1, e2)
            require(disputes, "No disputed criteria require adjudication")
            if phase == "initial":
                report = validator.validate_records(rows, role, self.context, fields=fields, expected=disputes)
            else:
                report = self.validate_resolution(fields, rows, basis, effective_at)
        return report, rows

    def submission_context(self, phase, previous_lock, reason):
        require(phase in SUBMISSION_ROLES, "Unsupported submission phase")
        basis = None if phase in PEERS else self.peer_basis()
        release = self.active_release(phase, basis)
        prior = self.latest_lock(phase, basis)
        if prior:
            require(phase in PEERS and not self.journal.latest("PACKET_STAGED", phase="peer-review"),
                    "Amendment requires research review after peer reveal or adjudication")
            require(previous_lock == prior["event_id"] and isinstance(reason, str)
                    and 0 < len(reason.strip()) <= 4000, "Correction requires the latest lock ID and a documented reason")
        else:
            require(previous_lock is None and reason is None, "Unexpected correction reference")
        return basis, release

    def submission_bytes(self, phase, filename):
        require(matches(filename, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.csv"), "Specify a CSV basename in the role inbox")
        return read_bytes(private_path(self.root, f"inbox/{SUBMISSION_ROLES[phase]}/{filename}"))

    def validate_submission(self, phase, filename, previous_lock=None, reason=None):
        with self.operation():
            basis, release = self.submission_context(phase, previous_lock, reason)
            data = self.submission_bytes(phase, filename)
            return self.check_submission(phase, data, basis, self.now, release, previous_lock)[0]

    def check_submission(self, phase, data, basis, confirmed, release, previous_lock):
        report, rows = self.validate_snapshot(phase, data, basis, confirmed)
        if report["validation_status"] != "VALID":
            return report, rows
        lower = validator.utc(release["details"]["release_timestamp_utc"])
        upper = validator.utc(confirmed)
        changed = rows
        if previous_lock:
            prior = self.event(previous_lock, "SUBMISSION_LOCKED")
            lower = max(lower, validator.utc(prior["timestamp_utc"]))
            _, old_rows = parse_csv(self.journal.artifact(prior, "submission.csv"))
            old = {(r["annotation_id"], r["criterion_name"]): r for r in old_rows}
            changed = [r for r in rows if r != old[(r["annotation_id"], r["criterion_name"])]]
        require(changed and all(lower <= validator.utc(row["timestamp_utc"]) <= upper for row in changed),
                "Submitted timestamps must follow handoff or prior lock and precede intake; corrections must change a record")
        return report, rows

    def receive(self, phase, filename, evidence, previous_lock=None, reason=None):
        with self.operation():
            basis, release = self.submission_context(phase, previous_lock, reason)
            role = SUBMISSION_ROLES[phase]
            data = self.submission_bytes(phase, filename)
            checksum = sha(data)
            confirmed = self.manual_evidence(evidence, {
                "kind": "SUBMISSION_ORIGIN", "release_id": release["event_id"], "role": role,
                "participant_id": self.participant(role), "submission_sha256": checksum,
                "channel_id": self.approval["channel_id"],
            }, release["details"]["release_timestamp_utc"])
            details = {"phase": phase, "role": role, "participant_id": self.participant(role), "basis": basis,
                       "submission_sha256": checksum, "received_at_utc": confirmed, "evidence": evidence,
                       "release_id": release["event_id"], "previous_lock_id": previous_lock}
            try:
                report, _ = self.check_submission(phase, data, basis, confirmed, release, previous_lock)
            except WorkflowError:
                self.append("VALIDATION_FAILED", details, outcome="INVALID")
                raise
            if report["validation_status"] != "VALID":
                self.append("VALIDATION_FAILED", details, {"validation.json": json_bytes(report)}, outcome="INVALID")
                return None, report
            require(not self.journal.latest("SUBMISSION_RECEIVED", phase=phase, basis=basis,
                                            submission_sha256=checksum, previous_lock_id=previous_lock),
                    "This exact submission was already received")
            files = {"submission.csv": data, "validation.json": json_bytes(report)}
            if reason:
                files["correction.json"] = json_bytes({"reason": reason})
            return self.append("SUBMISSION_RECEIVED", details, files, "VALID"), report

    def lock(self, intake_id):
        with self.operation():
            received = self.event(intake_id, "SUBMISSION_RECEIVED")
            details = received["details"]
            phase = details["phase"]
            require(not self.journal.latest("SUBMISSION_LOCKED", intake_id=intake_id), "Submission is already locked")
            reason = read_json(self.journal.artifact(received, "correction.json"))["reason"] if details["previous_lock_id"] else None
            basis, release = self.submission_context(phase, details["previous_lock_id"], reason)
            require(basis == details["basis"] and release["event_id"] == details["release_id"]
                    and self.participant(details["role"]) == details["participant_id"]
                    and details["approval_fingerprint"] == self.approval["fingerprint"], "Intake context has changed")
            data = self.journal.artifact(received, "submission.csv")
            report, rows = self.check_submission(
                phase, data, basis, details["received_at_utc"], release, details["previous_lock_id"],
            )
            require(report["validation_status"] == "VALID" and sha(data) == details["submission_sha256"],
                    "Submission no longer matches successful validation")
            require(validator.utc(received["timestamp_utc"]) <= validator.utc(self.now), "Lock predates intake")
            receipt = {
                "receipt_version": 1, "evaluator_role": details["role"], "participant_id": details["participant_id"],
                "phase": phase, "intake_id": intake_id, "submission_sha256": sha(data),
                "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION,
                "submission_timestamp_utc": details["received_at_utc"], "locked_at_utc": self.now,
                "record_count": len(rows), "validation_status": "VALID", "lock_status": "LOCKED",
                "previous_lock_id": (self.event(details["previous_lock_id"], "SUBMISSION_LOCKED")["details"]["receipt_id"]
                                     if details["previous_lock_id"] else None), "basis": basis,
            }
            receipt["lock_id"] = sha(json_bytes(receipt))
            event = self.append("SUBMISSION_LOCKED", {
                **details, "intake_id": intake_id, "receipt_id": receipt["lock_id"],
                "both_independent_submissions_locked": phase in PEERS and any(
                    self.latest_lock(peer) for peer in PEERS if peer != phase
                ),
            }, {"submission.csv": data, "receipt.json": json_bytes(receipt)})
            return event

    def verify_receipt(self, event):
        receipt = read_json(self.journal.artifact(event, "receipt.json"))
        details = event["details"]
        intake = self.event(details["intake_id"], "SUBMISSION_RECEIVED")
        release = self.event(details["release_id"], "PACKET_RELEASED")
        data = self.journal.artifact(event, "submission.csv")
        _, rows = parse_csv(data)
        header = {k: v for k, v in receipt.items() if k != "lock_id"}
        require(receipt["lock_id"] == details["receipt_id"] == sha(json_bytes(header))
                and receipt["submission_sha256"] == details["submission_sha256"] == sha(data)
                and intake["files"]["submission.csv"] == sha(data)
                and receipt["intake_id"] == intake["event_id"]
                and receipt["evaluator_role"] == details["role"] == SUBMISSION_ROLES[details["phase"]]
                and receipt["participant_id"] == details["participant_id"] == self.participant(details["role"])
                and all(details[key] == intake["details"][key] for key in intake["details"])
                and all(details[key] == release["details"][key] for key in ("role", "participant_id", "basis", "approval_fingerprint"))
                and release["sequence"] < intake["sequence"] < event["sequence"]
                and receipt["phase"] == details["phase"] and receipt["basis"] == details["basis"]
                and receipt["locked_at_utc"] == event["timestamp_utc"]
                and receipt["submission_timestamp_utc"] == details["received_at_utc"]
                and receipt["record_count"] == len(rows) and receipt["validation_status"] == "VALID"
                and receipt["lock_status"] == "LOCKED" and receipt["receipt_version"] == 1
                and receipt["protocol_version"] == packets.PROTOCOL and receipt["rubric_version"] == packets.RUBRIC_VERSION,
                "Lock receipt integrity failure")
        prev_event = details["previous_lock_id"]
        if prev_event:
            prev_receipt = self.event(prev_event, "SUBMISSION_LOCKED")["details"]["receipt_id"]
            require(receipt["previous_lock_id"] == prev_receipt, "Previous lock receipt mismatch")
        else:
            require(receipt["previous_lock_id"] is None, "Unexpected previous lock")
        return receipt

    def verify_lock(self, event_id):
        with self.operation():
            event = self.event(event_id, "SUBMISSION_LOCKED")
            if event["details"]["phase"] in PEERS:
                self.prior_locks(event["details"]["phase"])
            return self.verify_receipt(event)
