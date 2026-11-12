"""Deterministic private datasets, tables, figures and manifest verification."""

from importlib.metadata import version
from pathlib import Path
import platform
import uuid

from ..milestone_8b.contracts import REVISION, packets, validator
from ..milestone_8b.storage import json_bytes, private_path, read_bytes, read_json, require, sha, write_new
from .analysis import analyze
from .charts import plot_confusion, plot_criterion_agreement
from .handoff import PLAN_ID
from .reference import LABELS

RUNTIME_FILES = tuple(sorted(Path(__file__).parent.glob("*.py")))


def percent(value):
    return "Undefined" if value is None else f"{value:.1%}"


def kappa(stats):
    value = stats["cohens_kappa"]
    return f"{value:.3f}" if value is not None else f"Undefined ({stats['kappa_undefined_reason']})"


def table(headers, rows):
    def line(values):
        safe = [str(value).replace("|", r"\|").replace("\n", " ") for value in values]
        return "| " + " | ".join(safe) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def confusion_table(stats):
    conf = stats["confusion_matrix"]
    return table(("E1 by E2", *conf["labels"]), ((name, *counts) for name, counts in zip(conf["labels"], conf["counts"])))


def distribution_table(stats):
    return table(("Role", *LABELS, "NOT_RATEABLE"), (
        (role, *(counts[k] for k in (*LABELS, "NOT_RATEABLE")))
        for role, counts in stats["all_pair_marginals"].items()
    ))


def agreement_section(stats):
    r = stats["rateability_counts"]
    return f"""Across {stats['source_groups']} source groups there are {stats['paired_criteria']}
complete paired criterion judgments. The grade denominator is
{stats['mutually_rateable_pairs']} mutually rateable pairs, with
{stats['excluded_from_grade_agreement']} pairs excluded from grade agreement for
rateability and {stats['incomplete_pairs']} incomplete pairs in the verified input.

- Exact grade agreement {stats['exact_agreement_count']}/{stats['mutually_rateable_pairs']} ({percent(stats['observed_agreement'])})
- Exact grade disagreement {stats['exact_disagreement_count']}/{stats['mutually_rateable_pairs']}
- Expected grade agreement {percent(stats['expected_agreement'])}
- Unweighted Cohen's kappa {kappa(stats)}
- Rateability agreement {stats['rateability_exact_agreement_count']}/{stats['paired_criteria']} ({percent(stats['rateability_exact_agreement'])})
- Both rateable {r['both_rateable']}, E1 only {r['E1_only_rateable']}, E2 only {r['E2_only_rateable']}, neither {r['neither_rateable']}

### Category marginals across all paired criteria

{distribution_table(stats)}

### Mutually rateable confusion matrix

{confusion_table(stats)}
"""


def adjudication_section(stats):
    n, d = stats["criterion_records"], stats["disputed_criteria"]
    return f"""- Equal completed labels {stats['equal_completed_pairs']}/{n}
- Disputed criteria {d}/{n} ({percent(stats['dispute_rate'])})
- Adjudicated criteria {stats['adjudicated_criteria']}/{n} ({percent(stats['adjudicated_rate'])})
- Disputes resolved {stats['adjudicated_criteria']}/{d} ({percent(stats['resolution_fraction_of_disputes'])})
- Unresolved criteria {stats['unresolved_criteria']}/{n}
- Disputes involving NOT_RATEABLE {stats['disputes_with_not_rateable_peer']}/{d}
- NOT_RATEABLE peer judgments {stats['not_rateable_peer_assessments']}/{2 * n}
- Independent adjudicator judgments {stats['independent_adjudicator_assessments']}, including {stats['independent_adjudicator_not_rateable']} NOT_RATEABLE
- Eligible reference rows {stats['eligible_records']}/{n}. Ineligible rows {stats['ineligible_records']}/{n}
"""


LIMITS = """The pilot covers one C++ programming problem. The 50 source groups came from
label-informed diversity sampling of the publisher training split. Population
representativeness, unique student identities, and publisher evaluator and
adjudication provenance are unestablished. The six criteria are clustered
within each source group. A/B/C are categorical judgments with no approved
numeric mark mapping. Agreement describes consistency, while objective grading
accuracy requires different evidence. Adjudication preserves initial
disagreement. Generic category descriptions can leave rubric ambiguity.
Qualifications, calibration and independence are documented in restricted
8B evidence. The records cannot prove that evaluators remained blind.
"""


def report_files(metrics, policy, origin):
    overall = metrics["agreement"]
    adjudicated = metrics["adjudication"]
    grade = agreement_section(overall)
    resolution = adjudication_section(adjudicated)
    label_counts = adjudicated["reference_label_distribution"]
    labels = table(label_counts.keys(), [label_counts.values()])
    criteria = metrics["criteria"]
    criterion_table = table(
        ("Criterion", "Pairs", "Mutually rateable", "Agree", "Disagree", "Exact agreement", "Kappa",
         "NOT_RATEABLE E1 / E2", "Disputed", "Unresolved"),
        ((x["criterion"], s["paired_criteria"], s["mutually_rateable_pairs"], s["exact_agreement_count"],
          s["exact_disagreement_count"], percent(s["observed_agreement"]), kappa(s),
          f"{s['not_rateable_assessments']['E1']} / {s['not_rateable_assessments']['E2']}",
          a["disputed_criteria"], a["unresolved_criteria"])
         for x in criteria for s, a in [(x["agreement"], x["adjudication"])]),
    )
    resolution_table = table(
        ("Criterion", "All", "Equal", "Disputed", "Adjudicated", "Unresolved", "Eligible"),
        ((x["criterion"], *(x["adjudication"][key] for key in (
            "criterion_records", "equal_completed_pairs", "disputed_criteria", "adjudicated_criteria",
            "unresolved_criteria", "eligible_records",
        ))) for x in criteria),
    )
    detail = "\n".join(f"## {item['criterion']}\n\n{agreement_section(item['agreement'])}" for item in criteria)
    top = metrics["highest_observed_disagreement"]
    top_line = ("The highest observed mutually rateable disagreement rate was "
                f"{percent(top['rate'])} for " + ", ".join(top["criteria"]) + "." if top["criteria"] else
                "No criterion had a mutually rateable pair.")
    quality = metrics["quality"]
    checks = table(("Check", "Observed"), (
        (key.replace("_", " "), value) for key, value in quality.items()
    ))
    quality_body = f"""{checks}

### Reference category balance

{labels}

### Scope and suitability

{LIMITS}
The eligible rows form a human-reviewed reference for this pilot, subject
to the approved protocol and policy. Privacy review of free text and
research approval are required before any handoff or disclosure.
"""
    reports = {
        "REFERENCE-LABEL-ELIGIBILITY-REPORT.md": ("Reference label eligibility",
            f"Approved policy `{policy}`.\n\n{resolution}\n{labels}\n\n"
            "UNRESOLVED records remain in the complete dataset with null labels.\n"),
        "INTER-RATER-AGREEMENT-REPORT.md": ("Inter-rater agreement", grade),
        "CRITERION-LEVEL-ANALYSIS.md": ("Criterion-level analysis",
            f"{criterion_table}\n\n{top_line}\n\n{detail}"),
        "ADJUDICATION-ANALYSIS.md": ("Adjudication analysis", f"{resolution}\n{resolution_table}\n"),
        "DATASET-QUALITY-REPORT.md": ("Dataset quality", quality_body),
        "RELIABILITY-REPORT.md": ("Reliability report",
            f"## Verified input\n\n{quality['verified_rows']} criterion records from "
            f"{quality['verified_source_groups']} source groups.\n\n"
            f"## Calculated agreement\n\n{grade}\n{criterion_table}\n\n{top_line}\n\n"
            "See [criterion-level analysis](CRITERION-LEVEL-ANALYSIS.md) for the six confusion matrices.\n\n"
            f"## Calculated adjudication\n\n{resolution}\n{resolution_table}\n\n"
            f"## Interpretation and limitations\n\n{LIMITS}"),
    }
    return {name: f"# {title}\n\n{origin}.\n\n{body}".encode("utf-8")
            for name, (title, body) in reports.items()}


def artifacts(snapshot, *, origin):
    metrics = analyze(snapshot)
    rows = sorted(snapshot.rows, key=lambda row: (row["annotation_id"], row["criterion_name"]))
    files = {
        "reference_all.jsonl": b"".join(json_bytes(row) for row in rows),
        "reference_eligible.jsonl": b"".join(json_bytes(row) for row in rows if row["eligible"]),
        "metrics.json": json_bytes(metrics),
        "overall_confusion.svg": plot_confusion(metrics["agreement"], origin),
        "criterion_agreement.svg": plot_criterion_agreement(metrics["criteria"], origin),
    }
    return {**files, **report_files(metrics, snapshot.manifest["policy"], origin)}


def run_contract(snapshot, handoff_review, plan_sha, plan_review):
    return {
        "version": 1, "input": snapshot.scope, "dataset_revision": REVISION,
        "problem_sha256": packets.PROBLEM, "rubric_sha256": packets.RUBRIC_HASH,
        "protocol_version": packets.PROTOCOL, "rubric_version": packets.RUBRIC_VERSION,
        "eligibility_policy": snapshot.manifest["policy"], "lock_receipt_ids": snapshot.manifest["lock_receipt_ids"],
        "handoff_review_sha256": handoff_review, "analysis_plan_sha256": plan_sha,
        "plan_review_sha256": plan_review, "analysis_code_sha256": sha(json_bytes({
            path.name: sha(path.read_bytes()) for path in RUNTIME_FILES
        })),
        "python_version": platform.python_version(), "dependencies": {"pandas (8A verification)": version("pandas")},
        "analysis": {"plan_id": PLAN_ID, "category_order": list(LABELS),
                     "grade_denominator": "mutually_rateable", "kappa": "unweighted",
                     "confidence_intervals": False, "random_seed": None},
    }


def manifest_bytes(contract, files, created_at):
    return json_bytes({"run_id": sha(json_bytes(contract)), "contract": contract,
                       "generated_at_utc": created_at, "output_sha256": {k: sha(v) for k, v in files.items()}})


def verify_run(target, contract, files, *, not_before, now):
    path = private_path(target, "analysis_manifest.json")
    raw = read_bytes(path)
    manifest = read_json(raw)
    require(isinstance(manifest, dict), "8C analysis manifest is invalid")
    when = validator.utc(manifest.get("generated_at_utc"))
    require(when is not None and validator.utc(not_before) <= when <= validator.utc(now),
            "8C analysis generation time is outside the verified window")
    require(raw == manifest_bytes(contract, files, manifest["generated_at_utc"]),
            "8C analysis manifest or provenance differs from verified reconstruction")
    require({p.name for p in target.iterdir()} == {*files, "analysis_manifest.json"},
            "8C analysis artifact inventory differs from the manifest")
    for name, expected in files.items():
        require(read_bytes(private_path(target, name), limit=25 * 1024 * 1024) == expected,
                f"8C analysis artifact failed verification: {name}")
    return manifest, sha(raw)


def publish(root, target, contract, files, created_at):
    require(not target.exists(), "8C analysis run already exists")
    staging = private_path(root, f"staging/run-{uuid.uuid4().hex}")
    staging.mkdir()  # Inherit the coordinator-only ACL.
    payload = {**files, "analysis_manifest.json": manifest_bytes(contract, files, created_at)}
    try:
        for name, data in payload.items():
            write_new(private_path(staging, name), data)
        staging.rename(target)
    finally:
        if staging.exists():
            for name in payload:
                private_path(staging, name).unlink(missing_ok=True)
            staging.rmdir()
