# Research dataset audit v1.0

Repository: `CodeGraderBench/CodeGraderBench`.
Resolved revision: `4d9ffacbeb4dc5a86793b78736b94e0907834d53`.
Downloaded (UTC): `2026-11-02T11:56:23.598674+00:00`.

Counts are calculated from downloaded records, not dataset-card estimates.

| Measure | Actual count |
| --- | ---: |
| total_rows | 49066 |
| problem_count | 50 |
| unique_source_hashes_including_empty | 7083 |
| unique_nonempty_source_hashes | 7083 |
| unique_problem_source_combinations | 7108 |
| exact_duplicate_rows | 139 |
| repeated_submission_criterion_rows | 127 |
| conflicting_submission_criteria | 71 |
| ungroupable_rows | 153 |
| missing_criterion_rows | 0 |
| valid_categorical_label_rows | 48468 |
| invalid_categorical_label_rows | 598 |
| complete_rubric_description_rows | 48041 |
| submissions_all_labels_valid | 6591 |
| submissions_complete_rubric_descriptions | 6242 |
| submissions_complete_criteria_labels_and_descriptions | 5921 |
| cross_split_submission_groups | 0 |
| problem_scoped_criteria | 353 |
| criteria_with_inconsistent_rubric_definitions | 1 |
| incomplete_submission_criterion_sets | 137 |
| standard_cpp_candidates | 3041 |
| cpp_like_unique_submissions | 6770 |
| simplecpp_submissions | 3814 |
| simplecpp_or_custom_library_submissions | 3865 |
| audit_candidates | 2375 |

## Splits and schema

```json
{
  "test": {
    "actual_rows": 40282,
    "features": {
      "Question": {
        "dtype": "string",
        "_type": "Value"
      },
      "criterion": {
        "dtype": "string",
        "_type": "Value"
      },
      "No of Ratings": {
        "dtype": "int32",
        "_type": "Value"
      },
      "Rating A": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating B": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating C": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating D": {
        "dtype": "string",
        "_type": "Value"
      },
      "Submission": {
        "dtype": "string",
        "_type": "Value"
      },
      "Ground Truth": {
        "dtype": "string",
        "_type": "Value"
      }
    },
    "dataset_version": "0.0.0",
    "fingerprint": "c5453b7341e74e29",
    "license": "",
    "citation": ""
  },
  "train": {
    "actual_rows": 8784,
    "features": {
      "Question": {
        "dtype": "string",
        "_type": "Value"
      },
      "criterion": {
        "dtype": "string",
        "_type": "Value"
      },
      "No of Ratings": {
        "dtype": "int32",
        "_type": "Value"
      },
      "Rating A": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating B": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating C": {
        "dtype": "string",
        "_type": "Value"
      },
      "Rating D": {
        "dtype": "string",
        "_type": "Value"
      },
      "Submission": {
        "dtype": "string",
        "_type": "Value"
      },
      "Ground Truth": {
        "dtype": "string",
        "_type": "Value"
      }
    },
    "dataset_version": "0.0.0",
    "fingerprint": "dd8b86786b10dc88",
    "license": "",
    "citation": ""
  }
}
```

## Compatibility (unique problem/source groups)

```json
{
  "STANDARD_CPP_CANDIDATE": 3041,
  "NONSTANDARD_CPP_OR_CUSTOM_LIBRARY": 3729,
  "INCOMPLETE_SOURCE": 338,
  "UNKNOWN": 0
}
```

## Sampling decision

Fifty audit candidates available: **True**.
No final records selected. Pilot ready: **False**, pending audit/provenance review.

Exact problem/source group with STANDARD_CPP_CANDIDATE, full observed problem criterion union, valid original labels, active rating descriptions, and no conflicting criterion records.

Human labels are claimed by the publisher, not independently verified. Evaluator count, identities and consensus/adjudication: **UNKNOWN**. No numerical marks inferred.

## Grade distributions and rubric completeness

```json
{
  "\"A \"": 9,
  "\"A\"": 27746,
  "\"B \"": 130,
  "\"B\"": 12227,
  "\"C \"": 89,
  "\"C\"": 7803,
  "\"D \"": 29,
  "\"D\"": 1004,
  "\"Untitled Rating\"": 16,
  "\"c\"": 13
}
```

The problem-scoped criterion inventory contains raw label distributions, level counts, description variants, coverage and row references. The JSON gives missing/duplicate totals and exclusion counts; the exclusion CSV records each affected row without source text.

## Metadata, license and citation

Card license: `mit`. See raw/manifest.json and the preserved upstream README for original metadata, license and citation. Library metadata may be empty; it is never manufactured.

### Publisher citation (verbatim dataset-card metadata)

````text
If you use this dataset in your research, please cite it as:

```
  @dataset{CodeGraderBench,
    title     = {CodeGraderBench: evaluating  LLMs on rubric-based grading of beginner level source code},
    year      = {2026},
    license   = {MIT},
    note      = {Available on Hugging Face Datasets}
  }
```
---
````

## Methods

- **grouping**: Exact Question plus exact Submission text; UTF-8 SHA-256 identifiers. No whitespace/line-ending/case normalization; cross-split grouping allowed with all row indices retained.
- **duplicate_definition**: Exact complete original row values excluding split/index envelope. Repeated criterion count additionally includes differing labels/descriptions.
- **criteria_completeness**: Observed union of exact nonempty criterion names per exact problem, not a publisher-specified authoritative criterion list.
- **language**: Lexical masking of comments/literals; include allowlist and explicit educational macros; main signature; balanced delimiters; explicit truncation markers. Heuristic only, no compiler verification.
- **rating_levels**: Integer 1..4; allowed original labels are first N of ABCD. Active descriptions must be nonblank strings other than sentinel 0. Unused levels may be 0.
- **distributions**: Raw row counts include duplicates. Submission counts are separately deduplicated; criterion definitions remain problem scoped.

## Limitations

- Exact code identity cannot distinguish different students who submitted identical code to the same problem; these are observable source groups, not verified student identities.
- Static checks can miss macros, syntax errors, undeclared dependencies and truncation; STANDARD_CPP_CANDIDATE never means compiled or executable.
- C-compatible code without positive C++ evidence is UNKNOWN; missing entry points may be intentional function-only submissions.
- The observed criterion union may overestimate required coverage if assignments/rubrics have undisclosed versions.
- Human provenance is a publisher claim. Independent evaluator count, identity, agreement and adjudication are unknown without row-level metadata.
- Categorical labels have no verified numeric mapping or criterion maximum marks. No A/B/C/D-to-mark conversion is performed.
- No alternate dataset, final sample, importer, provider call, compilation, execution or backend/database change is included.

## Recommended next action

Review exclusions and publisher annotation provenance before sampling. Confirm whether standard C++ candidates meet curriculum/rubric needs. If necessary, request evaluator/adjudication information and an authorized categorical scoring policy from the dataset authors. Do not manufacture grades or silently substitute CodeStream. No final sample or LLM experiment has been started.

Analysis SHA-256: `fbc9b02321bd9f95e0daff504e1ef8b39cb98731f1decdc3c1cea4a94d7272cc`.
