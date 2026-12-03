"""Local annotation schema/version and adjudication validation. No correction/import."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from annotation_common import (ROOT, EVAL_FIELDS, ADJ_FIELDS, PROTOCOL, RUBRIC_VERSION,
    canonical, digest, file_digest, read_csv, secure_directory, verify_package, context_from_manifest)


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)', value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def positive_version(value):
    return isinstance(value, str) and re.fullmatch(r'[1-9]\d{0,5}', value) is not None


def valid_lines(value, limit):
    if not isinstance(value, str) or not value or len(value) > 500:
        return False
    for part in value.split(","):
        match = re.fullmatch(r'\s*([1-9]\d*)(?:\s*-\s*([1-9]\d*))?\s*', part)
        if match is None:
            return False
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= limit:
            return False
    return True


def keys(context):
    return {(aid, criterion) for aid in context["ids"] for criterion in context["criteria"]}


def record_ref(row, context):
    return f"{row['evaluator_pseudonym']}/{row['annotation_id']}/C{context['criteria'].index(row['criterion_name'])+1:02d}/v{row['annotation_version']}"


def validate_records(rows, evaluator, context, *, fields=None, history=(), template=False, expected=None, _previous=None):
    """Validate a complete snapshot. History is prior complete validated snapshots."""
    expected = keys(context) if expected is None else set(expected)
    fields = list(fields if fields is not None else (list(rows[0]) if rows else EVAL_FIELDS))
    errors, invalid = [], set()
    def error(code, index=None):
        errors.append({"code": code, "row_number": index+2 if index is not None else None})
        if index is not None:
            invalid.add(index)
    if evaluator not in {"E1", "E2", "ADJ"}:
        error("INVALID_EVALUATOR_ROLE")
        invalid.update(range(len(rows)))
    if set(fields) != set(EVAL_FIELDS) or len(fields) != len(EVAL_FIELDS):
        error("UNEXPECTED_OR_MISSING_COLUMNS")
        invalid.update(range(len(rows)))
    pair_counts = Counter((r.get("annotation_id"),r.get("criterion_name")) for r in rows)
    received = set(pair_counts)
    previous = _previous or {}
    if history:
        earlier = []
        previous = {}
        for snapshot in history:
            check = validate_records(snapshot, evaluator, context, expected=expected, _previous=previous)
            if check["validation_status"] != "VALID":
                error("INVALID_HISTORY_SNAPSHOT")
                invalid.update(range(len(rows)))
                break
            earlier.append(snapshot)
            previous = {(r["annotation_id"],r["criterion_name"]):r for r in snapshot}
        if earlier:
            previous = {(r["annotation_id"],r["criterion_name"]):r for r in earlier[-1]}
    for index, row in enumerate(rows):
        pair = (row.get("annotation_id"),row.get("criterion_name"))
        if set(row) != set(EVAL_FIELDS):
            error("UNEXPECTED_OR_MISSING_FIELDS", index)
        if any(not isinstance(value,str) for value in row.values()):
            error("ANNOTATION_CSV_FIELDS_MUST_BE_TEXT", index)
            continue
        if row.get("evaluator_pseudonym") != evaluator:
            error("INCORRECT_EVALUATOR", index)
        if row.get("annotation_id") not in context["ids"]:
            error("UNKNOWN_OPAQUE_ID", index)
        if row.get("criterion_name") not in context["criteria"]:
            error("UNKNOWN_ORIGINAL_CRITERION", index)
        if pair not in expected:
            error("UNEXPECTED_ITEM_CRITERION", index)
        if pair_counts[pair] > 1:
            error("DUPLICATE_ITEM_CRITERION", index)
        if row.get("protocol_version") != context["protocol_version"] or row.get("rubric_version") != context["rubric_version"]:
            error("INCORRECT_PROTOCOL_OR_RUBRIC_VERSION", index)
        version = row.get("annotation_version", "")
        if not positive_version(version):
            error("INVALID_ANNOTATION_VERSION", index)
        if template:
            if version != "1" or row.get("supersedes_annotation_id") != "":
                error("INVALID_TEMPLATE_VERSION", index)
            if any(row.get(k) != "" for k in ("categorical_label","annotation_status","rationale","source_line_references","timestamp_utc")):
                error("TEMPLATE_ALREADY_CONTAINS_ANNOTATIONS", index)
            continue
        label, status = row.get("categorical_label"), row.get("annotation_status")
        if label not in {"", "A", "B", "C"}:
            error("INVALID_CATEGORICAL_LABEL", index)
        if status == "COMPLETED":
            if label not in {"A", "B", "C"}:
                error("COMPLETED_REQUIRES_ACTIVE_LABEL", index)
        elif status == "NOT_RATEABLE":
            if label != "":
                error("NOT_RATEABLE_REQUIRES_NULL_LABEL", index)
        else:
            error("INVALID_ANNOTATION_STATUS", index)
        rationale = row.get("rationale", "")
        if not rationale.strip() or len(rationale) > 4000:
            error("RATIONALE_REQUIRED_OR_TOO_LONG", index)
        refs = row.get("source_line_references", "")
        if (status == "COMPLETED" or refs) and not valid_lines(refs, context["ids"].get(pair[0], 0)):
            error("INVALID_OR_MISSING_LINE_REFERENCES", index)
        timestamp = utc(row.get("timestamp_utc"))
        if timestamp is None:
            error("INVALID_UTC_TIMESTAMP", index)
        prior = previous.get(pair)
        if prior is None:
            if version != "1" or row.get("supersedes_annotation_id") != "":
                error("INITIAL_VERSION_REQUIRES_ONE_AND_NO_SUPERSESSION", index)
        elif positive_version(version):
            if version == prior["annotation_version"]:
                if row != prior:
                    error("LOCKED_VERSION_WAS_CHANGED", index)
            elif int(version) != int(prior["annotation_version"]) + 1:
                error("ANNOTATION_VERSION_MUST_INCREMENT_BY_ONE", index)
            elif row.get("supersedes_annotation_id") != record_ref(prior, context):
                error("INVALID_SUPERSESSION_REFERENCE", index)
            if timestamp is not None and utc(prior["timestamp_utc"]) is not None and timestamp < utc(prior["timestamp_utc"]):
                error("CORRECTION_PRECEDES_PREVIOUS_TIMESTAMP", index)
    missing = expected - received
    if missing:
        error("MISSING_EXPECTED_RECORDS")
    if received - expected:
        error("EXTRA_RECORDS")
    status = "INVALID" if errors else ("TEMPLATE_VALID_NOT_ANNOTATED" if template else "VALID")
    return {"evaluator_identifier": evaluator, "total_expected_records": len(expected), "total_received_records": len(rows),
        "valid_records": len(rows)-len(invalid) if not template else 0, "invalid_records": len(invalid),
        "valid_template_records": len(rows)-len(invalid) if template else 0,
        "missing_records": len(missing), "duplicate_records": sum(n-1 for n in pair_counts.values() if n>1),
        "invalid_categorical_labels": sum(r.get("categorical_label") not in {"", "A", "B", "C"} for r in rows),
        "NOT_RATEABLE_count": sum(r.get("annotation_status") == "NOT_RATEABLE" for r in rows),
        "validation_errors": errors, "validation_status": status,
        "accepted_as_annotation": status == "VALID", "automatic_corrections": 0}


def lock_snapshot(path, lock_dir, role, *, mode="evaluator", basis=None, history_receipts=(), now=None):
    """Explicit coordinator action only; copies exact bytes without overwriting."""
    path, lock_dir = Path(path), Path(lock_dir)
    if lock_dir.resolve().is_relative_to((ROOT/"annotation_private/validation").resolve()):
        raise ValueError("Live annotation locks require the gated Milestone 8B workflow")
    secure_directory(lock_dir)
    data = path.read_bytes()
    # File identity always covers exact bytes, including a possible BOM.
    sha = file_digest(path)
    destination = lock_dir / (sha + ".csv")
    receipt_path = lock_dir / (sha + ".receipt.json")
    if destination.exists():
        if file_digest(destination) != sha or not receipt_path.exists():
            raise ValueError("Locked snapshot integrity failure")
        old = json.loads(receipt_path.read_text(encoding="utf-8"))
        if old["role"] != role or old["mode"] != mode or old["basis"] != (basis or {}) or old.get("history_receipts",[]) != [str(Path(p).resolve()) for p in history_receipts]:
            raise ValueError("Lock receipt purpose mismatch")
        return receipt_path
    with destination.open("xb") as stream:
        stream.write(data)
    receipt = {"file":destination.name,"sha256":sha,"role":role,"mode":mode,
               "locked_at_utc":(now or datetime.now(timezone.utc)).isoformat(),"basis":basis or {},
               "history_receipts":[str(Path(p).resolve()) for p in history_receipts]}
    with receipt_path.open("x",encoding="utf-8",newline="\n") as stream:
        stream.write(json.dumps(receipt,indent=2)+"\n")
    return receipt_path


def read_lock(receipt_path, role, mode):
    receipt_path = Path(receipt_path).resolve()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    path = (receipt_path.parent / receipt["file"]).resolve()
    if (not path.is_relative_to(receipt_path.parent) or receipt["role"] != role or receipt["mode"] != mode
        or file_digest(path) != receipt["sha256"] or utc(receipt["locked_at_utc"]) is None):
        raise ValueError("Invalid lock receipt or modified snapshot")
    fields, rows = read_csv(path)
    return receipt, fields, rows


def comparison(e1, e2):
    a = {(r["annotation_id"],r["criterion_name"]):r for r in e1}
    b = {(r["annotation_id"],r["criterion_name"]):r for r in e2}
    if set(a) != set(b):
        raise ValueError("Evaluator key sets differ")
    disputes = {key for key in a if not (a[key]["annotation_status"] == b[key]["annotation_status"] == "COMPLETED"
                                        and a[key]["categorical_label"] == b[key]["categorical_label"])}
    return a, b, disputes


def locked_evaluator(path, role, context):
    receipt,fields,rows = read_lock(path,role,"evaluator")
    history = []
    if len(receipt.get("history_receipts",[])) > 50: raise ValueError("History exceeds local validation bound")
    for previous in receipt.get("history_receipts",[]):
        _,hfields,hrows = read_lock(previous,role,"evaluator")
        if set(hfields) != set(EVAL_FIELDS): raise ValueError("Invalid history snapshot columns")
        history.append(hrows)
    if validate_records(rows,role,context,fields=fields,history=history)["validation_status"] != "VALID":
        raise ValueError("Locked evaluator snapshot has an invalid version chain")
    return receipt,rows


def validate_adjudication(rows, e1, e2, initial, context, *, initial_locked=False, fields=None, not_before=None):
    a,b,disputes = comparison(e1,e2)
    fields = fields if fields is not None else (list(rows[0]) if rows else ADJ_FIELDS)
    errors, invalid = [], set()
    def error(code,index=None):
        errors.append({"code":code,"row_number":index+2 if index is not None else None})
        if index is not None: invalid.add(index)
    if set(fields) != set(ADJ_FIELDS) or len(fields) != len(ADJ_FIELDS):
        error("UNEXPECTED_OR_MISSING_ADJUDICATION_COLUMNS")
        invalid.update(range(len(rows)))
    if disputes:
        check = validate_records(initial,"ADJ",context,expected=disputes)
        if not initial_locked or check["validation_status"] != "VALID":
            error("INDEPENDENT_INITIAL_JUDGMENT_MUST_BE_VALID_AND_LOCKED")
            invalid.update(range(len(rows)))
    initial_by_key = {(r.get("annotation_id"),r.get("criterion_name")):r for r in initial}
    counts = Counter((r.get("annotation_id"),r.get("criterion_name")) for r in rows)
    for i,row in enumerate(rows):
        if set(row) != set(ADJ_FIELDS) or any(not isinstance(value,str) for value in row.values()):
            error("UNEXPECTED_ADJUDICATION_FIELDS_OR_TYPES",i)
            continue
        key = (row.get("annotation_id"),row.get("criterion_name"))
        if key not in a or counts[key] != 1:
            error("UNKNOWN_OR_DUPLICATE_ADJUDICATION_KEY",i)
            continue
        if row.get("adjudicator_pseudonym") != "ADJ": error("INCORRECT_ADJUDICATOR_ROLE",i)
        if row.get("E1_label") != a[key]["categorical_label"] or row.get("E2_label") != b[key]["categorical_label"]:
            error("ORIGINAL_EVALUATOR_LABEL_MISMATCH",i)
        if row.get("E1_annotation_version") != a[key]["annotation_version"] or row.get("E2_annotation_version") != b[key]["annotation_version"]:
            error("ORIGINAL_EVALUATOR_VERSION_MISMATCH",i)
        if row.get("adjudicator_annotation_version") != "1": error("RESOLUTION_VERSION_REQUIRES_NEW_RECORD",i)
        timestamp = utc(row.get("timestamp_utc"))
        if timestamp is None: error("INVALID_UTC_TIMESTAMP",i)
        elif not_before is not None and timestamp < not_before: error("RESOLUTION_PRECEDES_REQUIRED_LOCK",i)
        if not row.get("reasoning","").strip(): error("REASONING_REQUIRED",i)
        state, final = row.get("adjudication_status"),row.get("final_resolution")
        if key not in disputes:
            if state != "AGREEMENT" or final != a[key]["categorical_label"] or row.get("adjudicator_initial_label") != "":
                error("INVALID_AGREEMENT_RESOLUTION",i)
        else:
            original_initial = initial_by_key.get(key,{})
            if row.get("adjudicator_initial_label") != original_initial.get("categorical_label"):
                error("LOCKED_INITIAL_JUDGMENT_MISMATCH",i)
            if state == "ADJUDICATED":
                if final not in {"A","B","C"}: error("ADJUDICATED_REQUIRES_ACTIVE_CATEGORY",i)
            elif state == "UNRESOLVED":
                if final != "": error("UNRESOLVED_REQUIRES_NULL_RESOLUTION",i)
            else: error("DISPUTE_REQUIRES_ADJUDICATED_OR_UNRESOLVED",i)
    missing = set(a) - set(counts)
    if missing: error("MISSING_ADJUDICATION_RECORDS")
    return {"validation_status":"INVALID" if errors else "VALID", "total_expected_records":len(a),
            "total_received_records":len(rows),"valid_records":len(rows)-len(invalid),"invalid_records":len(invalid),
            "missing_records":len(missing),"duplicate_records":sum(n-1 for n in counts.values() if n>1),
            "validation_errors":errors,"independent_initial_required_records":len(disputes),"original_records_overwritten":0}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-dir",type=Path,default=ROOT/"annotation_private")
    parser.add_argument("--input",type=Path)
    parser.add_argument("--evaluator",choices=["E1","E2","ADJ"],default="E1")
    parser.add_argument("--mode",choices=["evaluator","adjudicator-initial","adjudication"],default="evaluator")
    parser.add_argument("--template-check",action="store_true")
    parser.add_argument("--history",type=Path,action="append",default=[])
    parser.add_argument("--e1-lock",type=Path)
    parser.add_argument("--e2-lock",type=Path)
    parser.add_argument("--initial-lock",type=Path)
    parser.add_argument("--make-initial-template",action="store_true",help="Future coordinator action: make a blank disputed-criteria template without peer labels")
    parser.add_argument("--lock",action="store_true",help="Explicit future coordinator action after approval; never used on blank templates")
    parser.add_argument("--output",type=Path)
    args = parser.parse_args(argv)
    # The command-line validator is preparation-only. In-process 8A fixtures
    # still exercise the schema and lock helpers in their temporary packages.
    live_package = args.private_dir.resolve() == (ROOT/"annotation_private").resolve()
    if (argv is None or live_package) and (not args.template_check or args.lock or args.make_initial_template):
        print("Live annotation operations require the approval-gated Milestone 8B workflow")
        return 2
    output = args.output or args.private_dir/("templates/adjudicator_disputes_template.csv" if args.make_initial_template else "validation/annotation_validation_report.json")
    safe_error_output = None
    expected_count = None
    try:
        private = args.private_dir.resolve()
        if not private.is_relative_to((ROOT/"annotation_private").resolve()):
            raise ValueError("Validation package must stay inside the ignored private research area")
        protected_inputs = {p.resolve() for p in [args.input,*args.history,args.e1_lock,args.e2_lock,args.initial_lock] if p is not None}
        fallback = (private/"validation/validation_error_report.json").resolve()
        if fallback.is_relative_to(private/"validation") and fallback not in protected_inputs:
            safe_error_output = fallback
        target = output.resolve()
        if args.make_initial_template:
            if args.mode != "adjudicator-initial" or not target.is_relative_to(private/"templates") or target.suffix.lower() != ".csv":
                raise ValueError("Independent template output must be a new private template CSV")
        elif (not target.is_relative_to(private/"validation") or target.is_relative_to(private/"validation/locked")
              or target.suffix.lower() != ".json" or (args.input is not None and target == args.input.resolve())
              or target in {p.resolve() for p in [*args.history,args.e1_lock,args.e2_lock,args.initial_lock] if p is not None}):
            raise ValueError("Report output cannot overwrite input, packet, template or locked evidence")
        if not args.make_initial_template: safe_error_output = target
        if args.mode != "evaluator" and args.evaluator != "ADJ":
            raise ValueError("Adjudication modes require the ADJ role")
        context = context_from_manifest(verify_package(private))
        expected_count = len(keys(context))
        if args.input is None and not args.make_initial_template: raise ValueError("An input CSV is required")
        fields,rows = read_csv(args.input) if args.input is not None else (EVAL_FIELDS,[])
        history = []
        for path in args.history:
            receipt,hfields,hrows = read_lock(path,args.evaluator,args.mode)
            if set(hfields) != set(EVAL_FIELDS): raise ValueError("Invalid history columns")
            history.append(hrows)
        basis = {}
        if args.mode == "evaluator":
            if args.evaluator not in {"E1","E2"}: raise ValueError("Evaluator mode requires E1 or E2")
            report = validate_records(rows,args.evaluator,context,fields=fields,history=history,template=args.template_check)
        else:
            if args.template_check or args.e1_lock is None or args.e2_lock is None:
                raise ValueError("Adjudication requires independently locked evaluator files")
            r1,e1 = locked_evaluator(args.e1_lock,"E1",context)
            r2,e2 = locked_evaluator(args.e2_lock,"E2",context)
            _,_,disputes = comparison(e1,e2)
            basis = {"E1":r1["sha256"],"E2":r2["sha256"]}
            if args.make_initial_template:
                if args.mode != "adjudicator-initial" or args.lock: raise ValueError("Template creation requires initial mode, without locking")
                from annotation_common import evaluator_template, csv_bytes
                blank = [r for r in evaluator_template(sorted({aid for aid,_ in disputes}),"ADJ",context["criteria"])
                         if (r["annotation_id"],r["criterion_name"]) in disputes]
                output.parent.mkdir(parents=True,exist_ok=True)
                with output.open("xb") as stream: stream.write(csv_bytes(blank,EVAL_FIELDS))
                print("Blank independent adjudicator template created; no peer labels exported")
                return 0
            if args.mode == "adjudicator-initial":
                if args.evaluator != "ADJ": raise ValueError("Initial adjudicator role must be ADJ")
                report = validate_records(rows,"ADJ",context,fields=fields,expected=disputes,history=history)
                if any(utc(r.get("timestamp_utc")) is not None and utc(r["timestamp_utc"]) < max(utc(r1["locked_at_utc"]),utc(r2["locked_at_utc"])) for r in rows):
                    report["validation_status"] = "INVALID"
                    report["validation_errors"].append({"code":"INITIAL_JUDGMENT_PRECEDES_EVALUATOR_LOCKS","row_number":None})
                    report["accepted_as_annotation"] = False
            else:
                initial = []
                locked = not disputes
                not_before = max(utc(r1["locked_at_utc"]),utc(r2["locked_at_utc"]))
                if disputes:
                    if args.initial_lock is None: raise ValueError("Disputes require locked independent initial judgments")
                    receipt,ifields,initial = read_lock(args.initial_lock,"ADJ","adjudicator-initial")
                    locked = (receipt["basis"] == basis and utc(receipt["locked_at_utc"]) >= max(utc(r1["locked_at_utc"]),utc(r2["locked_at_utc"])))
                    not_before = max(not_before,utc(receipt["locked_at_utc"]))
                report = validate_adjudication(rows,e1,e2,initial,context,fields=fields,initial_locked=locked,not_before=not_before)
        if args.lock:
            if args.template_check or report["validation_status"] != "VALID":
                raise ValueError("Only validated real submissions may be explicitly locked")
            report["lock_receipt"] = str(lock_snapshot(args.input,private/"validation/locked"/args.evaluator,args.evaluator,mode=args.mode,basis=basis,history_receipts=args.history))
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print("Validation status:",report["validation_status"],"; no annotations corrected or imported")
        return 0 if report["validation_status"] in {"VALID","TEMPLATE_VALID_NOT_ANNOTATED"} else 2
    except Exception as error:
        # No submitted values, rationales, source or unknown identifiers are echoed.
        if safe_error_output is not None:
            safe_error_output.parent.mkdir(parents=True,exist_ok=True)
            safe_error_output.write_text(json.dumps({"validation_status":"INPUT_OR_INTEGRITY_ERROR","exception_type":type(error).__name__,
                "evaluator_identifier":args.evaluator,"total_expected_records":expected_count,"total_received_records":None,
                "valid_records":0,"invalid_records":None,"missing_records":None,"duplicate_records":None,
                "invalid_categorical_labels":None,"NOT_RATEABLE_count":None,
                "validation_errors":[{"code":"INPUT_OR_INTEGRITY_ERROR","row_number":None}],
                "accepted_as_annotation":False,"automatic_corrections":0},indent=2)+"\n",encoding="utf-8")
        print("Validation failed safely; inspect private report and integrity prerequisites")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
