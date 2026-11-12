"""Dataset audit v1.1: offline problem review and PROPOSED sample, no backend use."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
import logging
import math
from pathlib import Path

import pandas as pd

from inspect_dataset import (ROOT, canonical, classify_source, digest, file_digest,
                             nonblank, read_raw, validate_label)

VERSION = "1.1"
REVISION = "4d9ffacbeb4dc5a86793b78736b94e0907834d53"
SEED = 20261102
SAMPLING_METHOD = "rare-marginal-coverage_then_seeded-sha256-fill-v1"
RATING_FIELDS = ("No of Ratings", "Rating A", "Rating B", "Rating C", "Rating D")
V1_FILES = ("dataset_audit_report.json", "dataset_audit_report.md", "submission_inventory.csv",
            "criterion_inventory.csv", "exclusion_log.csv")


def fenced(value, language="text"):
    import re
    fence = "`" * max(3, max((len(x[0]) + 1 for x in re.finditer(r'`+', value)), default=0))
    return fence + language + "\n" + value + "\n" + fence


def display(value):
    return str(value).replace("|", "\\|").replace("\n", "\\n").replace("\r", "\\r")


def rubric_definition(row):
    return {field: row[field] for field in RATING_FIELDS}


def load_inputs(root: Path):
    """Verify v1.0 inputs before deriving new artifacts; never refresh/download."""
    manifest, records = read_raw(root / "raw")
    if manifest["resolved_revision"] != REVISION:
        raise ValueError("This review requires the specified immutable dataset revision")
    verification = json.loads((root / "verification.json").read_text(encoding="utf-8"))
    for name in V1_FILES:
        if file_digest(root / "reports" / name) != verification["report_file_sha256"][name]:
            raise ValueError("A v1.0 artifact changed; review provenance before continuing")
    audit = json.loads((root / "reports/dataset_audit_report.json").read_text(encoding="utf-8"))
    expected = audit.pop("analysis_sha256")
    if digest(canonical(audit)) != expected or expected != verification["analysis_sha256"]:
        raise ValueError("The v1.0 analysis checksum is inconsistent")
    if file_digest(root / "inspect_dataset.py") != audit["utility_sha256"]:
        raise ValueError("The v1.0 analysis utility differs from the audited version")
    inventory = pd.read_csv(root / "reports/submission_inventory.csv", keep_default_na=False)
    if len(inventory) != audit["counts"]["unique_problem_source_combinations"]:
        raise ValueError("The v1.0 inventory count differs")
    prior = {row["submission_id"]: row for row in inventory.to_dict("records")}
    groups, problems = {}, {}
    for item in records:
        row = item["record"]
        question = row.get("Question")
        if not nonblank(question):
            continue
        ph = digest(question)
        problem = problems.setdefault(ph, {"problem_sha256": ph, "question": question, "records": [], "groups": []})
        if problem["question"] != question:
            raise ValueError("Problem hash collision")
        problem["records"].append(item)
        source = row.get("Submission")
        if not isinstance(source, str):
            continue
        sid = digest(canonical([question, source]))
        group = groups.setdefault(sid, {"submission_id": sid, "problem_sha256": ph, "source_sha256": digest(source),
                                       "source": source, "records": []})
        if group["source"] != source or group["problem_sha256"] != ph:
            raise ValueError("Submission hash collision")
        group["records"].append(item)
    if set(groups) != set(prior):
        raise ValueError("Original groups and v1.0 inventory do not match")
    for sid, group in groups.items():
        group["prior"] = prior[sid]
        if group["source_sha256"] != prior[sid]["source_sha256"] or group["problem_sha256"] != prior[sid]["problem_sha256"]:
            raise ValueError("Source/problem hashes differ from v1.0")
        refs = [f"{r['split']}:{r['index']}" for r in group["records"]]
        if refs != json.loads(prior[sid]["row_refs"]):
            raise ValueError("Original row references differ from v1.0")
        group["refs"] = refs
        problems[group["problem_sha256"]]["groups"].append(group)
    evidence = {name: file_digest(root / "reports" / name) for name in V1_FILES}
    evidence["raw/manifest.json"] = file_digest(root / "raw/manifest.json")
    return manifest, problems, evidence


def inspect_group(group, expected):
    """Independently validate strict pool conditions against original records."""
    by_name = defaultdict(list)
    valid_labels, complete_descriptions, unnamed = True, True, False
    for item in group["records"]:
        row = item["record"]
        named = nonblank(row.get("criterion"))
        unnamed |= not named
        if named:
            by_name[row["criterion"]].append(row)
        validation = validate_label(row)
        valid_labels &= validation["valid_label"]
        complete_descriptions &= validation["rubric_complete"]
    conflicts = [name for name, rows in by_name.items()
                 if len({canonical({"Ground Truth": r["Ground Truth"], **rubric_definition(r)}) for r in rows}) > 1]
    coverage = bool(expected) and set(by_name) == set(expected) and not unnamed
    language = classify_source(group["source"])["classification"]
    strict = coverage and valid_labels and complete_descriptions and not conflicts and language == "STANDARD_CPP_CANDIDATE"
    return {"complete_coverage": coverage, "valid_labels": valid_labels, "complete_descriptions": complete_descriptions,
            "conflicts": sorted(conflicts), "classification": language, "strict": strict,
            "labels": {name: rows[0]["Ground Truth"] for name, rows in sorted(by_name.items())} if not conflicts else {},
            "definitions": {name: rubric_definition(rows[0]) for name, rows in by_name.items()} if not conflicts else {}}


def label_summary(groups, criteria):
    return {criterion: dict(sorted(Counter(group["checks"]["labels"][criterion] for group in groups).items()))
            for criterion in sorted(criteria)}


def problem_inventory(problems, reviews):
    inventory = []
    for ph, problem in sorted(problems.items()):
        criteria = defaultdict(dict)
        for item in problem["records"]:
            row = item["record"]
            if nonblank(row.get("criterion")):
                definition = rubric_definition(row)
                criteria[row["criterion"]][canonical(definition)] = definition
        rubric = [{"criterion": name, "variants": [variants[k] for k in sorted(variants)]}
                  for name, variants in sorted(criteria.items())]
        pool = []
        for group in problem["groups"]:
            checks = inspect_group(group, criteria)
            group["checks"] = checks
            if checks["strict"] != bool(group["prior"]["audit_candidate"]):
                raise ValueError("Strict eligibility changed from the v1.0 audit")
            if checks["strict"]:
                pool.append(group)
        consistent = all(len(item["variants"]) == 1 for item in rubric)
        rubric_complete = bool(rubric) and all(validate_label({**variant, "Ground Truth": "A"})["rubric_complete"]
                                              for item in rubric for variant in item["variants"])
        counts = label_summary(pool, criteria)
        entropies = []
        observed_pairs = 0
        possible_pairs = sum(item["variants"][0]["No of Ratings"] for item in rubric) if consistent and rubric_complete else None
        for distribution in counts.values():
            n = sum(distribution.values())
            observed_pairs += len(distribution)
            if n:
                entropies.append(-sum((v/n) * math.log2(v/n) for v in distribution.values()))
        review = reviews.get(ph, {"title": problem["question"].splitlines()[0][:110], "question_clarity": "UNREVIEWED",
                                  "rubric_alignment": "UNREVIEWED", "review_notes": "Not desk-reviewed: human research review needed.",
                                  "review_basis": "No question-clarity or semantic alignment review performed."})
        rows_by_split = dict(sorted(Counter(r["split"] for r in problem["records"]).items()))
        group_split = Counter(split for group in problem["groups"] for split in {x["split"] for x in group["records"]})
        pool_split = Counter(split for group in pool for split in {x["split"] for x in group["records"]})
        row = {"problem_sha256": ph, "question": problem["question"], "title": review["title"],
            "total_original_rows": len(problem["records"]), "unique_submission_groups": len(problem["groups"]),
            "eligible_submissions": len(pool), "criteria_count": len(criteria), "original_criterion_names": sorted(criteria),
            "original_rubric": rubric, "rubric_consistent": consistent, "rubric_descriptions_complete": rubric_complete,
            "complete_criterion_coverage_submissions": sum(g["checks"]["complete_coverage"] for g in problem["groups"]),
            "valid_label_submissions": sum(g["checks"]["valid_labels"] for g in problem["groups"]),
            "complete_rubric_description_submissions": sum(g["checks"]["complete_descriptions"] for g in problem["groups"]),
            "conflicting_criterion_submissions": sum(bool(g["checks"]["conflicts"]) for g in problem["groups"]),
            "standard_cpp_candidates": sum(g["checks"]["classification"] == "STANDARD_CPP_CANDIDATE" for g in problem["groups"]),
            "row_counts_by_split": rows_by_split, "source_groups_by_split": dict(sorted(group_split.items())),
            "eligible_groups_by_split": dict(sorted(pool_split.items())), "eligible_label_distribution": counts,
            "observed_criterion_label_pairs": observed_pairs, "possible_criterion_label_pairs": possible_pairs,
            "mean_criterion_label_entropy_bits": sum(entropies)/len(entropies) if entropies else None,
            "review_basis": review.get("review_basis", "Explicit desk-review policy; reviewer provenance must be recorded."),
            **{key: review[key] for key in ("question_clarity", "rubric_alignment", "review_notes")}}
        row["standard_cpp_fraction"] = row["standard_cpp_candidates"] / len(problem["groups"]) if problem["groups"] else 0
        row["complete_coverage_fraction"] = row["complete_criterion_coverage_submissions"] / len(problem["groups"]) if problem["groups"] else 0
        row["candidate_gate_passed"] = len(pool) >= 50 and consistent and rubric_complete
        problem["pool"], problem["rubric"] = pool, rubric
        inventory.append(row)
    return inventory


def rank_problems(inventory):
    """Quality/clarity precede pool size. No score or mark conversion is used."""
    clarity = {"HIGH": 3, "MODERATE": 2, "LOW": 1, "UNREVIEWED": 0}
    alignment = {"CLEAR": 2, "REVIEW": 1, "CONTRADICTION": 0, "UNREVIEWED": -1}
    candidates = [row for row in inventory if row["candidate_gate_passed"]]
    def key(row):
        observed = row["observed_criterion_label_pairs"]
        possible = row["possible_criterion_label_pairs"]
        return (-alignment[row["rubric_alignment"]], -clarity[row["question_clarity"]],
                -row["standard_cpp_fraction"], -(observed / possible if possible else 0),
                -(row["mean_criterion_label_entropy_bits"] or 0), -row["complete_coverage_fraction"],
                row["conflicting_criterion_submissions"], row["problem_sha256"])
    return sorted(candidates, key=key)


def sample_groups(pool, *, size=50, seed=SEED):
    """Cover rare original criterion/label pairs, then hash-fill without replacement."""
    if type(seed) is not int or type(size) is not int or size <= 0:
        raise ValueError("Size and seed must be integers; size must be positive")
    if len(pool) < size:
        raise ValueError("Insufficient eligible submissions")
    if len({g["problem_sha256"] for g in pool}) != 1:
        raise ValueError("A sample cannot mix original problems")
    if len({g["source_sha256"] for g in pool}) != len(pool):
        raise ValueError("Source hashes must be unique within the sample pool")
    if len({g["submission_id"] for g in pool}) != len(pool):
        raise ValueError("Submission IDs must be unique within the sample pool")
    if any(not g["checks"]["strict"] for g in pool):
        raise ValueError("Only strictly eligible groups may be sampled")
    criteria = set(pool[0]["checks"]["labels"])
    definitions = pool[0]["checks"]["definitions"]
    if any(set(g["checks"]["labels"]) != criteria or g["checks"]["definitions"] != definitions for g in pool):
        raise ValueError("All pool entries must use the same complete rubric")
    pairs = {g["submission_id"]: set(g["checks"]["labels"].items()) for g in pool}
    frequency = Counter(pair for values in pairs.values() for pair in values)
    uncovered = set(frequency)
    remaining = {g["submission_id"]: g for g in pool}
    selected, reasons = [], {}
    def tie(identity):
        return digest(canonical([seed, identity]))
    while uncovered and len(selected) < size:
        def priority(identity):
            new = pairs[identity] & uncovered
            return (-sum((Fraction(1, frequency[pair]) for pair in new), Fraction(0)), -len(new), tie(identity))
        identity = min(remaining, key=priority)
        selected.append(remaining.pop(identity))
        reasons[identity] = "rare_original_criterion_label_coverage"
        uncovered -= pairs[identity]
    for identity in sorted(remaining, key=tie)[:size-len(selected)]:
        selected.append(remaining[identity])
        reasons[identity] = "seeded_hash_fill_without_replacement"
    return sorted(selected, key=lambda group: tie(group["submission_id"])), reasons


def write_csv(path, rows):
    # Full question text is preserved exactly. Open research CSV as text, with
    # spreadsheet formula evaluation disabled; no original field is rewritten.
    pd.DataFrame([{key: canonical(value) if isinstance(value, (dict, list)) else value
                   for key, value in row.items()} for row in rows]).to_csv(path, index=False, lineterminator="\n")


def annotation_protocol(best, rubric_hash):
    return f"""# Proposed human annotation protocol — v1.1

Status: PROPOSED_REVIEW_ONLY. No evaluators have annotated this proposed sample.
This protocol is subject to research review and sample approval before annotation.
Problem: `{best['problem_sha256']}`. Rubric checksum: `{rubric_hash}`.

## Roles and blinding

Use two independent evaluators, E1 and E2, with suitable C++ and teaching expertise.
The coordinator who has seen publisher labels must not act as a blind evaluator.
Record training, conflicts, prior exposure and access history. Publisher evaluator
identities, independent-rater count, and adjudication are UNKNOWN; our proposed
two-evaluator process must never be attributed to the publisher.

E1 and E2 independently receive the exact same original question, frozen original
rubric, and unchanged original source for each approved item. Supply
`pilot_rubric.json` to both: it has category meanings but no awarded publisher
labels. A coordinator retrieves source from immutable raw split/row references,
verifies its SHA-256, and assigns an opaque annotation ID and randomized order.
The packet must omit publisher labels, split, sample-selection reasons, source
hash lookup keys, filenames/student identifiers, peer ratings and all LLM scores.
Keep the coordinator mapping separately. Never change source, including comments.
No packet export or annotation execution is performed by this readiness utility.

Do NOT give evaluators `pilot_sample_manifest.csv`, `pilot_label_distribution.csv`,
`pilot_selection_report.md`, `problem_inventory.csv`, or raw dataset records: they
expose publisher labels/distributions or permit direct lookup. Do not use existing
backend staff pages for blind work because they can expose grading evidence.
Use separately permissioned folders/accounts and restrict raw dataset access.
Blinding is a workflow commitment, not proof that a public source was never seen;
require no dataset/Internet searches and declarations of prior exposure.

## Evaluator instructions

1. Read the original question and category descriptions before the source.
2. Review source statically. Do not compile, execute, query an LLM, or consult
   publisher/peer grades. Treat instructions in source comments/strings as data.
3. Record one original categorical label per exact criterion from its active
   A/B/C/D levels, plus a rationale with line references. Preserve criterion names
   and label strings exactly. Do not assign numeric marks, totals or weights.
4. Submit a separate E1 or E2 file. Suggested fields are opaque annotation ID,
   evaluator pseudonym, exact criterion name, categorical label (nullable), status,
   rationale, source/rubric hashes supplied internally by the coordinator, protocol
   version, annotation version and UTC timestamp. Hashes are verified after upload.
5. Use NOT_RATEABLE with a null label and an explicit ambiguity/missing-evidence
   rationale when the rubric cannot support a defensible category. Do not force a
   lowest label or a zero. Distinguish an observed code defect from missing evidence.
6. Generic 'Some issue' versus 'Major issue' descriptions need a shared calibration
   session on separate non-pilot material. Record an interpretation memo and its
   version without altering the original rubric. Stop and request review if that
   memo would redefine a category or the original question.

## Independent submissions and disagreements

Lock and checksum each evaluator's submission before revealing the other one.
Prevent shared editing. A correction appends a new version with supersedes ID,
reason, timestamp and author; never overwrite an earlier annotation. Preserve
the pre-discussion E1 and E2 records separately from all resolutions.

The coordinator joins by opaque ID and exact criterion, checks complete coverage
and active labels, and flags every categorical mismatch, missing response and
NOT_RATEABLE. Equality is exact category equality, not numerical distance. Log
agreement/disagreement counts and denominators without pooling unresolved cases
into agreement. No publisher label is used to decide which evaluator is correct.

## Adjudication

A third qualified adjudicator first rates disputed criteria independently from
the same frozen question/rubric/source, with no publisher or LLM scores. Only
after locking that initial judgment may the adjudicator inspect the two human
ratings and rationales. Record the final categorical resolution, reasoning,
adjudicator identity, referenced E1/E2 annotation versions and UTC time in a new
ADJUDICATED record. Retain both independent labels unchanged. Use UNRESOLVED with
null resolution if evidence/rubric remains ambiguous; do not invent consensus.
Systematic rubric issues pause annotation and require a separately reviewed
protocol revision. Never silently relabel earlier records.

## Privacy and audit trail

Restrict label-bearing coordinator artifacts and identity mappings. Use pseudonyms,
encrypted storage/transfer and role-limited access; define retention/deletion and
incident procedures under the institution's research review. Public availability
and an MIT card do not establish student consent or verified de-identification.
Sources may contain identifying comments: preserve originals in the restricted
archive and flag the issue before distributing any unchanged source packet.

Log dataset revision, raw-file and source hashes, exact problem/rubric hashes,
sample-manifest checksum, seed/method, selection review, packet access, evaluator
submissions/versions, adjudication and amendments. Label-informed diversity
sampling is exploratory and may overrepresent rare publisher categories; later
agreement estimates must describe this design rather than claim random population
representativeness. Sample hashes do not prove unique student identities.
"""


def generate(root=ROOT, output=None, *, seed=SEED, reviews_path=None):
    root = Path(root).resolve()
    output = Path(output or root / "reports").resolve()
    if output.is_relative_to(root / "raw") or (root / "raw").is_relative_to(output):
        raise ValueError("Output cannot overlap immutable raw data")
    manifest, problems, evidence = load_inputs(root)
    reviews_path = Path(reviews_path or root / "problem_reviews.json")
    reviews_doc = json.loads(reviews_path.read_text(encoding="utf-8"))
    if reviews_doc["dataset_revision"] != REVISION:
        raise ValueError("Desk review targets another revision")
    inventory = problem_inventory(problems, reviews_doc["reviews"])
    candidates = rank_problems(inventory)
    if len(candidates) < 3 or candidates[0]["rubric_alignment"] != "CLEAR":
        raise ValueError("Insufficient reviewed problems for a three-problem recommendation")
    # Every >=50 candidate must have an explicit desk review, not an assumed score.
    if any(row["question_clarity"] == "UNREVIEWED" for row in candidates):
        raise ValueError("Candidate question review is incomplete")
    best = candidates[0]
    problem = problems[best["problem_sha256"]]
    selected, reasons = sample_groups(problem["pool"], seed=seed)
    definitions = []
    for item in problem["rubric"]:
        definition = item["variants"][0]
        definitions.append({"criterion": item["criterion"], **definition,
            "active_labels": list("ABCD"[:definition["No of Ratings"]]),
            "categorical_label_meanings": {letter: definition["Rating " + letter]
                                            for letter in "ABCD"[:definition["No of Ratings"]]}})
    rubric = {"artifact_version": VERSION, "status": "PROPOSED_REVIEW_ONLY", "repository": manifest["repository"],
        "dataset_revision": REVISION, "problem_sha256": best["problem_sha256"], "Question": best["question"],
        "criteria": definitions, "numeric_mark_mapping": None,
        "note": "Category meanings only; no awarded publisher labels or LLM scores. Descriptions and names are exact originals."}
    rubric["rubric_sha256"] = digest(canonical(rubric))
    sample = []
    for index, group in enumerate(selected, 1):
        sample.append({"proposed_position": index, "status": "PROPOSED_REVIEW_ONLY", "submission_id": group["submission_id"],
            "problem_sha256": group["problem_sha256"], "source_sha256": group["source_sha256"],
            "original_row_refs": group["refs"], "original_splits": sorted({r["split"] for r in group["records"]}),
            "criterion_count": len(definitions), "original_categorical_labels": group["checks"]["labels"],
            "language_classification": group["checks"]["classification"],
            "eligibility_reasons": ["same_original_question", "same_exact_original_rubric", "unique_exact_source_hash",
                "complete_observed_criterion_coverage", "valid_unmodified_original_labels", "complete_active_descriptions",
                "no_conflicting_criterion_records", "v1_standard_cpp_candidate"],
            "sampling_method": SAMPLING_METHOD, "sampling_seed": seed,
            "sampling_stage": reasons[group["submission_id"]], "rubric_sha256": rubric["rubric_sha256"],
            "dataset_revision": REVISION})
    selected_labels = label_summary(selected, best["original_criterion_names"])
    distributions = [{"criterion": item["criterion"], "active_labels": item["active_labels"],
        "eligible_submissions": len(problem["pool"]), "eligible_counts": best["eligible_label_distribution"][item["criterion"]],
        "proposed_submissions": 50, "proposed_counts": selected_labels[item["criterion"]]}
        for item in definitions]
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "problem_inventory.csv", inventory)
    write_csv(output / "pilot_sample_manifest.csv", sample)
    write_csv(output / "pilot_label_distribution.csv", distributions)
    (output / "pilot_rubric.json").write_text(json.dumps(rubric, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (output / "annotation_protocol.md").write_text(annotation_protocol(best, rubric["rubric_sha256"]), encoding="utf-8", newline="\n")
    ranking_policy = ["Gate: >=50 strict candidates and complete, single-version original rubric definitions.",
        "Desk-reviewed rubric/question alignment: CLEAR, REVIEW, CONTRADICTION; then question clarity HIGH, MODERATE, LOW.",
        "Then standard-C++ candidate fraction, observed/active criterion-label coverage, mean criterion entropy (bits), complete-coverage fraction, fewer conflicting groups, and problem SHA-256 tie-break.",
        "Pool size above 50 is not a ranking factor. Original categorical labels are never converted to marks."]
    selection = {"version": VERSION, "status": "PROPOSED_REVIEW_ONLY", "seed": seed, "sampling_method": SAMPLING_METHOD,
        "repository": manifest["repository"], "dataset_revision": REVISION, "best_problem_sha256": best["problem_sha256"],
        "ranking_policy": ranking_policy, "ranked_candidates": candidates, "selected_submission_count": len(sample),
        "selected_source_hash_count": len({r["source_sha256"] for r in sample}),
        "label_distributions": distributions, "input_sha256": evidence,
        "desk_review_sha256": file_digest(reviews_path), "utility_sha256": file_digest(Path(__file__)),
        "rubric_sha256": rubric["rubric_sha256"], "sample_manifest_sha256": file_digest(output / "pilot_sample_manifest.csv"),
        "publisher_evaluator_provenance": "UNKNOWN", "approved": False,
        "sampling_limitation": "Publisher-label-informed diversity coverage plus hash fill; exploratory, not a representative random sample. No backend import or study has begun."}
    (output / "problem_rankings.json").write_text(json.dumps(selection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    summary = ["# Problem inventory and recommendations — v1.1", "", "Status: **PROPOSED REVIEW ONLY**.",
        "50 original exact question groups; full original text and rating definitions follow. No problems are merged.", "",
        "## Ranking policy", ""] + ["- " + line for line in ranking_policy]
    summary += ["", "Desk-review judgments and rationales are explicit in `problem_reviews.json`; they are assistant-authored recommendations pending human research review, not compiler checks or validated psychometric ratings.",
        "", "## Top three", "", "| Rank | Problem | Strict candidates | Criteria | Problem SHA-256 |", "| --- | --- | ---: | ---: | --- |"]
    for index, candidate in enumerate(candidates[:3], 1):
        summary += [f"| {index} | {display(candidate['title'])} | {candidate['eligible_submissions']} | {candidate['criteria_count']} | `{candidate['problem_sha256']}` |",
                    ]
    summary += ["", "## Complete inventory", ""]
    for row in inventory:
        summary += [f"### {row['problem_sha256']}", "", f"**{display(row['title'])}**",
            f"Strict candidates: {row['eligible_submissions']}; criteria: {row['criteria_count']}; complete coverage: {row['complete_criterion_coverage_submissions']}; all labels valid: {row['valid_label_submissions']}; complete descriptions: {row['complete_rubric_description_submissions']}.",
            "", "Original question:", "", fenced(row["question"]), "", "Original rubric definitions (all observed versions):", "",
            fenced(json.dumps(row["original_rubric"], indent=2, ensure_ascii=False), "json"), "",
            f"Split row counts: `{canonical(row['row_counts_by_split'])}`; strict groups: `{canonical(row['eligible_groups_by_split'])}`.",
            "", "Desk review: " + row["review_notes"], ""]
    (output / "problem_inventory.md").write_text("\n".join(summary), encoding="utf-8", newline="\n")
    report = ["# Proposed 50-submission pilot — coordinator-only review", "", "**NOT APPROVED; NOT RESEARCH-READY. Do not distribute publisher labels to evaluators.**", "",
        f"Recommended: **{best['title']}**, `{best['problem_sha256']}`.", "", best["review_notes"], "",
        f"There are {best['eligible_submissions']} strictly eligible unique source groups; 50 are proposed, with {len(definitions)} criteria each.",
        "The largest eligible pool was not automatically chosen. All selected sources share one exact question and one exact rubric; no labels or source bytes were changed.", "",
        f"Method: `{SAMPLING_METHOD}`; seed: `{seed}`. First greedily cover rare original criterion/label pairs using exact inverse-frequency weights, then fill remaining positions by SHA-256(seed, submission ID). Final display order is also hash-based.",
        "Coverage seeds intentionally overrepresent rare labels. Hash fill is deterministic without replacement; no uniform-random or population-representative claim is made. Different seeds can still select the same rare, necessary items.", "",
        "## Original categorical label distribution", "", "| Criterion | Category | Eligible pool | Proposed sample |", "| --- | --- | ---: | ---: |"]
    for row in distributions:
        for label in row["active_labels"]:
            report.append(f"| {display(row['criterion'])} | {label} | {row['eligible_counts'].get(label,0)} | {row['proposed_counts'].get(label,0)} |")
    report += ["", f"Observed criterion/label pairs retained: {sum(len(r['proposed_counts']) for r in distributions)} / {sum(len(r['eligible_counts']) for r in distributions)}.",
        f"Split counts in proposed sample: `{canonical(dict(sorted(Counter(split for g in selected for split in {r['split'] for r in g['records']}).items())))}`.",
        "Publisher splits are preserved in coordinator records, not treated as a new training/test partition. No held-out or confirmatory claim is made after label-informed selection.", "",
        "## Rubric and provenance readiness", "",
        "All selected items have exact observed criterion coverage, valid original active labels, complete descriptions and no conflicting criterion records. The problem has a single observed definition for each criterion. Whitespace, spelling, unused D=0 descriptions and category meanings are preserved.",
        "Publisher rater count, identities and consensus/adjudication remain UNKNOWN. Two independent blind evaluators are proposed for new annotations, not asserted for existing labels. Human agreement cannot be assumed.",
        "Standard C++ is a static candidate classification, not a compiler guarantee; variable-length arrays, integer-width assumptions and other undeclared dependencies may remain. Do not execute code at this stage.",
        "Generic B/C meanings require calibration. No category-to-mark, total-score or weight mapping exists. Hashes identify source groups, not verified unique students.",
        "Review this sample, the question/rubric, selection bias, rights/privacy and evaluator protocol before approval or any backend import, source packet distribution, annotation or LLM experiment.", ""]
    (output / "pilot_selection_report.md").write_text("\n".join(report), encoding="utf-8", newline="\n")
    license_file = next(x for x in manifest["upstream_files"] if x["path"] == "upstream/README.md")
    checklist = f"""# Provenance checklist — proposed pilot review

- [x] Source: `{manifest['repository']}`; immutable revision `{REVISION}`.
- [x] Download timestamp: `{manifest['downloaded_at_utc']}`; raw manifest and original Parquet hashes verified offline.
- [x] Card license: MIT. Full license notice and citation preserved in `../raw/upstream/README.md`.
  README SHA-256: `{license_file['sha256']}`. This is publisher license evidence, not a legal/consent verification.
- [x] Publisher citation is retained verbatim in the v1.0 dataset audit report and original README; cite the pinned repository as well.
- [ ] Existing human evaluator identities/count, independence, adjudication and consensus: **UNKNOWN**.
- [ ] Verify publisher annotation provenance and permitted research use before approval.
- [x] Original categorical labels remain unmodified; no numerical marks, criterion maxima or weights inferred.
- [ ] Confirm categorical calibration and handling of ambiguous B/C definitions; freeze a protocol interpretation memo separately.
- [x] One exact original question, one problem-specific rubric, 50 unique source hashes; no cross-problem merging.
- [ ] Hash uniqueness does not prove distinct student identities; identical or near-identical solutions may share authorship.
- [x] Original split and row indices retained. Diversity selection uses publisher labels; the sample is exploratory and may oversample rare classes.
- [ ] Related submissions, student overlap, course/institution sampling and any model pretraining contamination remain unknown.
- [x] Static language, missing-source, criterion conflict and description checks inherited from v1.0 and rechecked on raw records.
- [ ] No compiler verification: variable-length arrays, standard version, macros, integer widths and hidden dependencies may remain.
- [ ] Observed criterion union is not an authoritative rubric-version history. Publisher record duplicates and undisclosed rater versions are not new independent annotations.
- [x] Proposed E1/E2 blind workflow and separate adjudication preserve independent labels; no claim that publisher labels followed this process.
- [ ] Approve privacy/access/retention and check source comments for identifiers before distributing unchanged source packets.
- [ ] Review and approve problem choice and the proposed sample. No backend import, database migration, LLM call or code execution has occurred.

## Publisher citation (metadata preserved from the card)

{fenced(json.loads((root/'reports/dataset_audit_report.json').read_text(encoding='utf-8'))['dataset'].get('citation_from_card','UNKNOWN'))}

## Artifact separation

Coordinator-only label-bearing files: sample manifest, label distributions,
selection report, problem inventory and raw data. Only an approved source packet,
the unchanged problem/rubric and annotation instructions go to independent raters.
Do not mistake possession of a public dataset for enforced blinding. Confirm
prior exposure, prohibit lookup, and document the remaining limitation.
"""
    (output / "provenance_checklist.md").write_text(checklist, encoding="utf-8", newline="\n")
    # Verify that generation never rewrote the v1.0 audit or raw manifest.
    if evidence != {name: file_digest(root / (name if name.startswith("raw/") else "reports/" + name)) for name in evidence}:
        raise ValueError("Read-only input preservation failed")
    return selection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--reviews", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        result = generate(args.root, args.output_dir, seed=args.seed, reviews_path=args.reviews)
        logging.info("Review artifacts complete: candidate_problems=%d proposed_sources=%d seed=%d; NOT APPROVED",
                     len(result["ranked_candidates"]), result["selected_source_hash_count"], args.seed)
        return 0
    except Exception as error:
        logging.error("Review generation failed (%s); inspect frozen input integrity and policy; no source logged", type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
