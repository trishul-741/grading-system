"""Milestone 8A tests: synthetic annotations only, never real evaluator data."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from annotation_common import (ROOT, EVAL_FIELDS, ADJ_FIELDS, PROTOCOL, RUBRIC_VERSION,
    canonical, digest, file_digest, csv_bytes, evaluator_template, load_pilot,
    verify_package, context_from_manifest, read_csv)
from prepare_annotations import opaque_id, order_ids, privacy_flags, prepare
from validate_annotations import (validate_records, validate_adjudication, comparison,
    record_ref, lock_snapshot, read_lock, locked_evaluator, main as validate_cli)


def context():
    return {"ids":{"AN-"+"1"*24:10,"AN-"+"2"*24:5},"criteria":[f"Criterion {i}" for i in range(1,7)],
            "protocol_version":PROTOCOL,"rubric_version":RUBRIC_VERSION}


def annotated(role="E1",ctx=None):
    ctx=ctx or context()
    rows=evaluator_template(sorted(ctx["ids"]),role,ctx["criteria"])
    for row in rows:
        row.update(categorical_label="A",annotation_status="COMPLETED",rationale="Synthetic rationale: direct source evidence.",
                   source_line_references="1-2",timestamp_utc="2026-11-03T10:00:00Z")
    return rows


def resolutions(e1,e2,initial=()):
    a,b,disputes=comparison(e1,e2)
    initials={(r["annotation_id"],r["criterion_name"]):r for r in initial}
    rows=[]
    for key in sorted(a):
        rows.append({"annotation_id":key[0],"criterion_name":key[1],"E1_label":a[key]["categorical_label"],
            "E2_label":b[key]["categorical_label"],"adjudicator_initial_label":initials[key]["categorical_label"] if key in disputes else "",
            "adjudication_status":"ADJUDICATED" if key in disputes else "AGREEMENT","final_resolution":"A",
            "reasoning":"Synthetic resolution, not research data.","adjudicator_pseudonym":"ADJ",
            "E1_annotation_version":a[key]["annotation_version"],"E2_annotation_version":b[key]["annotation_version"],
            "adjudicator_annotation_version":"1","timestamp_utc":"2026-11-03T12:00:00Z"})
    return rows


class AnnotationValidationTests(unittest.TestCase):
    def setUp(self): self.ctx=context(); self.rows=annotated()
    def check(self,rows=None,**kwargs): return validate_records(self.rows if rows is None else rows,"E1",self.ctx,**kwargs)
    def codes(self,report): return {e["code"] for e in report["validation_errors"]}

    def test_completed_valid(self):
        r=self.check();self.assertEqual(r["validation_status"],"VALID");self.assertEqual(r["valid_records"],12)
    def test_not_rateable_null_is_valid_and_never_defaulted(self):
        self.rows[0].update(annotation_status="NOT_RATEABLE",categorical_label="",source_line_references="")
        before=deepcopy(self.rows)
        r=self.check();self.assertEqual(r["validation_status"],"VALID");self.assertEqual(r["NOT_RATEABLE_count"],1)
        self.assertEqual(self.rows,before)
    def test_not_rateable_nonnull_is_invalid(self):
        self.rows[0]["annotation_status"]="NOT_RATEABLE"
        self.assertIn("NOT_RATEABLE_REQUIRES_NULL_LABEL",self.codes(self.check()))
    def test_invalid_category_including_inactive_d_and_numeric(self):
        for label in ["D","a"," A ","0","null"]:
            with self.subTest(label=label):
                self.rows[0]["categorical_label"]=label
                self.assertEqual(self.check()["invalid_categorical_labels"],1)
    def test_completed_null_is_not_assigned_a_default(self):
        self.rows[0]["categorical_label"]=""
        self.assertIn("COMPLETED_REQUIRES_ACTIVE_LABEL",self.codes(self.check()))
    def test_missing_criterion(self):
        r=self.check(self.rows[1:]);self.assertEqual(r["missing_records"],1);self.assertEqual(r["validation_status"],"INVALID")
    def test_duplicate_criterion_invalidates_both_copies(self):
        r=self.check(self.rows+[deepcopy(self.rows[0])]);self.assertEqual(r["duplicate_records"],1);self.assertEqual(r["invalid_records"],2)
    def test_missing_submission(self):
        r=self.check(self.rows[:6]);self.assertEqual(r["missing_records"],6)
    def test_extra_submission(self):
        extra=deepcopy(self.rows[0]);extra["annotation_id"]="AN-"+"9"*24
        r=self.check(self.rows+[extra]);self.assertIn("UNKNOWN_OPAQUE_ID",self.codes(r));self.assertEqual(r["invalid_records"],1)
    def test_incorrect_evaluator(self):
        self.rows[0]["evaluator_pseudonym"]="E2"
        self.assertIn("INCORRECT_EVALUATOR",self.codes(self.check()))
    def test_nonempty_rationale_required(self):
        self.rows[0]["rationale"]=" \n"
        self.assertIn("RATIONALE_REQUIRED_OR_TOO_LONG",self.codes(self.check()))
    def test_line_references_have_original_source_bounds(self):
        for value in ["","0","2-1","1-99","line 1","1,", "1.2"]:
            with self.subTest(value=value):
                self.rows[0]["source_line_references"]=value
                self.assertIn("INVALID_OR_MISSING_LINE_REFERENCES",self.codes(self.check()))
        self.rows[0]["source_line_references"]="1-3, 5"
        self.assertEqual(self.check()["validation_status"],"VALID")
    def test_timestamp_requires_utc_and_real_date(self):
        for value in ["","2026-11-03","2026-11-03T10:00:00","2026-11-03T10:00:00+05:30","2026-02-30T10:00:00Z"]:
            self.rows[0]["timestamp_utc"]=value
            self.assertIn("INVALID_UTC_TIMESTAMP",self.codes(self.check()))
        self.rows[0]["timestamp_utc"]="2026-11-03T10:00:00+00:00"
        self.assertEqual(self.check()["validation_status"],"VALID")
    def test_protocol_and_rubric_version(self):
        self.rows[0]["rubric_version"]="a-source-hash"
        self.assertIn("INCORRECT_PROTOCOL_OR_RUBRIC_VERSION",self.codes(self.check()))
    def test_invalid_annotation_versions(self):
        for value in ["0","-1","01","1.0","", "9999999"]:
            self.rows[0]["annotation_version"]=value
            self.assertIn("INVALID_ANNOTATION_VERSION",self.codes(self.check()))
    def test_initial_version_and_supersession(self):
        self.rows[0]["annotation_version"]="2"
        self.assertIn("INITIAL_VERSION_REQUIRES_ONE_AND_NO_SUPERSESSION",self.codes(self.check()))
    def test_valid_correction_chain_and_preserved_previous_records(self):
        original=deepcopy(self.rows)
        newer=deepcopy(self.rows);newer[0].update(annotation_version="2",supersedes_annotation_id=record_ref(original[0],self.ctx),
                                               categorical_label="B",timestamp_utc="2026-11-03T10:01:00Z")
        self.assertEqual(self.check(newer,history=[original])["validation_status"],"VALID")
        newest=deepcopy(newer);newest[0].update(annotation_version="3",supersedes_annotation_id=record_ref(newer[0],self.ctx),
                                               timestamp_utc="2026-11-03T10:02:00Z")
        self.assertEqual(self.check(newest,history=[original,newer])["validation_status"],"VALID")
        self.assertEqual(original,self.rows)
    def test_same_locked_version_cannot_change(self):
        newer=deepcopy(self.rows);newer[0]["categorical_label"]="B"
        self.assertIn("LOCKED_VERSION_WAS_CHANGED",self.codes(self.check(newer,history=[self.rows])))
    def test_jump_wrong_supersession_and_backdated_correction(self):
        newer=deepcopy(self.rows);newer[0].update(annotation_version="3",supersedes_annotation_id="wrong")
        self.assertIn("ANNOTATION_VERSION_MUST_INCREMENT_BY_ONE",self.codes(self.check(newer,history=[self.rows])))
        newer[0]["annotation_version"]="2"
        self.assertIn("INVALID_SUPERSESSION_REFERENCE",self.codes(self.check(newer,history=[self.rows])))
        newer[0].update(supersedes_annotation_id=record_ref(self.rows[0],self.ctx),timestamp_utc="2026-11-03T09:00:00Z")
        self.assertIn("CORRECTION_PRECEDES_PREVIOUS_TIMESTAMP",self.codes(self.check(newer,history=[self.rows])))
    def test_publisher_ids_or_labels_as_extra_columns_are_rejected(self):
        for field in ["submission_id","publisher_label","Ground Truth","total_score"]:
            rows=deepcopy(self.rows);rows[0][field]="sensitive-unexpected-value"
            report=self.check(rows)
            self.assertEqual(report["validation_status"],"INVALID")
            self.assertNotIn("sensitive-unexpected-value",canonical(report))
    def test_blank_template_is_not_a_completed_annotation(self):
        rows=evaluator_template(sorted(self.ctx["ids"]),"E1",self.ctx["criteria"])
        report=self.check(rows,template=True)
        self.assertEqual(report["validation_status"],"TEMPLATE_VALID_NOT_ANNOTATED")
        self.assertFalse(report["accepted_as_annotation"]);self.assertEqual(report["valid_records"],0)
        self.assertEqual(self.check(rows)["validation_status"],"INVALID")


class AdjudicationTests(unittest.TestCase):
    def setUp(self):
        self.ctx=context();self.e1=annotated("E1");self.e2=annotated("E2")
    def dispute(self):
        self.e2[0]["categorical_label"]="B"
        initial=[deepcopy(self.e1[0])];initial[0]["evaluator_pseudonym"]="ADJ"
        initial[0]["timestamp_utc"]="2026-11-03T11:00:00Z"
        return initial
    def test_agreement(self):
        report=validate_adjudication(resolutions(self.e1,self.e2),self.e1,self.e2,[],self.ctx)
        self.assertEqual(report["validation_status"],"VALID")
    def test_disagreement_requires_locked_independent_initial(self):
        initial=self.dispute();rows=resolutions(self.e1,self.e2,initial)
        before=deepcopy((self.e1,self.e2,initial))
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=False)["validation_status"],"INVALID")
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"VALID")
        self.assertEqual((self.e1,self.e2,initial),before)
    def test_unresolved_requires_null_resolution(self):
        initial=self.dispute();rows=resolutions(self.e1,self.e2,initial)
        rows[0].update(adjudication_status="UNRESOLVED",final_resolution="")
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"VALID")
        rows[0]["final_resolution"]="C"
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"INVALID")
    def test_initial_not_rateable_can_remain_unresolved(self):
        initial=self.dispute();initial[0].update(annotation_status="NOT_RATEABLE",categorical_label="",source_line_references="")
        rows=resolutions(self.e1,self.e2,initial);rows[0].update(adjudication_status="UNRESOLVED",final_resolution="")
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"VALID")
    def test_peer_or_initial_judgment_cannot_be_rewritten(self):
        initial=self.dispute();rows=resolutions(self.e1,self.e2,initial)
        rows[0]["E1_label"]="C"
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"INVALID")
        rows=resolutions(self.e1,self.e2,initial);rows[0]["adjudicator_initial_label"]="C"
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,initial,self.ctx,initial_locked=True)["validation_status"],"INVALID")
    def test_resolution_cannot_precede_required_lock(self):
        rows=resolutions(self.e1,self.e2)
        self.assertEqual(validate_adjudication(rows,self.e1,self.e2,[],self.ctx,not_before=datetime(2026,11,3,13,tzinfo=timezone.utc))["validation_status"],"INVALID")


class LockAndPrivacyTests(unittest.TestCase):
    def test_opaque_ids_and_independent_orders(self):
        key=b'synthetic-key-for-testing-only!!!'
        ids=[opaque_id(key,str(i)) for i in range(50)]
        self.assertEqual(len(set(ids)),50)
        self.assertTrue(all(re.fullmatch(r'AN-[a-f0-9]{24}',x) for x in ids))
        self.assertNotEqual(order_ids(key,ids,"E1"),order_ids(key,ids,"E2"))
        self.assertEqual(order_ids(key,ids,"E1"),order_ids(key,list(reversed(ids)),"E1"))
        self.assertNotEqual(opaque_id(key,"internal-1"),opaque_id(b'another-synthetic-test-key-12345',"internal-1"))
    def test_privacy_scan_flags_without_matched_content(self):
        source='// Name: Example Person\nint main(){const char* x="example@example.test";}'
        flags=privacy_flags(source)
        self.assertTrue(any(f["signal"]=="possible_email" for f in flags))
        self.assertTrue(any(f["signal"]=="possible_person_or_student_identifier" for f in flags))
        self.assertNotIn("Example Person",canonical(flags));self.assertNotIn("example@example.test",canonical(flags))
    def test_privacy_scan_does_not_treat_variable_name_as_person(self):
        self.assertEqual(privacy_flags('int main(){ int author=2; }'),[])
    def test_lock_is_exclusive_tamper_detected_and_original_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory).resolve();self.assertTrue(base.is_absolute())
            path=base/"synthetic.csv";path.write_bytes(csv_bytes(annotated(),EVAL_FIELDS))
            before=path.read_bytes()
            receipt=lock_snapshot(path,base/"locks","E1")
            self.assertEqual(read_lock(receipt,"E1","evaluator")[2],annotated())
            self.assertEqual(receipt,lock_snapshot(path,base/"locks","E1"))
            payload=json.loads(receipt.read_text(encoding="utf-8"))
            (receipt.parent/payload["file"]).write_text("tampered",encoding="utf-8")
            with self.assertRaises(ValueError):read_lock(receipt,"E1","evaluator")
            self.assertEqual(path.read_bytes(),before)
    def test_corrected_locked_snapshot_checks_entire_history(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory).resolve();ctx=context();old=annotated();new=deepcopy(old)
            new[0].update(annotation_version="2",supersedes_annotation_id=record_ref(old[0],ctx),timestamp_utc="2026-11-03T10:01:00Z")
            one=base/"one.csv";two=base/"two.csv";one.write_bytes(csv_bytes(old,EVAL_FIELDS));two.write_bytes(csv_bytes(new,EVAL_FIELDS))
            r1=lock_snapshot(one,base/"locks","E1")
            r2=lock_snapshot(two,base/"locks","E1",history_receipts=[r1])
            self.assertEqual(locked_evaluator(r2,"E1",ctx)[1],new)


@unittest.skipUnless((ROOT/"raw/manifest.json").exists(),"Frozen local pilot required; never downloaded by tests")
class FrozenPacketTests(unittest.TestCase):
    def cli_adjudication_phases(self,private,ctx):
        # Synthetic responses remain only inside the temporary test package.
        response_dir=private/"synthetic-responses";response_dir.mkdir()
        e1,e2=annotated("E1",ctx),annotated("E2",ctx)
        for row in [*e1,*e2]: row["source_line_references"]="1"
        e2[0]["categorical_label"]="B"
        f1,f2=response_dir/"E1.csv",response_dir/"E2.csv"
        f1.write_bytes(csv_bytes(e1,EVAL_FIELDS));f2.write_bytes(csv_bytes(e2,EVAL_FIELDS))
        before={p:file_digest(p) for p in [f1,f2]}
        early=datetime(2026,11,3,10,10,tzinfo=timezone.utc)
        r1=lock_snapshot(f1,private/"validation/locked/E1","E1",now=early)
        r2=lock_snapshot(f2,private/"validation/locked/E2","E2",now=early+timedelta(minutes=1))
        base=["--private-dir",str(private),"--evaluator","ADJ","--e1-lock",str(r1),"--e2-lock",str(r2)]
        blank=private/"templates/disputes.csv"
        self.assertEqual(validate_cli(base+["--mode","adjudicator-initial","--make-initial-template","--output",str(blank)]),0)
        fields,initial=read_csv(blank);self.assertEqual(len(initial),1)
        self.assertNotIn("E1_label",fields)
        initial[0].update(categorical_label="A",annotation_status="COMPLETED",rationale="SYNTHETIC initial judgment only.",
                          source_line_references="1",timestamp_utc="2026-11-03T11:00:00Z")
        initial_file=response_dir/"initial.csv";initial_file.write_bytes(csv_bytes(initial,EVAL_FIELDS))
        initial_report=private/"validation/initial.json"
        original_lock=lock_snapshot
        with patch('validate_annotations.lock_snapshot',side_effect=lambda *a,**kw:original_lock(*a,**kw,now=early+timedelta(hours=1))):
            self.assertEqual(validate_cli(base+["--mode","adjudicator-initial","--input",str(initial_file),"--lock","--output",str(initial_report)]),0)
        receipt=json.loads(initial_report.read_text(encoding="utf-8"))["lock_receipt"]
        final=resolutions(e1,e2,initial);final_file=response_dir/"resolution.csv"
        final_file.write_bytes(csv_bytes(final,ADJ_FIELDS))
        report=private/"validation/final.json"
        self.assertEqual(validate_cli(base+["--mode","adjudication","--initial-lock",receipt,"--input",str(final_file),"--output",str(report)]),0)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["validation_status"],"VALID")
        # A peer correction changes the adjudication basis; the prior initial lock
        # cannot authorize a final judgment against the corrected peer snapshot.
        correction=deepcopy(e1);correction[0].update(annotation_version="2",supersedes_annotation_id=record_ref(e1[0],ctx),
                                                   timestamp_utc="2026-11-03T10:05:00Z")
        corrected=response_dir/"E1-corrected.csv";corrected.write_bytes(csv_bytes(correction,EVAL_FIELDS))
        changed_lock=lock_snapshot(corrected,private/"validation/locked/E1","E1",history_receipts=[r1],now=early+timedelta(minutes=2))
        changed_base=["--private-dir",str(private),"--evaluator","ADJ","--e1-lock",str(changed_lock),"--e2-lock",str(r2)]
        final[0]["E1_annotation_version"]="2";final_file.write_bytes(csv_bytes(final,ADJ_FIELDS))
        self.assertEqual(validate_cli(changed_base+["--mode","adjudication","--initial-lock",receipt,"--input",str(final_file),"--output",str(report)]),2)
        # Output paths cannot overwrite immutable inputs or original templates.
        protected=private/"templates/evaluator_E1_template.csv";h=file_digest(protected)
        self.assertEqual(validate_cli(["--private-dir",str(private),"--evaluator","E1","--input",str(f1),"--output",str(protected)]),1)
        self.assertEqual(file_digest(protected),h)
        self.assertEqual(before,{p:file_digest(p) for p in before})

    def test_pilot_integrity_packet_blinding_templates_and_reproducibility(self):
        pilot=load_pilot()
        original=dict(pilot["input_hashes"])
        real=verify_package(ROOT/"annotation_private")
        key=(ROOT/"annotation_private/id_key.key").read_bytes()
        with tempfile.TemporaryDirectory(prefix="synthetic-test-staging-",dir=ROOT/"annotation_private") as directory:
            base=Path(directory).resolve();self.assertTrue(base.is_relative_to((ROOT/"annotation_private").resolve()))
            one=prepare(private=base/"one",pilot=pilot,key=key)
            two=prepare(private=base/"two",pilot=pilot,key=key)
            self.assertEqual(one,two)
            self.assertEqual(one["packets"],real["packets"])
            for private in [base/"one",base/"two"]:
                self.assertEqual(verify_package(private)["status"],"PREPARED_PENDING_RESEARCH_APPROVAL")
                self.assertFalse(one["authorized_for_distribution"])
                pairs={}
                for role in ["E1","E2"]:
                    entries=one["packets"][role];self.assertEqual(len(entries),50)
                    pairs[role]={}
                    for entry in entries:
                        packet=json.loads((private/entry["path"]).read_text(encoding="utf-8"))
                        self.assertEqual(set(packet),{"annotation_id","question","rubric","source"})
                        self.assertNotIn("Ground Truth",canonical(packet["rubric"]))
                        self.assertNotIn("rubric_sha256",canonical(packet["rubric"]))
                        self.assertEqual(packet["question"],pilot["question"])
                        self.assertEqual(packet["rubric"],pilot["rubric"])
                        self.assertNotIn(digest(packet["source"]),canonical(packet))
                        pairs[role][packet["annotation_id"]]=packet["source"]
                    fields,rows=read_csv(private/f"templates/evaluator_{role}_template.csv")
                    report=validate_records(rows,role,context_from_manifest(one),fields=fields,template=True)
                    self.assertEqual(report["valid_template_records"],300)
                    self.assertFalse(report["accepted_as_annotation"])
                self.assertEqual(pairs["E1"],pairs["E2"])
                self.assertEqual(len({digest(s) for s in pairs["E1"].values()}),50)
                fields,rows=read_csv(private/"templates/adjudication_template.csv")
                self.assertEqual(fields,ADJ_FIELDS);self.assertEqual(len(rows),300)
                self.assertTrue(all(not r["E1_label"] and not r["E2_label"] for r in rows))
                fields,initial=read_csv(private/"templates/adjudicator_initial_template.csv")
                self.assertEqual(fields,EVAL_FIELDS);self.assertNotIn("E1_label",fields)
                self.assertEqual(len(initial),300)
            self.cli_adjudication_phases(base/"one",context_from_manifest(one))
            # Extra label-bearing metadata in a temporary packet must fail
            # integrity verification, without touching the original pilot.
            path=base/"two"/two["packets"]["E1"][0]["path"]
            payload=json.loads(path.read_text(encoding="utf-8"));payload["publisher_label"]="A"
            path.write_text(json.dumps(payload),encoding="utf-8")
            with self.assertRaises(ValueError):verify_package(base/"two")
        self.assertEqual(original,{name:file_digest(ROOT/name) for name in original})
    def test_actual_package_cli_template_check_and_tamper_failure(self):
        with tempfile.TemporaryDirectory(prefix="synthetic-validation-",dir=ROOT/"annotation_private/validation") as directory:
            out=Path(directory).resolve()/"report.json"
            self.assertEqual(validate_cli(["--evaluator","E1","--input",str(ROOT/"annotation_private/templates/evaluator_E1_template.csv"),
                                           "--template-check","--output",str(out)]),0)
            report=json.loads(out.read_text(encoding="utf-8"));self.assertFalse(report["accepted_as_annotation"])


if __name__ == "__main__":unittest.main()
