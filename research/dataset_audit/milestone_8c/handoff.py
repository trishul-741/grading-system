"""Consume the canonical 8B journal and bind 8C review to exact evidence."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sys

from ..milestone_8b.adjudication import Workflow
from ..milestone_8b.approvals import check_evidence, matches, object_fields
from ..milestone_8b.contracts import AUDIT_ROOT, PACKET_ROOT, REVISION, WORK_ROOT, packets, validator
from ..milestone_8b.storage import private_path, read_bytes, read_json, require, restricted_root, sha
from ..milestone_8b.workflow import PEERS, parse_csv
from .reference import validate_reference

PRIVATE_ROOT = PACKET_ROOT / "milestone_8c"
PLAN_PATH = Path(__file__).with_name("MILESTONE-8C-ANALYSIS-PLAN.md")
PLAN_ID = "8c-v1-mutually-rateable-unweighted"


@dataclass(frozen=True)
class Snapshot:
    rows: tuple
    criteria: tuple
    manifest: dict
    scope: dict
    exported_at: str


def verify_frozen_packets(workflow):
    # The frozen 8A script imports its audit siblings lazily.
    sys.path.insert(0, str(AUDIT_ROOT))
    try:
        pilot = packets.load_pilot()
    finally:
        sys.path.pop(0)
    manifest = workflow.manifest
    require(pilot["revision"] == REVISION and pilot["question"] == manifest["question"]
            and pilot["rubric"] == manifest["rubric"] and pilot["input_hashes"] == manifest["input_hashes"]
            and sorted(r["source_sha256"] for r in pilot["sources"]) == sorted(
                r["source_sha256"] for r in manifest["source_metadata"].values()),
            "8A frozen pilot and packet provenance differ")


def verify_phase(workflow, lock, *, after=0, previous_rows=(), previous_time=None):
    """Recheck transfer evidence and return the validated lock snapshot."""
    receipt = workflow.verify_receipt(lock)
    details = lock["details"]
    role, phase, basis = details["role"], details["phase"], details["basis"]
    received = workflow.event(details["intake_id"], "SUBMISSION_RECEIVED")
    release = workflow.active_release(phase, basis)
    stage = workflow.event(release["details"]["stage_id"], "PACKET_STAGED")
    require(after < stage["sequence"] < release["sequence"] < received["sequence"] < lock["sequence"]
            and release["event_id"] == details["release_id"]
            and stage["files"].get("handoff.zip") == release["details"]["bundle_sha256"]
            and all(stage["details"][k] == release["details"][k] for k in (
                "basis", "role", "phase", "participant_id", "approval_fingerprint",
            )), "8B staged handoff or lock order is inconsistent")
    participant = {"role": role, "participant_id": workflow.participant(role),
                   "channel_id": workflow.approval["channel_id"]}
    handed_off = workflow.manual_evidence(release["details"]["recipient_confirmation"], {
        **participant, "kind": "RECIPIENT_CONFIRMATION", "stage_id": stage["event_id"],
        "bundle_sha256": stage["files"]["handoff.zip"],
    }, stage["timestamp_utc"])
    intake_at = workflow.manual_evidence(details["evidence"], {
        **participant, "kind": "SUBMISSION_ORIGIN", "release_id": release["event_id"],
        "submission_sha256": receipt["submission_sha256"],
    }, handed_off)
    require(handed_off == release["details"]["release_timestamp_utc"] and intake_at == details["received_at_utc"]
            and validator.utc(handed_off) <= validator.utc(release["timestamp_utc"])
            and validator.utc(intake_at) <= validator.utc(received["timestamp_utc"])
            <= validator.utc(lock["timestamp_utc"]), "8B transfer timestamps do not match the locked provenance")
    fields, rows = parse_csv(workflow.journal.artifact(lock, "submission.csv"))
    previous = {(row.get("annotation_id"), row.get("criterion_name")): row for row in previous_rows}
    changed = [row for row in rows if row != previous.get((row.get("annotation_id"), row.get("criterion_name")))]
    lower = validator.utc(handed_off)
    if previous_time:
        lower = max(lower, validator.utc(previous_time))
    upper = validator.utc(intake_at)
    times = [validator.utc(row.get("timestamp_utc")) for row in changed]
    require(times and all(when is not None and lower <= when <= upper for when in times),
            "8B annotation timestamps or changed records are inconsistent with the handoff or correction lock")
    return receipt, fields, rows


def reconstruct(workflow):
    """Verify the active export within an already locked, approved 8B operation."""
    basis = workflow.peer_basis()
    event = workflow.journal.latest("REFERENCE_EXPORTED", basis=basis)
    require(event is not None, "8B reference export is missing for the current peer locks")
    require(event["details"]["approval_fingerprint"] == workflow.approval["fingerprint"],
            "8B export does not match the verified approval scope")
    reference = event["details"]["eligibility_review"]
    workflow.reviewed_policy(reference)
    policy = read_json(check_evidence(workflow.root, reference))
    require(validator.utc(policy["approved_at_utc"]) <= validator.utc(event["timestamp_utc"]),
            "8B eligibility review postdates the export")

    latest = {}
    for role in PEERS:
        history = []
        previous_at = None
        for lock in workflow.prior_locks(role):
            receipt, fields, rows = verify_phase(workflow, lock, previous_rows=history[-1] if history else (),
                                                 previous_time=previous_at)
            require(lock["sequence"] < event["sequence"], "8B export precedes a peer lock")
            if history:
                intake = workflow.event(receipt["intake_id"], "SUBMISSION_RECEIVED")
                reason = read_json(workflow.journal.artifact(intake, "correction.json"))
                require(object_fields(reason, {"reason"}) and isinstance(reason["reason"], str)
                        and reason["reason"].strip(), "8B correction lacks a documented reason")
            require(validator.validate_records(rows, role, workflow.context, fields=fields,
                                               history=history)["validation_status"] == "VALID",
                    f"8B {role} lock has invalid annotation coverage or supersession")
            history.append(rows)
            previous_at = receipt["locked_at_utc"]
        latest[role] = history[-1]

    _, _, disputes = validator.comparison(latest["E1"], latest["E2"])
    if disputes:
        initial = workflow.latest_lock("initial", basis)
        final = workflow.latest_lock("final", basis)
        require(initial is not None and final is not None and final["sequence"] < event["sequence"],
                "8B adjudication is incomplete for the current peer locks")
        peer_sequence = max(workflow.event(lock_id, "SUBMISSION_LOCKED")["sequence"] for lock_id in basis.values())
        verify_phase(workflow, initial, after=peer_sequence)
        verify_phase(workflow, final, after=initial["sequence"])

    data = workflow.journal.artifact(event, "reference.jsonl")
    manifest_bytes = workflow.journal.artifact(event, "reference_manifest.json")
    manifest, rows = validate_reference(data, manifest_bytes, workflow.context, workflow.manifest["manifest_sha256"])
    require(manifest["policy_evidence_sha256"] == reference["sha256"],
            "8B export and approved eligibility evidence do not match")
    expected = workflow.export_artifacts(reference, basis)
    require(expected == {"reference.jsonl": data, "reference_manifest.json": manifest_bytes},
            "8B export differs from the independently revalidated lock and adjudication basis")
    scope = {
        "export_event_id": event["event_id"], "input_export_sha256": sha(data),
        "input_manifest_sha256": sha(manifest_bytes), "packet_manifest_sha256": manifest["packet_manifest_sha256"],
        "policy_evidence_sha256": manifest["policy_evidence_sha256"],
    }
    return Snapshot(tuple(rows), tuple(workflow.context["criteria"]), manifest, scope, event["timestamp_utc"])


def review(root, kind, scope, *, now, not_before):
    path = private_path(root, f"approvals/{kind}.json")
    require(path.is_file(), f"8C {kind} evidence is missing")
    data = read_bytes(path)
    document = read_json(data)
    require(object_fields(document, {"kind", "scope", "reviewer_ref", "approved_at_utc", "evidence"})
            and document["kind"] == kind and document["scope"] == scope
            and matches(document["reviewer_ref"], r"person-[a-z0-9-]{1,64}"),
            f"8C {kind} has an invalid schema, reviewer or scope")
    when = validator.utc(document["approved_at_utc"])
    require(when is not None and validator.utc(not_before) <= when <= validator.utc(now),
            f"8C {kind} timestamp is outside the verified review window")
    evidence = check_evidence(root, document["evidence"])
    require(sha(evidence) != sha(data), f"8C {kind} needs separate supporting evidence")
    return sha(data), document["approved_at_utc"]


def initialize_workspace():
    restricted_root(PACKET_ROOT)
    root = private_path(PACKET_ROOT, PRIVATE_ROOT.name)
    root.mkdir(mode=0o700, exist_ok=True)
    restricted_root(root, initialize=True, inspect_tree=True)
    for name in ("approvals/evidence", "runs", "staging"):
        private_path(root, name).mkdir(parents=True, exist_ok=True)


@contextmanager
def live_handoff():
    workflow = Workflow()
    require(private_path(WORK_ROOT, ".workflow-mutex").is_file(),
            "8B private journal is unavailable or incomplete")
    # The 8B mutex already exists. This path only reads the journal and evidence.
    with workflow.operation(gated=False) as blockers:
        require(not blockers and workflow.approval is not None, "8B research approval is pending or invalid")
        require(workflow.journal.latest("REFERENCE_EXPORTED"), "8B reference export has not been committed")
        verify_frozen_packets(workflow)
        snapshot = reconstruct(workflow)
        require(PRIVATE_ROOT.is_dir(), "8C restricted handoff workspace is missing")
        restricted_root(private_path(PACKET_ROOT, PRIVATE_ROOT.name), inspect_tree=True)
        handoff_digest, handoff_at = review(PRIVATE_ROOT, "handoff-review", snapshot.scope,
                                            now=workflow.now, not_before=snapshot.exported_at)
        yield snapshot, handoff_digest, handoff_at, workflow.now


def reviewed_plan(snapshot, handoff_digest, handoff_at, now):
    plan_sha = sha(PLAN_PATH.read_bytes())
    # A plan may be reviewed before the 8B export, with analysis application
    # explicitly bound here to this authorized handoff.
    digest, approved_at = review(PRIVATE_ROOT, "plan-review", {
        **snapshot.scope, "handoff_review_sha256": handoff_digest, "plan_id": PLAN_ID, "plan_sha256": plan_sha,
    }, now=now, not_before=handoff_at)
    return plan_sha, digest, approved_at
