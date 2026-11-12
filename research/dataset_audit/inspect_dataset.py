"""Read-only CodeGraderBench audit, v1.0. No backend imports or code execution."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import logging
import math
import os
from pathlib import Path
import re
import sys

import pandas as pd

VERSION = "1.0"
CLASSIFICATIONS = ("STANDARD_CPP_CANDIDATE", "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY", "INCOMPLETE_SOURCE", "UNKNOWN")
REPOSITORY = "CodeGraderBench/CodeGraderBench"
ROOT = Path(__file__).resolve().parent
REQUIRED = {"Question", "Submission", "criterion", "No of Ratings", "Ground Truth",
            "Rating A", "Rating B", "Rating C", "Rating D"}
LABELS = "ABCD"
STANDARD_HEADERS = set("""algorithm any array atomic barrier bit bitset charconv chrono codecvt
compare complex concepts condition_variable coroutine deque exception execution expected filesystem
format forward_list fstream functional future initializer_list iomanip ios iosfwd iostream istream
iterator latch limits list locale map memory memory_resource mutex new numbers numeric optional ostream
queue random ranges ratio regex scoped_allocator semaphore set shared_mutex source_location span
sstream stack stdexcept stop_token streambuf string string_view strstream syncstream system_error thread
tuple type_traits typeindex typeinfo unordered_map unordered_set utility valarray variant vector version
cassert cctype cerrno cfenv cfloat cinttypes ciso646 climits clocale cmath csetjmp csignal cstdalign
cstdarg cstdbool cstddef cstdint cstdio cstdlib cstring ctgmath ctime cuchar cwchar cwctype
assert.h ctype.h errno.h fenv.h float.h inttypes.h iso646.h limits.h locale.h math.h setjmp.h
signal.h stdalign.h stdarg.h stdbool.h stddef.h stdint.h stdio.h stdlib.h string.h tgmath.h
time.h uchar.h wchar.h wctype.h""".split())


def digest(value: str) -> str:
    """Hash exact UTF-8 text: no newline, Unicode, or whitespace normalization."""
    return hashlib.sha256(value.encode("utf-8", errors="strict")).hexdigest()


def canonical(value) -> str:
    def clean(item):
        if missing(item):
            return None
        if isinstance(item, dict):
            return {key: clean(val) for key, val in item.items()}
        if isinstance(item, (list, tuple)):
            return [clean(val) for val in item]
        return item
    return json.dumps(clean(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def missing(value) -> bool:
    return value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value))


def text(value) -> str | None:
    return value if isinstance(value, str) else None


def nonblank(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def mask_code(source: str) -> tuple[str, bool]:
    """Mask comments/literals so their braces, includes, and main() do not count."""
    result, i, incomplete = list(source), 0, False
    while i < len(source):
        start = i
        if source.startswith("//", i):
            end = source.find("\n", i)
            i = len(source) if end < 0 else end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            incomplete |= end < 0
            i = len(source) if end < 0 else end + 2
        elif source.startswith('R"', i) and (match := re.match(r'R"([^ ()\\\t\r\n]{0,16})\(', source[i:])):
            closing = ")" + match[1] + '"'
            end = source.find(closing, i + match.end())
            incomplete |= end < 0
            i = len(source) if end < 0 else end + len(closing)
        elif source[i] in "\"'":
            # C++ digit separators are not character literals.
            if source[i] == "'" and i > 0 and source[i-1].isalnum() and i+1 < len(source) and source[i+1].isalnum():
                i += 1
                continue
            quote, i, closed = source[i], i + 1, False
            while i < len(source):
                if source[i] == "\\":
                    i += 2
                    continue
                if source[i] == quote:
                    i += 1
                    closed = True
                    break
                if source[i] == "\n":
                    break
                i += 1
            incomplete |= not closed
        else:
            i += 1
            continue
        for pos in range(start, min(i, len(source))):
            if source[pos] not in "\r\n":
                result[pos] = " "
    return "".join(result), incomplete


def classify_source(source) -> dict:
    flags = []
    if not isinstance(source, str) or not source.strip():
        return {"classification": "INCOMPLETE_SOURCE", "flags": ["empty_or_missing_source"],
                "headers": [], "nonstandard_headers": [], "simplecpp": False, "custom_macros": []}
    code, unclosed = mask_code(source)
    headers = [match[2] for match in re.finditer(r'^\s*#\s*include\s*([<"])([^>"\r\n]+)[>"]', source, re.M)
               if "#" in code[match.start():match.start() + match[0].index("#") + 1]]
    nonstandard = sorted({header for header in headers if header not in STANDARD_HEADERS})
    simplecpp = any("simplecpp" in header.lower() for header in headers) or bool(re.search(r'\bsimplecpp\b', code))
    macros = sorted(set(re.findall(r'\bmain_program\b|\brepeat\s*(?=\()', code)))
    main = bool(re.search(r'\b(?:int|auto|signed)\s+main\s*\([^;{}]*\)\s*(?:noexcept(?:\s*\([^)]*\))?\s*)?(?:->\s*int\s*)?\{', code))
    cpp = bool(re.search(r'\bstd\s*::|\b(?:cout|cin|constexpr|template|namespace|nullptr)\b', code)
               or any(header in STANDARD_HEADERS and not header.endswith(".h") and not header.startswith("c")
                      for header in headers) or "iostream" in headers or simplecpp or macros)
    other_language = bool(re.search(r'^\s*(?:def\s+\w+\s*\(|import\s+\w+|from\s+\w+\s+import|public\s+class\s+)', code, re.M))
    stack, mismatched = [], False
    for char in code:
        if char in "({[":
            stack.append(char)
        elif char in ")}]":
            if not stack or stack.pop() != {")": "(", "}": "{", "]": "["}[char]:
                mismatched = True
    if not main:
        flags.append("missing_standard_main")
    if unclosed or stack or mismatched or re.search(r'^\s*(?:\.\.\.|\[truncated\]|<truncated>)\s*$', code, re.M | re.I):
        flags.append("possible_truncation_or_delimiter_error")
    if other_language:
        flags.append("apparent_non_cpp")
    if simplecpp:
        flags.append("simplecpp")
    if nonstandard:
        flags.append("nonstandard_or_custom_header")
    if macros:
        flags.append("educational_macro")
    if other_language:
        category = "UNKNOWN"
    elif "possible_truncation_or_delimiter_error" in flags:
        category = "INCOMPLETE_SOURCE"
    elif simplecpp or nonstandard or macros:
        category = "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY"
    elif not main:
        category = "INCOMPLETE_SOURCE"
    elif cpp:
        category = "STANDARD_CPP_CANDIDATE"
    else:
        category = "UNKNOWN"
    return {"classification": category, "flags": flags, "headers": sorted(set(headers)),
            "nonstandard_headers": nonstandard, "simplecpp": simplecpp, "custom_macros": macros}


def validate_label(row: dict) -> dict:
    n = row.get("No of Ratings")
    levels_valid = type(n) is int and 1 <= n <= 4
    allowed = list(LABELS[:n]) if levels_valid else []
    label = row.get("Ground Truth")
    valid = isinstance(label, str) and label in allowed
    absent = [letter for letter in allowed if not nonblank(row.get("Rating " + letter))
              or row["Rating " + letter].strip() == "0"]
    reasons = ([] if levels_valid else ["invalid_rating_level_count"])
    if not valid:
        reasons.append("missing_label" if missing(label) or label == "" else "invalid_label")
    if absent:
        reasons.append("missing_active_rating_description")
    return {"valid_label": valid, "levels_valid": levels_valid, "allowed_labels": allowed,
            "missing_descriptions": absent, "rubric_complete": levels_valid and not absent,
            "reasons": reasons}


def acquire(raw_dir: Path, revision: str = "main") -> dict:
    """Pin a commit, load through datasets, and exclusively create raw evidence."""
    os.environ["HF_HOME"] = str(raw_dir.resolve() / "cache" / "home")
    os.environ["HF_HUB_CACHE"] = str(raw_dir.resolve() / "cache" / "hub")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    from datasets import load_dataset
    from huggingface_hub import HfApi, hf_hub_download

    raw_dir.mkdir(parents=True, exist_ok=True)
    if (raw_dir / "manifest.json").exists():
        raise ValueError("Raw manifest already exists; use --offline or a new --raw-dir")
    if (raw_dir / "records.jsonl").exists():
        raise ValueError("Partial raw acquisition exists; use a new --raw-dir; originals will not be overwritten")
    api = HfApi(token=False)
    info = api.dataset_info(REPOSITORY, revision=revision)
    sha = info.sha
    cache = str(raw_dir / "cache")
    # Preserve exact upstream bytes as well as the parsed library view.
    upstream_files = []
    for sibling in sorted(info.siblings, key=lambda item: item.rfilename):
        name = sibling.rfilename
        target = raw_dir / "upstream" / name
        if not target.resolve().is_relative_to((raw_dir / "upstream").resolve()):
            raise ValueError("Unsafe upstream filename")
        downloaded = hf_hub_download(REPOSITORY, name, repo_type="dataset", revision=sha,
                                     cache_dir=cache, token=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(Path(downloaded).read_bytes())
        upstream_files.append({"path": target.relative_to(raw_dir).as_posix(),
                               "bytes": target.stat().st_size, "sha256": file_digest(target)})
    dataset = load_dataset(REPOSITORY, revision=sha, cache_dir=cache, token=False)
    splits = {}
    with (raw_dir / "records.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
        for split in sorted(dataset):
            part = dataset[split]
            splits[split] = {"actual_rows": len(part), "features": part.features.to_dict(),
                             "dataset_version": str(part.info.version), "fingerprint": part._fingerprint,
                             "license": part.info.license, "citation": part.info.citation}
            for index, row in enumerate(part):
                stream.write(canonical({"split": split, "index": index, "record": row}) + "\n")
    card = info.card_data.to_dict() if info.card_data else {}
    manifest = {"repository": REPOSITORY, "requested_revision": revision, "resolved_revision": sha,
                "downloaded_at_utc": datetime.now(timezone.utc).isoformat(), "splits": splits,
                "card_metadata": card, "upstream_files": upstream_files,
                "records_sha256": file_digest(raw_dir / "records.jsonl"),
                "acquisition_library_versions": {name: version(name) for name in ("datasets", "pandas", "huggingface_hub")}}
    with (raw_dir / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


def read_raw(raw_dir: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest["repository"] != REPOSITORY or file_digest(raw_dir / "records.jsonl") != manifest["records_sha256"]:
        raise ValueError("Raw record integrity verification failed")
    for item in manifest["upstream_files"]:
        path = (raw_dir / item["path"]).resolve()
        if not path.is_relative_to(raw_dir.resolve()) or file_digest(path) != item["sha256"]:
            raise ValueError("Upstream file integrity verification failed")
    records = [json.loads(line) for line in (raw_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    actual = Counter(item["split"] for item in records)
    if set(actual) - set(manifest["splits"]) or any(actual[key] != value["actual_rows"] for key, value in manifest["splits"].items()):
        raise ValueError("Raw split counts differ from acquisition manifest")
    for split in manifest["splits"]:
        if [r["index"] for r in records if r["split"] == split] != list(range(actual[split])):
            raise ValueError("Raw split row indices are not consecutive")
    return manifest, records


def analyze(records: list[dict], metadata: dict | None = None) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Derived frames never mutate input records. Unknown authorship stays unknown."""
    groups, problem_criteria, criterion_rows = defaultdict(list), defaultdict(set), defaultdict(list)
    exclusions, seen_rows, hashes, nonempty_hashes, problems = [], {}, set(), set(), set()
    exact_duplicates = 0
    row_stats = Counter()
    label_distribution = Counter()
    rating_distribution = Counter()
    missing_fields = Counter()
    def exclude(ref, group_id, reason):
        exclusions.append({"row_ref": ref, "submission_id": group_id, "reason": reason})
    for item in records:
        row = item["record"]
        absent_fields = REQUIRED - set(row)
        if absent_fields:
            raise ValueError("Required dataset columns are absent; inspect the schema before auditing")
        for key, value in row.items():
            if missing(value) or value == "":
                missing_fields[key] += 1
        label_distribution[canonical(row.get("Ground Truth"))] += 1
        rating_distribution[canonical(row.get("No of Ratings"))] += 1
        ref = f"{item['split']}:{item['index']}"
        problem, source, criterion = (row.get(key) for key in ("Question", "Submission", "criterion"))
        source_hash = digest(source) if isinstance(source, str) else None
        if source_hash:
            hashes.add(source_hash)
            if source.strip():
                nonempty_hashes.add(source_hash)
        if nonblank(problem):
            problems.add(problem)
            if nonblank(criterion):
                problem_criteria[problem].add(criterion)
        valid = validate_label(row)
        row_stats["valid_label_rows"] += valid["valid_label"]
        row_stats["complete_rubric_rows"] += valid["rubric_complete"]
        group_id = digest(canonical([problem, source])) if nonblank(problem) and isinstance(source, str) else ""
        identity = canonical(row)
        duplicate_of = seen_rows.get(identity)
        if duplicate_of is None:
            seen_rows[identity] = ref
        else:
            exact_duplicates += 1
            exclude(ref, group_id, "exact_duplicate_record_of:" + duplicate_of)
        for reason in valid["reasons"]:
            exclude(ref, group_id, reason)
        if not nonblank(criterion):
            exclude(ref, group_id, "missing_criterion")
            row_stats["missing_criterion_rows"] += 1
        if not nonblank(problem):
            exclude(ref, group_id, "missing_problem")
        if not isinstance(source, str):
            exclude(ref, group_id, "missing_or_nontext_source")
        if not group_id:
            row_stats["ungroupable_rows"] += 1
        else:
            groups[(problem, source)].append({"ref": ref, "row": row, "validation": valid,
                                            "duplicate": duplicate_of is not None, "group_id": group_id})
        if nonblank(problem) and nonblank(criterion):
            criterion_rows[(problem, criterion)].append({"ref": ref, "row": row, "validation": valid,
                                                        "group_id": group_id})
    inventories = []
    repeated_criteria, conflicting_criteria = 0, 0
    all_flags = Counter()
    for (problem, source), rows in sorted(groups.items(), key=lambda pair: digest(canonical(pair[0]))):
        classification = classify_source(source)
        all_flags.update(classification["flags"])
        by_criterion = defaultdict(list)
        for item in rows:
            if nonblank(item["row"].get("criterion")):
                by_criterion[item["row"]["criterion"]].append(item)
        expected = problem_criteria[problem]
        absent = sorted(expected - set(by_criterion))
        conflicts = []
        for criterion, items in by_criterion.items():
            repeated_criteria += max(0, len(items) - 1)
            signatures = {canonical({key: item["row"].get(key) for key in
                          ("Ground Truth", "No of Ratings", "Rating A", "Rating B", "Rating C", "Rating D")}) for item in items}
            if len(signatures) > 1:
                conflicts.append(criterion)
                conflicting_criteria += 1
        all_labels = all(item["validation"]["valid_label"] for item in rows)
        all_rubrics = all(item["validation"]["rubric_complete"] for item in rows)
        missing_names = any(not nonblank(item["row"].get("criterion")) for item in rows)
        complete = bool(expected) and not absent and not missing_names and not conflicts
        reasons = []
        if classification["classification"] != "STANDARD_CPP_CANDIDATE":
            reasons.append("language:" + classification["classification"])
        if absent:
            reasons.append("missing_problem_criteria")
        if missing_names:
            reasons.append("missing_criterion")
        if conflicts:
            reasons.append("conflicting_criterion_records")
        if not all_labels:
            reasons.append("invalid_or_missing_criterion_labels")
        if not all_rubrics:
            reasons.append("incomplete_rating_descriptions")
        for item in rows:
            for reason in reasons:
                exclude(item["ref"], item["group_id"], reason)
        inventories.append({"submission_id": rows[0]["group_id"], "problem_sha256": digest(problem),
            "source_sha256": digest(source), "source_utf8_bytes": len(source.encode("utf-8")),
            "row_count": len(rows), "row_refs": canonical([item["ref"] for item in rows]),
            "original_ids": canonical([{key: value for key, value in item["row"].items()
                if key.lower() in {"id", "row_id", "submission_id", "student_id"}} for item in rows]),
            "splits": canonical(sorted({item["ref"].split(":")[0] for item in rows})),
            "criteria_count": len(by_criterion), "expected_criteria_count": len(expected),
            "missing_criteria": canonical(absent), "conflicting_criteria": canonical(sorted(conflicts)),
            "criteria_complete": complete, "all_labels_valid": all_labels, "all_rubrics_complete": all_rubrics,
            **{key: canonical(value) if isinstance(value, list) else value for key, value in classification.items()},
            "audit_candidate": not reasons, "exclusion_reasons": canonical(reasons)})
    criteria_inventory = []
    for (problem, criterion), items in sorted(criterion_rows.items(), key=lambda pair: (digest(pair[0][0]), pair[0][1])):
        rubric_variants = {canonical({key: item["row"].get(key) for key in
                           ("No of Ratings", "Rating A", "Rating B", "Rating C", "Rating D")}) for item in items}
        distribution = Counter(canonical(item["row"].get("Ground Truth")) for item in items)
        criteria_inventory.append({"problem_sha256": digest(problem), "criterion": criterion,
            "record_count": len(items), "unique_submissions": len({item["group_id"] for item in items if item["group_id"]}),
            "valid_label_rows": sum(item["validation"]["valid_label"] for item in items),
            "invalid_label_rows": sum(not item["validation"]["valid_label"] for item in items),
            "complete_rubric_rows": sum(item["validation"]["rubric_complete"] for item in items),
            "missing_active_rating_descriptions_by_level": canonical(dict(sorted(Counter(letter for item in items
                for letter in item["validation"]["missing_descriptions"]).items()))),
            "rating_level_distribution": canonical(dict(sorted(Counter(canonical(item["row"].get("No of Ratings")) for item in items).items()))),
            "label_distribution_including_duplicates": canonical(dict(sorted(distribution.items()))),
            "rubric_variant_count": len(rubric_variants), "rubric_variants": canonical(sorted(rubric_variants)),
            "row_refs": canonical([item["ref"] for item in items])})
    frame = pd.DataFrame(inventories)
    candidate_count = sum(row["audit_candidate"] for row in inventories)
    report = {"audit_version": VERSION, "dataset": metadata or {},
        "counts": {"total_rows": len(records), "problem_count": len(problems),
            "unique_source_hashes_including_empty": len(hashes), "unique_nonempty_source_hashes": len(nonempty_hashes),
            "unique_problem_source_combinations": len(groups), "exact_duplicate_rows": exact_duplicates,
            "repeated_submission_criterion_rows": repeated_criteria, "conflicting_submission_criteria": conflicting_criteria,
            "ungroupable_rows": row_stats["ungroupable_rows"], "missing_criterion_rows": row_stats["missing_criterion_rows"],
            "valid_categorical_label_rows": row_stats["valid_label_rows"],
            "invalid_categorical_label_rows": len(records) - row_stats["valid_label_rows"],
            "complete_rubric_description_rows": row_stats["complete_rubric_rows"],
            "submissions_all_labels_valid": sum(row["all_labels_valid"] for row in inventories),
            "submissions_complete_rubric_descriptions": sum(row["all_rubrics_complete"] for row in inventories),
            "submissions_complete_criteria_labels_and_descriptions": sum(row["criteria_complete"] and row["all_labels_valid"] and row["all_rubrics_complete"] for row in inventories),
            "cross_split_submission_groups": sum(len(json.loads(row["splits"])) > 1 for row in inventories),
            "problem_scoped_criteria": len(criteria_inventory),
            "criteria_with_inconsistent_rubric_definitions": sum(row["rubric_variant_count"] > 1 for row in criteria_inventory),
            "incomplete_submission_criterion_sets": sum(not row["criteria_complete"] for row in inventories),
            "standard_cpp_candidates": sum(row["classification"] == "STANDARD_CPP_CANDIDATE" for row in inventories),
            "cpp_like_unique_submissions": sum(row["classification"] in {"STANDARD_CPP_CANDIDATE", "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY"} for row in inventories),
            "simplecpp_submissions": sum(row["simplecpp"] for row in inventories),
            "simplecpp_or_custom_library_submissions": sum(row["simplecpp"] or bool(json.loads(row["nonstandard_headers"])) or bool(json.loads(row["custom_macros"])) for row in inventories),
            "audit_candidates": candidate_count},
        "missing_values_by_field": dict(sorted(missing_fields.items())),
        "grade_distribution_original_values_including_duplicates": dict(sorted(label_distribution.items())),
        "rating_level_distribution": dict(sorted(rating_distribution.items())),
        "criterion_inventory": [{**row,
            "label_distribution_including_duplicates": json.loads(row["label_distribution_including_duplicates"]),
            "rating_level_distribution": json.loads(row["rating_level_distribution"]),
            "missing_active_rating_descriptions_by_level": json.loads(row["missing_active_rating_descriptions_by_level"]),
            "rubric_variants": [json.loads(value) for value in json.loads(row["rubric_variants"])]}
            for row in criteria_inventory],
        "problems": [{"problem_sha256": digest(problem),
            "observed_criteria": sorted(problem_criteria[problem]),
            "unique_submission_groups": sum(row["problem_sha256"] == digest(problem) for row in inventories),
            "audit_candidates": sum(row["problem_sha256"] == digest(problem) and row["audit_candidate"] for row in inventories)}
            for problem in sorted(problems, key=digest)],
        "compatibility_counts": {category: sum(row["classification"] == category for row in inventories)
                                 for category in CLASSIFICATIONS},
        "source_flag_counts": dict(sorted(all_flags.items())),
        "criteria_per_submission_distribution": dict(sorted(Counter(str(row["criteria_count"]) for row in inventories).items())),
        "exclusion_counts_by_row_reason": dict(sorted(Counter(item["reason"].split(":", 1)[0] for item in exclusions).items())),
        "human_annotation_provenance": {"human_assigned_criterion_labels": "CLAIMED_BY_DATASET_CARD; NOT_INDEPENDENTLY_VERIFIED",
            "independent_evaluator_count": "UNKNOWN", "evaluator_identities": "UNKNOWN", "adjudication_or_consensus": "UNKNOWN",
            "available_record_fields": sorted({key for item in records for key in item["record"]}),
            "note": "No of Ratings describes rubric levels, never number of human raters. Categorical labels remain unchanged; no marks are inferred."},
        "sampling": {"target_unique_submissions": 50, "audit_candidate_count": candidate_count,
            "fifty_audit_candidates_available": candidate_count >= 50, "final_records_selected": 0,
            "eligibility_definition": "Exact problem/source group with STANDARD_CPP_CANDIDATE, full observed problem criterion union, valid original labels, active rating descriptions, and no conflicting criterion records.",
            "human_reference_provenance_verified": False,
            "pilot_ready": False,
            "note": "A candidate count is not approval to import or run a pilot. Human provenance, curriculum fit and static language decisions require review."},
        "methods": {"grouping": "Exact Question plus exact Submission text; UTF-8 SHA-256 identifiers. No whitespace/line-ending/case normalization; cross-split grouping allowed with all row indices retained.",
            "duplicate_definition": "Exact complete original row values excluding split/index envelope. Repeated criterion count additionally includes differing labels/descriptions.",
            "criteria_completeness": "Observed union of exact nonempty criterion names per exact problem, not a publisher-specified authoritative criterion list.",
            "language": "Lexical masking of comments/literals; include allowlist and explicit educational macros; main signature; balanced delimiters; explicit truncation markers. Heuristic only, no compiler verification.",
            "rating_levels": "Integer 1..4; allowed original labels are first N of ABCD. Active descriptions must be nonblank strings other than sentinel 0. Unused levels may be 0.",
            "distributions": "Raw row counts include duplicates. Submission counts are separately deduplicated; criterion definitions remain problem scoped."},
        "limitations": ["Exact code identity cannot distinguish different students who submitted identical code to the same problem; these are observable source groups, not verified student identities.",
            "Static checks can miss macros, syntax errors, undeclared dependencies and truncation; STANDARD_CPP_CANDIDATE never means compiled or executable.",
            "C-compatible code without positive C++ evidence is UNKNOWN; missing entry points may be intentional function-only submissions.",
            "The observed criterion union may overestimate required coverage if assignments/rubrics have undisclosed versions.",
            "Human provenance is a publisher claim. Independent evaluator count, identity, agreement and adjudication are unknown without row-level metadata.",
            "Categorical labels have no verified numeric mapping or criterion maximum marks. No A/B/C/D-to-mark conversion is performed.",
            "No alternate dataset, final sample, importer, provider call, compilation, execution or backend/database change is included."]}
    return report, frame, pd.DataFrame(criteria_inventory), pd.DataFrame(exclusions, columns=["row_ref", "submission_id", "reason"])


def write_reports(report, submissions, criteria, exclusions, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    report = {key: value for key, value in report.items() if key != "analysis_sha256"}
    report["utility_sha256"] = file_digest(Path(__file__))
    report["analysis_sha256"] = digest(canonical(report))
    (directory / "dataset_audit_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    # Escape spreadsheet formulas in derived CSV text, leaving immutable raw data intact.
    for name, frame in (("submission_inventory", submissions), ("criterion_inventory", criteria), ("exclusion_log", exclusions)):
        safe = frame.map(lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v)
        safe.to_csv(directory / (name + ".csv"), index=False, lineterminator="\n")
    counts = report["counts"]
    citation = report["dataset"].get("citation_from_card", "UNKNOWN")
    citation_fence = "`" * max(3, 1 + max((len(match[0]) for match in re.finditer(r'`+', citation)), default=0))
    lines = ["# Research dataset audit v1.0", "", f"Repository: `{REPOSITORY}`.",
        f"Resolved revision: `{report['dataset'].get('resolved_revision', 'UNKNOWN')}`.",
        f"Downloaded (UTC): `{report['dataset'].get('downloaded_at_utc', 'UNKNOWN')}`.", "",
        "Counts are calculated from downloaded records, not dataset-card estimates.", "",
        "| Measure | Actual count |", "| --- | ---: |"]
    lines += [f"| {key} | {value} |" for key, value in counts.items()]
    lines += ["", "## Splits and schema", "", "```json", json.dumps(report["dataset"].get("splits", {}), indent=2), "```",
        "", "## Compatibility (unique problem/source groups)", "", "```json", json.dumps(report["compatibility_counts"], indent=2), "```",
        "", "## Sampling decision", "", f"Fifty audit candidates available: **{report['sampling']['fifty_audit_candidates_available']}**.",
        "No final records selected. Pilot ready: **False**, pending audit/provenance review.", "",
        report["sampling"]["eligibility_definition"], "",
        "Human labels are claimed by the publisher, not independently verified. Evaluator count, identities and consensus/adjudication: **UNKNOWN**. No numerical marks inferred.",
        "", "## Grade distributions and rubric completeness", "", "```json",
        json.dumps(report["grade_distribution_original_values_including_duplicates"], indent=2), "```", "",
        "The problem-scoped criterion inventory contains raw label distributions, level counts, description variants, coverage and row references. The JSON gives missing/duplicate totals and exclusion counts; the exclusion CSV records each affected row without source text.",
        "", "## Metadata, license and citation", "",
        f"Card license: `{report['dataset'].get('card_metadata', {}).get('license', 'UNKNOWN')}`. "
        "See raw/manifest.json and the preserved upstream README for original metadata, license and citation. Library metadata may be empty; it is never manufactured.",
        "", "### Publisher citation (verbatim dataset-card metadata)", "", citation_fence + "text",
        citation, citation_fence,
        "", "## Methods", ""]
    lines += [f"- **{key}**: {value}" for key, value in report["methods"].items()]
    lines += ["", "## Limitations", ""] + ["- " + value for value in report["limitations"]]
    lines += ["", "## Recommended next action", "", "Review exclusions and publisher annotation provenance before sampling. Confirm whether standard C++ candidates meet curriculum/rubric needs. If necessary, request evaluator/adjudication information and an authorized categorical scoring policy from the dataset authors. Do not manufacture grades or silently substitute CodeStream. No final sample or LLM experiment has been started.",
        "", f"Analysis SHA-256: `{report['analysis_sha256']}`.", ""]
    (directory / "dataset_audit_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "raw")
    parser.add_argument("--reports-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--revision", default="main")
    parser.add_argument("--offline", action="store_true", help="Verify and analyze existing raw snapshot without network access")
    args = parser.parse_args(argv)
    if args.reports_dir.resolve().is_relative_to(args.raw_dir.resolve()) or args.raw_dir.resolve().is_relative_to(args.reports_dir.resolve()):
        parser.error("Raw and report directories must be separate and non-nested")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        if not (args.raw_dir / "manifest.json").exists():
            if args.offline:
                raise ValueError("Offline mode requires an acquired raw manifest")
            acquire(args.raw_dir, args.revision)
        manifest, rows = read_raw(args.raw_dir)
        if args.revision != "main" and args.revision not in {manifest["resolved_revision"], manifest["requested_revision"]}:
            raise ValueError("Requested revision differs from existing immutable snapshot; use a new --raw-dir")
        readme = args.raw_dir / "upstream" / "README.md"
        card = readme.read_text(encoding="utf-8") if readme.exists() else ""
        section = re.search(r'^## Citation\s*\n(.*?)(?=^## |\Z)', card, re.M | re.S)
        citation = section[1].strip().rstrip("*\n ") if section else "UNKNOWN"
        report_metadata = {**manifest, "citation_from_card": citation,
                           "citation_source": "upstream/README.md at resolved_revision"}
        report, submissions, criteria, exclusions = analyze(rows, report_metadata)
        write_reports(report, submissions, criteria, exclusions, args.reports_dir)
        logging.info("Audit complete: rows=%d unique_problem_source_groups=%d candidates=%d; no records selected",
                     len(rows), len(submissions), report["counts"]["audit_candidates"])
        return 0
    except Exception as exc:
        # Do not log arbitrary library exception text, rows, URLs with credentials,
        # or tracebacks that could expose source. Raw partial files are retained.
        args.reports_dir.mkdir(parents=True, exist_ok=True)
        error = {"event": "AUDIT_FAILED", "exception_type": type(exc).__name__,
                 "action": "Check acquisition/dependencies/schema/integrity. Preserve raw files; use a fresh raw directory for partial downloads."}
        (args.reports_dir / "audit_error.json").write_text(json.dumps(error, indent=2) + "\n", encoding="utf-8")
        logging.error("Audit failed (%s); see audit_error.json. No source content logged.", type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
