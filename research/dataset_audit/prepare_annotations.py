"""Prepare restricted local packets only. Never distribute, execute, or annotate."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets

from annotation_common import (ROOT, STATUS, PROTOCOL, RUBRIC_VERSION, PACKET_VERSION, PROBLEM, RUBRIC_HASH,
    EVAL_FIELDS, ADJ_FIELDS, canonical, digest, file_digest, csv_bytes, evaluator_template,
    load_pilot, secure_directory, verify_package, context_from_manifest)
from inspect_dataset import mask_code
from validate_annotations import validate_records


def privacy_flags(source):
    """Heuristic review of comments/literals; return locations, NEVER matched text."""
    code,_ = mask_code(source)
    comments_literals = "".join(char if code[i].isspace() else "\0" for i,char in enumerate(source))
    patterns = {
        "possible_email": r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b',
        "possible_contact_or_roll_number": r'(?<!\w)\+?\d[\d ()-]{8,}\d(?!\w)',
        "possible_person_or_student_identifier": r'\b(?:name|author|roll\s*(?:no|number)?|student\s*(?:id|number)|written\s+by|submitted\s+by)\s*[:=\-]\s*[^\n\0]+',
        "possible_profile_or_external_lookup": r'\b(?:https?://|www\.|github\.com/)[^\s\0]+',
        "possible_credential": r'\b(?:password|api[_ -]?key|secret|access[_ -]?token)\s*[:=]\s*[^\s\0]+',
        "possible_hash_lookup_clue": r'\b[a-fA-F0-9]{40,64}\b',
    }
    flags = []
    for kind, pattern in patterns.items():
        for match in re.finditer(pattern,comments_literals,re.I):
            flags.append({"signal":kind,"line_start":source.count("\n",0,match.start())+1,
                          "line_end":source.count("\n",0,match.end())+1})
    return sorted(flags,key=lambda x:(x["line_start"],x["signal"]))


def opaque_id(key, internal_id):
    return "AN-" + hmac.new(key,("annotation-id/v1/"+internal_id).encode(),hashlib.sha256).hexdigest()[:24]


def order_ids(key,ids,role):
    return sorted(ids,key=lambda aid:hmac.new(key,("presentation/v1/"+role+"/"+aid).encode(),hashlib.sha256).digest())


def prepare(root=ROOT, private=None, *, pilot=None, key=None):
    root = Path(root).resolve()
    private = Path(private or root/"annotation_private").resolve()
    # The pilot's protected area must not overlap raw or report evidence.
    if any(private.is_relative_to(root/name) or (root/name).is_relative_to(private) for name in ("raw","reports")):
        raise ValueError("Private output cannot overlap frozen evidence")
    pilot = pilot or load_pilot(root)
    access = secure_directory(private)
    key_path = private/"id_key.key"
    if key_path.exists():
        stored = key_path.read_bytes()
        if key is not None and key != stored: raise ValueError("Cannot change existing opaque-ID key")
        key = stored
    else:
        key = key if key is not None else secrets.token_bytes(32)
        if len(key) != 32: raise ValueError("ID key must contain 32 bytes")
        with key_path.open("xb") as stream: stream.write(key)
    if len(key) != 32: raise ValueError("Invalid persisted ID key")
    if (private/"packet_manifest.json").exists():
        manifest = verify_package(private)
        if manifest["input_hashes"] != pilot["input_hashes"]: raise ValueError("Frozen inputs changed")
        # Idempotent verification only: never overwrite existing packets/templates.
        return manifest
    if any((private/name).exists() for name in ("E1","E2","templates","coordinator_mapping.csv")):
        raise ValueError("Partial preparation exists; preserve it and investigate rather than overwrite")
    if len(pilot["sources"]) != 50 or len({r["source_sha256"] for r in pilot["sources"]}) != 50:
        raise ValueError("Fifty unique sources required")
    ids = {r["submission_id"]:opaque_id(key,r["submission_id"]) for r in pilot["sources"]}
    if len(set(ids.values())) != 50: raise ValueError("Opaque ID collision")
    source_metadata, mappings, flags_log = {}, [], []
    by_aid = {}
    # Scan all sources before staging any evaluator-facing packet. None are distributable.
    for row in pilot["sources"]:
        aid = ids[row["submission_id"]]
        source = row["source"]
        if digest(source) != row["source_sha256"]: raise ValueError("Source checksum mismatch")
        flags = privacy_flags(source)
        source_metadata[aid] = {"source_sha256":row["source_sha256"],"line_count":len(source.splitlines()),
            "privacy_flags":flags,"manual_privacy_review":"PENDING","packet_release":"BLOCKED_PENDING_RESEARCH_APPROVAL"}
        for flag in flags:
            flags_log.append({"annotation_id":aid,**flag,"coordinator_review":"PENDING"})
        mappings.append({"annotation_id":aid,"original_submission_id":row["submission_id"],
            "source_sha256":row["source_sha256"],"problem_sha256":row["problem_sha256"],
            "original_publisher_split":row["original_splits"],"original_dataset_row_references":row["original_row_refs"],
            "original_source_checksum":digest(source),"rubric_checksum":row["rubric_sha256"],
            "dataset_revision":row["dataset_revision"],"sample_seed":row["sampling_seed"],"sampling_method":row["sampling_method"]})
        by_aid[aid] = row
    mappings.sort(key=lambda r:r["annotation_id"])
    (private/"coordinator_mapping.csv").write_bytes(csv_bytes(mappings,list(mappings[0])))
    (private/"privacy_review.csv").write_bytes(csv_bytes(flags_log,["annotation_id","signal","line_start","line_end","coordinator_review"]))
    packets, template_reports = {}, []
    for role in ("E1","E2"):
        (private/role).mkdir()
        packets[role] = []
        for position,aid in enumerate(order_ids(key,by_aid,role),1):
            packet = {"annotation_id":aid,"question":pilot["question"],"rubric":pilot["rubric"],"source":by_aid[aid]["source"]}
            relative = f"{role}/{position:03d}_{aid}.json"
            (private/relative).write_text(json.dumps(packet,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
            packets[role].append({"annotation_id":aid,"position":position,"path":relative,
                                  "packet_version":PACKET_VERSION,"file_sha256":file_digest(private/relative)})
    if [p["annotation_id"] for p in packets["E1"]] == [p["annotation_id"] for p in packets["E2"]]:
        raise ValueError("Independent presentation orders unexpectedly coincide")
    templates = private/"templates"
    templates.mkdir()
    context = {"ids":{aid:v["line_count"] for aid,v in source_metadata.items()},"criteria":pilot["criteria"],
               "protocol_version":PROTOCOL,"rubric_version":RUBRIC_VERSION}
    for role in ("E1","E2"):
        rows = evaluator_template([p["annotation_id"] for p in packets[role]],role,pilot["criteria"])
        report = validate_records(rows,role,context,template=True)
        if report["validation_status"] != "TEMPLATE_VALID_NOT_ANNOTATED": raise ValueError("Template preparation failed")
        template_reports.append(report)
        (templates/f"evaluator_{role}_template.csv").write_bytes(csv_bytes(rows,EVAL_FIELDS))
    (templates/"adjudicator_initial_template.csv").write_bytes(csv_bytes(evaluator_template(sorted(by_aid),"ADJ",pilot["criteria"]),EVAL_FIELDS))
    adjudication = []
    for aid in sorted(by_aid):
        for criterion in pilot["criteria"]:
            row = {key:"" for key in ADJ_FIELDS}
            row.update(annotation_id=aid,criterion_name=criterion,adjudicator_pseudonym="ADJ",adjudicator_annotation_version="1")
            adjudication.append(row)
    (templates/"adjudication_template.csv").write_bytes(csv_bytes(adjudication,ADJ_FIELDS))
    preserved = ["coordinator_mapping.csv","privacy_review.csv","id_key.key"] + [p.relative_to(private).as_posix() for p in templates.iterdir()]
    manifest = {"status":STATUS,"authorized_for_distribution":False,"packet_version":PACKET_VERSION,
        "protocol_version":PROTOCOL,"rubric_version":RUBRIC_VERSION,"original_rubric_checksum":RUBRIC_HASH,
        "question":pilot["question"],"rubric":pilot["rubric"],"source_metadata":source_metadata,"packets":packets,
        "id_method":"Private HMAC-SHA256 domain-separated ID, 96-bit opaque suffix; persisted random 32-byte coordinator-only key",
        "presentation_method":"Independent HMAC-SHA256 ordering domains E1/E2; stable with the same private key",
        "access_restriction":access,"input_hashes":pilot["input_hashes"],
        "privacy_flagged_items":sum(bool(v["privacy_flags"]) for v in source_metadata.values()),
        "privacy_signal_count":len(flags_log),"manual_privacy_review_required_items":50,
        "private_file_sha256":{name:file_digest(private/name) for name in preserved}}
    manifest["manifest_sha256"] = digest(canonical(manifest))
    with (private/"packet_manifest.json").open("x",encoding="utf-8",newline="\n") as stream:
        stream.write(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
    validation = private/"validation"
    validation.mkdir()
    for report in template_reports:
        (validation/f"{report['evaluator_identifier']}_template_validation.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    overall = {"validation_status":"TEMPLATES_VALID_NOT_ANNOTATED","accepted_as_annotation":False,
        "total_expected_records":600,"total_received_records":600,"valid_records":0,"invalid_records":0,
        "valid_template_records":600,"missing_records":0,"duplicate_records":0,"invalid_categorical_labels":0,
        "NOT_RATEABLE_count":0,"validation_errors":[],"evaluator_reports":template_reports}
    (validation/"annotation_validation_report.json").write_text(json.dumps(overall,indent=2)+"\n",encoding="utf-8")
    for name,sha in pilot["input_hashes"].items():
        if file_digest(root/name) != sha: raise ValueError("Frozen evidence changed during preparation")
    return verify_package(private)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--private-dir",type=Path)
    parser.add_argument("--verify-only",action="store_true")
    args = parser.parse_args(argv)
    try:
        private = args.private_dir or args.root/"annotation_private"
        manifest = verify_package(private) if args.verify_only else prepare(args.root,private)
        print(STATUS,": E1=50 E2=50 unique_sources=50; privacy_flagged_items=",manifest["privacy_flagged_items"],sep="")
        print("Local restricted staging only; NOT authorized for distribution; no annotations collected")
        return 0
    except Exception as error:
        print("Preparation/verification failed safely:",type(error).__name__,"; preserve inputs and investigate; no source logged")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
