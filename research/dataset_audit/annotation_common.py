"""Local Milestone 8A contracts and integrity helpers; no backend or network."""
from __future__ import annotations
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess

from inspect_dataset import ROOT, canonical, digest, file_digest

STATUS = "PREPARED_PENDING_RESEARCH_APPROVAL"
PROTOCOL = "1.2"
RUBRIC_VERSION = "frozen-original-rubric-v1"
PACKET_VERSION = "8A-v1"
PROBLEM = "541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736"
RUBRIC_HASH = "83587903994d269b8ac285a53fb588216432ad85167a8a92d5a629155574ab68"
EVAL_FIELDS = ["annotation_id", "evaluator_pseudonym", "criterion_name", "categorical_label",
    "annotation_status", "rationale", "source_line_references", "protocol_version", "rubric_version",
    "annotation_version", "supersedes_annotation_id", "timestamp_utc"]
ADJ_FIELDS = ["annotation_id", "criterion_name", "E1_label", "E2_label", "adjudicator_initial_label",
    "adjudication_status", "final_resolution", "reasoning", "adjudicator_pseudonym",
    "E1_annotation_version", "E2_annotation_version", "adjudicator_annotation_version", "timestamp_utc"]


def csv_bytes(rows, fields):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def read_csv(path):
    path = Path(path)
    if path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Annotation CSV exceeds five MiB")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)):
            raise ValueError("Duplicate CSV headers")
        rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError("Malformed CSV row width")
    return fields, rows


def secure_directory(path):
    """Current coordinator account + SYSTEM on Windows; owner-only on POSIX."""
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.chmod(0o700)
        return "POSIX owner-only directory (0700)"
    identity = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, check=True)
    sid = re.search(r'S-1-[0-9-]+', identity.stdout.decode("utf-8", errors="replace"))
    if sid is None:
        raise PermissionError("Cannot identify coordinator account for local ACL")
    result = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r",
                             "*" + sid[0] + ":(OI)(CI)F", "*S-1-5-18:(OI)(CI)F"], capture_output=True)
    if result.returncode:
        raise PermissionError("Private directory ACL could not be restricted")
    return "Windows ACL: inherited access removed; current coordinator and SYSTEM only"


def load_pilot(root=ROOT):
    from prepare_review import REVISION, inspect_group, load_inputs, RATING_FIELDS
    root = Path(root).resolve()
    manifest, problems, old_hashes = load_inputs(root)
    # The actual v1.1 verification files are at root; do not move or rewrite them.
    verification_path = root / "verification_v1_1.json"
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    for name, expected in verification["artifact_sha256"].items():
        if file_digest(root / "reports" / name) != expected:
            raise ValueError("v1.1 artifact integrity mismatch")
    if file_digest(root / "prepare_review.py") != verification["utility_sha256"]:
        raise ValueError("v1.1 code integrity mismatch")
    if file_digest(root / "problem_reviews.json") != verification["desk_review_sha256"]:
        raise ValueError("v1.1 desk-review integrity mismatch")
    frozen = json.loads((root / "reports/pilot_rubric.json").read_text(encoding="utf-8"))
    expected = frozen.pop("rubric_sha256")
    if expected != RUBRIC_HASH or digest(canonical(frozen)) != expected or frozen["problem_sha256"] != PROBLEM:
        raise ValueError("Frozen rubric differs from specified pilot")
    criteria = frozen["criteria"]
    if len(criteria) != 6 or len({c["criterion"] for c in criteria}) != 6:
        raise ValueError("Pilot must have six unique original criteria")
    if any(c["active_labels"] != ["A", "B", "C"] or c["No of Ratings"] != 3 or c["Rating D"] != "0" for c in criteria):
        raise ValueError("Active/inactive rubric labels changed")
    # Strip all provenance identifiers while preserving every original rubric value.
    public_rubric = {"criteria": [{"criterion": c["criterion"], **{k: c[k] for k in RATING_FIELDS},
                                  "active_labels": c["active_labels"]} for c in criteria]}
    fields, sample = read_csv(root / "reports/pilot_sample_manifest.csv")
    if len(sample) != 50 or len({r["source_sha256"] for r in sample}) != 50:
        raise ValueError("Pilot requires exactly fifty unique source hashes")
    groups = {g["submission_id"]:g for g in problems[PROBLEM]["groups"]}
    selected = []
    for entry in sample:
        group = groups[entry["submission_id"]]
        checks = inspect_group(group, [c["criterion"] for c in criteria])
        if (not checks["strict"] or group["source_sha256"] != entry["source_sha256"]
            or digest(group["source"]) != entry["source_sha256"] or entry["problem_sha256"] != PROBLEM
            or json.loads(entry["original_row_refs"]) != group["refs"]
            or json.loads(entry["original_categorical_labels"]) != checks["labels"]
            or entry["dataset_revision"] != REVISION or entry["rubric_sha256"] != RUBRIC_HASH
            or json.loads(entry["original_splits"]) != ["train"]):
            raise ValueError("Selected source/label/reference integrity mismatch")
        for c in criteria:
            if checks["definitions"][c["criterion"]] != {k:c[k] for k in RATING_FIELDS}:
                raise ValueError("Original selected rubric definition mismatch")
        if problems[PROBLEM]["question"] != frozen["Question"] or digest(frozen["Question"]) != PROBLEM:
            raise ValueError("Original question mismatch")
        selected.append({**entry, "source": group["source"]})
    protected = [root/"raw/manifest.json", root/"raw/records.jsonl", root/"verification.json", verification_path,
        root/"inspect_dataset.py", root/"prepare_review.py", root/"problem_reviews.json",
        root/"README.md", root/"README-v1.1.md", root/"VERIFICATION.md", root/"VERIFICATION-v1.1.md",
        *(root/"raw/upstream").rglob("*"), *(root/"reports"/n for n in old_hashes if not n.startswith("raw/")),
        *(root/"reports"/n for n in verification["artifact_sha256"])]
    preserved = {str(p.relative_to(root)):file_digest(p) for p in protected if p.is_file()}
    return {"question": frozen["Question"], "rubric": public_rubric, "criteria": [c["criterion"] for c in criteria],
            "sources": selected, "revision": REVISION, "input_hashes": preserved}


def evaluator_template(ids, role, criteria):
    return [{"annotation_id": aid, "evaluator_pseudonym": role, "criterion_name": criterion,
             "categorical_label": "", "annotation_status": "", "rationale": "", "source_line_references": "",
             "protocol_version": PROTOCOL, "rubric_version": RUBRIC_VERSION, "annotation_version": "1",
             "supersedes_annotation_id": "", "timestamp_utc": ""} for aid in ids for criterion in criteria]


def verify_package(private):
    private = Path(private).resolve()
    manifest = json.loads((private / "packet_manifest.json").read_text(encoding="utf-8"))
    signature = manifest.pop("manifest_sha256")
    if digest(canonical(manifest)) != signature:
        raise ValueError("Packet manifest integrity mismatch")
    manifest["manifest_sha256"] = signature
    if manifest["status"] != STATUS or manifest["authorized_for_distribution"] is not False:
        raise ValueError("Preparation package approval state is invalid")
    ids = set(manifest["source_metadata"])
    if len(ids) != 50:
        raise ValueError("Expected fifty opaque IDs")
    for role in ("E1", "E2"):
        packets = manifest["packets"][role]
        if len(packets) != 50 or {p["annotation_id"] for p in packets} != ids:
            raise ValueError("Evaluator source set mismatch")
        if len(list((private/role).iterdir())) != 50:
            raise ValueError("Unexpected evaluator files")
        for index, entry in enumerate(packets, 1):
            path = (private / entry["path"]).resolve()
            if not path.is_relative_to(private/role) or path.is_symlink() or entry["position"] != index:
                raise ValueError("Unsafe packet location/order")
            if file_digest(path) != entry["file_sha256"]:
                raise ValueError("Packet checksum mismatch")
            packet = json.loads(path.read_text(encoding="utf-8"))
            if set(packet) != {"annotation_id", "question", "rubric", "source"}:
                raise ValueError("Evaluator packet contains unexpected metadata")
            aid = entry["annotation_id"]
            if (packet["annotation_id"] != aid or packet["question"] != manifest["question"]
                or packet["rubric"] != manifest["rubric"]
                or digest(packet["source"]) != manifest["source_metadata"][aid]["source_sha256"]):
                raise ValueError("Evaluator content integrity mismatch")
    if [p["annotation_id"] for p in manifest["packets"]["E1"]] == [p["annotation_id"] for p in manifest["packets"]["E2"]]:
        raise ValueError("Evaluator presentation orders must differ")
    for name, expected in manifest["private_file_sha256"].items():
        path = (private/name).resolve()
        if not path.is_relative_to(private) or file_digest(path) != expected:
            raise ValueError("Coordinator/template integrity mismatch")
    return manifest


def context_from_manifest(manifest):
    return {"criteria": [c["criterion"] for c in manifest["rubric"]["criteria"]],
            "ids": {aid: data["line_count"] for aid,data in manifest["source_metadata"].items()},
            "protocol_version": PROTOCOL, "rubric_version": RUBRIC_VERSION}
