# Research Dataset Audit Utility — v1.0

The later [v1.1 review package](README-v1.1.md) proposes a single problem and
50 source groups for review. The v1.0 findings below remain the historical audit;
the proposal does not approve a dataset or modify raw/v1.0 report evidence.

This isolated utility downloads and inspects `CodeGraderBench/CodeGraderBench`
through Hugging Face `datasets`, uses pandas for derived inventories, and writes
the five requested reports. It imports no grading application modules, connects
to no database, invokes no LLM, and never compiles or executes student code.
No final sample is selected and no importer is provided.

## Audit findings (2026-11-02)

The actual downloaded repository revision is
`4d9ffacbeb4dc5a86793b78736b94e0907834d53`.
These counts were measured from the records, rather than copied from the card.

| Measure | Count |
| --- | ---: |
| Train rows | 8,784 |
| Test rows | 40,282 |
| Total criterion-level rows | 49,066 |
| Exact problem texts | 50 |
| Unique nonempty source SHA-256 hashes | 7,083 |
| Exact problem/source groups | 7,108 |
| Recognizable C++ groups (standard candidates + nonstandard category) | 6,770 |
| STANDARD_CPP_CANDIDATE | 3,041 |
| NONSTANDARD_CPP_OR_CUSTOM_LIBRARY | 3,729 |
| INCOMPLETE_SOURCE | 338 |
| UNKNOWN | 0 |
| Groups with simplecpp/custom-header/educational-macro indicators | 3,865 |
| Groups specifically referencing simplecpp | 3,814 |
| Valid categorical reference-label rows | 48,468 |
| Invalid categorical label rows | 598 |
| Groups with all observed criterion labels valid | 6,591 |
| Rows with all active rating descriptions | 48,041 |
| Groups with all active rating descriptions | 6,242 |
| Groups with complete observed criteria, labels, and descriptions | 5,921 |
| Exact duplicate rows | 139 |
| Repeated submission/criterion rows, including conflicts | 127 |
| Conflicting submission/criterion groups | 71 |
| Rows without usable source, not grouped | 153 |
| Incomplete/inconsistent submission criterion sets | 137 |
| Audit candidates under all static screening rules | 2,375 |

There are **at least 50 audit candidates**, across 35 problems. None have been
selected. Candidates are provisional: static C++ recognition is not compiler
verification, and the publisher's human-label provenance must still be reviewed.
The custom-indicator counts overlap incomplete-source classifications, so they
must not be added to the mutually exclusive classification counts.

The publisher describes human-assigned criterion labels, but the actual fields
contain no evaluator identities, number of independent raters, or adjudication/
consensus information. These remain **UNKNOWN**. `No of Ratings` counts rubric
levels, not evaluators. MIT license and the publisher's citation are preserved in
`raw/upstream/README.md`; library `DatasetInfo` license/citation values are empty,
which is recorded rather than replaced. The JSON/Markdown report also extracts
the dataset-card citation separately with its provenance.

No numerical marks or criterion maxima are inferred from A/B/C/D. Values such as
`B `, `c`, or labels outside the declared level count are retained verbatim and
flagged as invalid, rather than silently corrected. The criterion inventory also
identifies one problem/criterion with two different rating descriptions; it has
no audit candidates in this snapshot. Placeholder grading/penalty criteria and
subjective descriptions warrant curriculum review before any scoring policy.

## Files

- `inspect_dataset.py`: acquisition, static analysis, and CLI; no backend imports.
- `requirements.txt`: supported dependency ranges; `requirements-lock.txt` records
  the exact isolated environment used for this audit (Python 3.14 on Windows).
- `test_inspect_dataset.py`: offline synthetic unit tests using `unittest`.
- `raw/upstream/`: byte-identical upstream Parquet files, card and Git attributes.
- `raw/records.jsonl`: unchanged record values in split/index envelopes from the
  loaded dataset. Every split-local zero-based index is retained. The upstream
  Parquet remains the authoritative exact-byte original.
- `raw/manifest.json`: resolved revision, download UTC time, actual split counts,
  full feature types, library dataset versions/fingerprints, card metadata,
  acquisition package versions, and SHA-256 hashes of original files and records.
- `raw/cache/`: disposable library transport/build cache; ignored by Git.
- `reports/dataset_audit_report.json`: machine-readable audit, per-problem and
  per-criterion inventories, label distributions, missingness and provenance.
- `reports/dataset_audit_report.md`: readable findings, methods and limitations.
- `reports/submission_inventory.csv`: hashes, split/row references, source byte
  lengths, criterion coverage, classifications, flags and screening reasons.
- `reports/criterion_inventory.csv`: problem-scoped criteria, original rating
  descriptions/variants, level counts, label distributions, and missing levels.
- `reports/exclusion_log.csv`: affected row reference, group identifier and reason.

Reports contain no full student source. Some criterion descriptions are copied
verbatim as rubric evidence. Inventory CSV cells that could become spreadsheet
formulas receive a leading apostrophe; original values remain in raw files and
the JSON report. Row-label distribution keys are JSON-encoded original values,
so a key containing `"B "` retains its trailing space and differs from `"B"`.

## Run

From the repository root, PowerShell:

```powershell
python -m venv research/dataset_audit/.venv
.\research\dataset_audit\.venv\Scripts\python.exe -m pip install -r research/dataset_audit/requirements.txt
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/inspect_dataset.py
```

The first run resolves `main` to an immutable commit and downloads that revision.
It copies all upstream files without executing remote dataset scripts. On later
runs an existing raw manifest is reused, never refreshed from a moving branch.
For explicit offline reproduction:

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/inspect_dataset.py --offline
```

To audit another upstream revision, use a **new**, separate raw directory:

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/inspect_dataset.py `
  --revision COMMIT_SHA --raw-dir research/dataset_audit/raw-new-revision `
  --reports-dir research/dataset_audit/reports-new-revision
```

Raw and report directories cannot overlap or nest. Acquisition creates raw
evidence with exclusive file creation; it never overwrites a snapshot. Every
reuse verifies original-file hashes, record hash, counts, and row indices before
analysis. Partial downloads are retained on error; choose a fresh raw directory
rather than overwriting them. Immutability is enforced by the utility and hashes,
not an operating-system write-protection guarantee against the file owner.

Hugging Face requests are unauthenticated (`token=False`). Future acquisitions
place caches under the supplied raw directory and disable implicit credentials
and telemetry. Public network access and disk space are required for acquisition;
offline analysis requires neither network nor model credentials.

## Rules and interpretation

1. Group by exact problem text **and** exact source string. SHA-256 identifiers
   use UTF-8 with no normalization of whitespace, newlines, case or Unicode.
   Identical code for different problems remains separate. Identical code within
   one problem cannot establish whether the records came from different students.
2. Duplicate rows match all original field values, excluding the split/index
   envelope. They are logged and retained. Repeated criteria and contradictory
   labels/descriptions are counted separately. Duplicate rows can include missing
   source and therefore need not equal repeated grouped criterion counts.
3. Expected criterion sets are the observed union of exact criterion names for
   each problem. This is an explicit audit heuristic, not an authoritative rubric.
   Missing or contradictory criteria make a group incomplete for screening.
4. A label is valid only when it is exactly one of the first N labels in ABCD,
   with an integer N from 1 to 4. No trimming, uppercasing, averaging or numeric
   conversion occurs. Active level descriptions must be nonblank text other than
   the `0` sentinel; unused descriptions may be `0`.
5. Comments and literals (including raw strings) are masked for lexical checks.
   Nonstandard includes, `simplecpp`, `main_program`, and educational `repeat(...)`
   are flagged. Missing ordinary `main`, unclosed literals/comments, delimiter
   mismatches, and standalone truncation markers are reported. Apparent Python/
   Java and C-compatible code without positive C++ evidence are UNKNOWN.
6. Classification order is empty -> apparent non-C++ -> possible truncation ->
   nonstandard/custom -> missing entry point -> positive standard C++ candidate
   -> unknown. A standard candidate needs an ordinary main definition (not just
   a prototype) and positive C++
   evidence; extension/metadata never suffice. The header allowlist spans C++
   revisions and does not certify C++17 compatibility. A missing entry point may
   be intentional, and an unmatched delimiter is only possible truncation/error.
7. An audit candidate must be STANDARD_CPP_CANDIDATE and have complete observed
   criteria, valid labels, complete active descriptions and no conflicting
   criterion records. Compiler checks, human-provenance review, rubric/version
   consistency and pedagogical suitability remain later review steps.

Counts for label distributions include all raw rows (and duplicates), while
submission screening uses unique problem/source groups. Exclusion counts are
multi-reason row incidences, not mutually exclusive populations; a group-level
exclusion is propagated to all its retained row references for traceability.

## Verification

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe -m unittest discover -s research/dataset_audit -p 'test_*.py' -v
```

Tests cover exact hashing/grouping, duplicate detection, cross-split references,
missing values, conflicting labels, criterion coverage, categorical validation,
rubric gaps, standard/custom/truncated/non-C++ static checks, literal/comment
masking, raw integrity, schema changes, directory separation, CSV safety and
deterministic output. No backend test suite is invoked: this task changes only
the isolated research directory and never touches PostgreSQL or migrations.

**29 tests passed.** [The verification log](VERIFICATION.md) records actual
executed commands/results; `verification.json` contains output checksums. Repeating offline
analysis is checked for byte-identical JSON/Markdown/CSV output and unchanged raw
hashes. `analysis_sha256` hashes the canonical JSON before that field is added;
`utility_sha256` identifies the exact analysis code. Determinism is for the same
raw snapshot, utility and package versions; new acquisitions have new timestamps.

## Recommended next action

Review the audit before dataset preparation. Confirm annotation provenance with
the authors, review label/rubric defects and define an authorized categorical
evaluation policy. Review static C++ candidates for curriculum and execution
compatibility without assuming the custom-library sources fit the current
sandbox. Then obtain approval for a sampling plan. CodeStream has not been loaded
or substituted. No final 50 records, LLM experiment, or final-grade mapping exists.
