# Dataset audit v1.1 — proposed problem and annotation review

This is a proposed research review package, **not an approved sample or a
research-ready dataset**. It uses the immutable CodeGraderBench revision
`4d9ffacbeb4dc5a86793b78736b94e0907834d53` and unchanged v1.0 evidence.
It creates research artifacts offline. No backend, database, migrations, model
requests, compilation, student-code execution or source/label changes.

## Recommendation

| Rank | Suggested problem | Strict eligible groups | Original criteria |
| --- | --- | ---: | ---: |
| 1 | Reverse array and sum values above x | 152 | 6 |
| 2 | Reverse sequence and replace odd values | 167 | 5 |
| 3 | Reverse array and identify peaks | 175 | 5 |

The first problem has explicitly bounded inputs, a threshold comparison, reverse
traversal, and two defined output lines. Its six focused criteria have one exact
observed rubric definition each, complete active descriptions, and no discretionary
bonus/penalty criteria. It is recommended over larger pools for clarity and
alignment. Generic B/C descriptions still need calibration; standard C++ remains
the v1.0 static classification, not compiler verification.

The second has aligned criteria and clear transformations; negative odd integers
need a common interpretation. The third needs endpoint/small-array and input-size
review. These are assistant-authored recommendations awaiting human research
review. Exact judgments for all 17 size-qualified problems are stored in
`problem_reviews.json`; they are not validated measures of question clarity.

## Reproduce

From the repository root, use the isolated v1.0 environment:

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/prepare_review.py --seed 20261102
.\research\dataset_audit\.venv\Scripts\python.exe -m unittest discover -s research/dataset_audit -p 'test_*.py' -v
```

`--output-dir` redirects new artifacts to a separate review directory; it cannot
overlap raw data. Defaults write only new v1.1 filenames under `reports/`. The
five v1.0 artifacts, `inspect_dataset.py`, and `verification.json` are unchanged.
There is no re-download. Changed raw/v1.0 hashes or a wrong review revision fail
closed rather than silently changing the sampling pool.

## Ranking and sampling

Eligibility requires at least 50 v1.0 strict candidates, complete descriptions,
and exactly one observed rubric definition per problem-specific criterion. Raw
records are independently checked against original v1.0 eligibility decisions.
All 50 exact problems are inventoried; no question strings are normalized/merged.
Coverage counts describe exact observed criterion coverage, with conflicts counted
separately, and can differ from v1.0's combined complete-and-unconflicted flag.

Ranking is lexicographic: explicit rubric/question alignment (CLEAR, REVIEW,
CONTRADICTION), then clarity (HIGH, MODERATE, LOW), standard-C++ candidate fraction,
observed active-label coverage, mean criterion entropy, complete-coverage fraction,
fewer conflicting groups, and problem hash. Pool size beyond the gate does not
determine rank. These measures aid research selection; they are not student marks.

The sampler first covers rare observed criterion/label pairs using exact inverse
frequency weights, then fills remaining positions by SHA-256(seed, submission ID)
without replacement. Final ordering is also hash-based. The same seed reproduces
the sample independently of input order. Different seeds may retain the same
rare, necessary items.

Seed `20261102` preserves **18 of 18 observed criterion/category pairs** in 50
distinct source hashes. All are from the publisher **train split**. Original row
references remain attached. No new train/test split or held-out claim is made.
Coverage selection intentionally oversamples rare labels: this is exploratory,
not a representative uniform random sample. Hashes do not prove unique students.

| Exact original criterion | Proposed A | Proposed B | Proposed C |
| --- | ---: | ---: | ---: |
| Accepting input | 47 | 2 | 1 |
| Calculating sum | 43 | 2 | 5 |
| Declaration of variables and array | 44 | 5 | 1 |
| Output | 41 | 6 | 3 |
| Prints array/vector in reverse | 45 | 1 | 4 |
| Traversing of the loop | 47 | 1 | 2 |

Each row totals 50 categorical observations. D is inactive here; its exact original
`Rating D: "0"` is preserved. No numerical maxima, weights or mark mappings exist.

## Artifact index

All paths below are relative to the repository root:

| Path | Contents / audience |
| --- | --- |
| `research/dataset_audit/reports/problem_inventory.csv` | All 50 full questions, hashes, counts, exact criterion names, original rating counts and all description variants; coordinator review |
| `research/dataset_audit/reports/problem_inventory.md` | Readable ranking and complete question/rubric inventory; coordinator review |
| `research/dataset_audit/reports/pilot_sample_manifest.csv` | 50 proposed IDs, hashes, split/row references, unchanged labels, reasons, seed; coordinator only |
| `research/dataset_audit/reports/pilot_rubric.json` | Exact question and six criteria, A/B/C/D descriptions and meanings, revision/hash; no awarded labels |
| `research/dataset_audit/reports/annotation_protocol.md` | Proposed independent blind E1/E2 workflow and separate adjudication |
| `research/dataset_audit/reports/provenance_checklist.md` | Source, revision, MIT/citation evidence and unresolved questions |
| `research/dataset_audit/reports/pilot_selection_report.md` | Recommendation, pool/sample distributions, caveats; coordinator only |
| `research/dataset_audit/reports/pilot_label_distribution.csv` | Criterion-level original category counts; coordinator only |
| `research/dataset_audit/reports/problem_rankings.json` | Full ranking evidence, policy, checksums and proposed status; coordinator only |
| `research/dataset_audit/problem_reviews.json` | Explicit assistant-authored judgments pending human review |
| `research/dataset_audit/prepare_review.py` | Offline v1.1 generator |
| `research/dataset_audit/test_prepare_review.py` | Unit and frozen-snapshot integration tests |
| `research/dataset_audit/VERIFICATION-v1.1.md` | Actual commands and outcomes |
| `research/dataset_audit/verification_v1_1.json` | Artifact hashes and preservation evidence |

Original values in CSV/JSON retain whitespace, newlines and spelling. Open these
research CSVs as text with spreadsheet formula evaluation disabled; v1.1 does not
prefix or rewrite original questions. Markdown uses safe fences. No full student
source is exported into new reports; source remains in the restricted raw snapshot.

Publisher identities, independent-rater counts and adjudication remain UNKNOWN.
Two evaluators are proposed for a new annotation workflow. They must not receive
label-bearing manifests, distributions, inventories, raw records, peer annotations
or LLM scores. A coordinator must separately prepare an approved source packet
with opaque IDs and the unchanged question/rubric. Public-code prior exposure
cannot be prevented completely by a protocol; declare and document it. No packet
has been distributed and no new annotations have been collected.

Review provenance, ambiguity, rights/privacy, selection bias and static language
limitations before approving this proposal. Backend import and experiments remain
outside the review stage.
