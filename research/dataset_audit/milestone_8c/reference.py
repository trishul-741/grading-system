"""Independent validation of the exact Milestone 8B v1 export contract."""

from ..milestone_8b.adjudication import ELIGIBILITY_POLICY
from ..milestone_8b.approvals import matches, object_fields
from ..milestone_8b.contracts import REVISION, packets, validator
from ..milestone_8b.storage import read_json, require, sha

LABELS = ("A", "B", "C")
PEER_FIELDS = ("label", "rationale", "line_references", "status", "annotation_version")
RECEIPTS = ("E1", "E2", "initial", "final")
MANIFEST_FIELDS = {
    "version", "file", "sha256", "record_count", "eligible_records", "unresolved_records",
    "policy", "policy_evidence_sha256", "packet_manifest_sha256", "dataset_revision",
    "protocol_version", "rubric_version", "lock_receipt_ids",
}
ROW_FIELDS = {
    "annotation_id", "criterion_name", "agreement_status", "final_reference_label",
    "final_adjudication_status", "unresolved", "eligible", "adjudicator_initial_label",
    "adjudicator_initial_status", "resolution_reasoning", "protocol_version", "rubric_version",
    "dataset_revision", "lock_receipt_ids",
    *(f"{role}_{field}" for role in ("E1", "E2") for field in PEER_FIELDS),
}


def version_matches(record):
    return (record["dataset_revision"], record["protocol_version"], record["rubric_version"]) == (
        REVISION, packets.PROTOCOL, packets.RUBRIC_VERSION,
    )


def is_sha(value):
    return matches(value, r"[a-f0-9]{64}")


def validate_manifest(data, raw, packet_digest):
    require(raw is not None, "8B reference manifest is missing")
    manifest = read_json(raw)
    require(object_fields(manifest, MANIFEST_FIELDS) and type(manifest["version"]) is int
            and manifest["version"] == 1 and manifest["file"] == "reference.jsonl",
            "8B reference manifest schema is invalid")
    require(version_matches(manifest), "8B manifest revision, protocol or rubric version differs")
    require(is_sha(packet_digest) and manifest["packet_manifest_sha256"] == packet_digest,
            "8B manifest points to a different frozen packet scope")
    require(data is not None, "8B reference JSONL is missing")
    require(manifest["sha256"] == sha(data), "8B reference JSONL checksum differs from the manifest")
    require(manifest["policy"] == ELIGIBILITY_POLICY and is_sha(manifest["policy_evidence_sha256"]),
            "8B eligibility policy or evidence digest is invalid")
    ids = manifest["lock_receipt_ids"]
    require(object_fields(ids, RECEIPTS) and all(is_sha(ids[role]) for role in ("E1", "E2"))
            and (all(ids[k] is None for k in ("initial", "final"))
                 or all(is_sha(ids[k]) for k in ("initial", "final"))),
            "8B manifest has missing or invalid lock receipt references")
    receipt_ids = [value for value in ids.values() if value is not None]
    require(len(receipt_ids) == len(set(receipt_ids)), "8B manifest repeats a lock receipt ID")
    return manifest


def valid_rating(status, label):
    return ((status == "COMPLETED" and label in LABELS)
            or (status == "NOT_RATEABLE" and label is None))


def validate_peer(row, role, limit):
    label, rationale, refs, status, version = (row[f"{role}_{field}"] for field in PEER_FIELDS)
    require(valid_rating(status, label), f"8B {role} category and rateability are inconsistent")
    require(isinstance(rationale, str) and rationale.strip() and len(rationale) <= 4000,
            f"8B {role} rationale is missing or invalid")
    require(isinstance(refs, str) and (
        (status == "NOT_RATEABLE" and not refs) or validator.valid_lines(refs, limit)
    ), f"8B {role} line references are invalid")
    require(validator.positive_version(version), f"8B {role} annotation version is invalid")


def validate_outcome(row, locks):
    equal = (row["E1_status"] == row["E2_status"] == "COMPLETED" and row["E1_label"] == row["E2_label"])
    outcome = row["final_adjudication_status"]
    label = row["final_reference_label"]
    require(row["agreement_status"] == ("AGREEMENT" if equal else "DISAGREEMENT"),
            "8B comparison differs from the independent peer labels")
    require(row["eligible"] is (outcome != "UNRESOLVED") and row["unresolved"] is (outcome == "UNRESOLVED"),
            "8B eligibility and unresolved flags differ from the outcome")
    expected_locks = {**locks, "initial": None, "final": None} if equal else locks
    require(row["lock_receipt_ids"] == expected_locks, "8B row lock receipt references differ from the manifest basis")
    initial_status, initial_label, reasoning = (row[k] for k in (
        "adjudicator_initial_status", "adjudicator_initial_label", "resolution_reasoning",
    ))
    if equal:
        require(outcome == "AGREEMENT" and label == row["E1_label"]
                and initial_status is None and initial_label is None and reasoning is None,
                "8B agreed reference label or adjudication metadata is invalid")
    else:
        require(locks["initial"] is not None and locks["final"] is not None
                and valid_rating(initial_status, initial_label)
                and isinstance(reasoning, str) and reasoning.strip(), "8B dispute lacks complete adjudication")
        require((outcome == "ADJUDICATED" and label in LABELS) or (outcome == "UNRESOLVED" and label is None),
                "8B disputed reference outcome or label is invalid")
    return equal


def validate_reference(data, manifest_bytes, context, packet_digest):
    """Verify all 300 exact keys and every field before exposing rows to analysis."""
    manifest = validate_manifest(data, manifest_bytes, packet_digest)
    ids, criteria = context["ids"], context["criteria"]
    require(len(ids) == 50 and len(criteria) == len(set(criteria)) == 6
            and all(matches(aid, r"AN-[a-f0-9]{24}") and type(limit) is int and limit > 0
                    for aid, limit in ids.items()), "8A frozen source or criterion context is invalid")
    expected = {(aid, name) for aid in ids for name in criteria}
    lines = data.split(b"\n")
    require(lines and lines[-1] == b"" and all(lines[:-1]), "8B reference JSONL has incomplete or blank records")
    rows, seen, disputes = [], set(), 0
    locks = manifest["lock_receipt_ids"]
    for raw in lines[:-1]:
        row = read_json(raw)
        require(object_fields(row, ROW_FIELDS), "8B reference row has missing or unexpected fields")
        aid, name = row["annotation_id"], row["criterion_name"]
        require(isinstance(aid, str) and isinstance(name, str) and (aid, name) in expected,
                "8B reference contains an unexpected opaque ID or criterion")
        require((aid, name) not in seen, "8B reference contains a duplicate criterion record")
        seen.add((aid, name))
        require(version_matches(row), "8B row revision, protocol or rubric version differs")
        for role in ("E1", "E2"):
            validate_peer(row, role, ids[aid])
        disputes += not validate_outcome(row, locks)
        rows.append(row)
    require(seen == expected, "8B reference is missing one or more frozen criterion records")
    require((locks["initial"] is not None) == bool(disputes), "8B adjudication receipt scope differs from dispute coverage")
    for key, count in (
        ("record_count", len(rows)), ("eligible_records", sum(r["eligible"] for r in rows)),
        ("unresolved_records", sum(r["unresolved"] for r in rows)),
    ):
        require(type(manifest[key]) is int and manifest[key] == count, f"8B manifest {key} does not match the rows")
    return manifest, rows
