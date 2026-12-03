# Dataset audit v1.1 verification

Verified on 2026-11-02 with the isolated research environment, Python 3.14 and the
existing frozen v1.0 snapshot. All task changes remain under
`research/dataset_audit/`; existing backend, migration and PostgreSQL state is
untouched. There were no network acquisitions, LLM requests or student-code
compilation/execution in this task.

## Commands executed

From the repository root:

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/prepare_review.py --seed 20261102
.\research\dataset_audit\.venv\Scripts\python.exe -m unittest discover -s research/dataset_audit -p 'test_*.py' -v
.\research\dataset_audit\.venv\Scripts\python.exe -m py_compile research/dataset_audit/prepare_review.py research/dataset_audit/test_prepare_review.py
git diff --check
```

Final full relevant suite: **52 tests passed in 22.907 seconds**, no skips or
failures. This includes all 29 v1.0 cases and 23 v1.1 cases. The earlier 51-case
run passed before adding the raw-directory output guard test. No backend test
suite or database integration test was invoked because the utility must stay
independent of them.

Compilation and whitespace checks passed. Git prints existing LF/CRLF notices
for pre-existing unrelated `.env.example`/root `README.md` changes. New untracked
utility/test/documentation whitespace was checked independently. Original raw
question/rubric whitespace was preserved, including inside generated Markdown.

## What was verified

- The source revision is exactly
  `4d9ffacbeb4dc5a86793b78736b94e0907834d53`. Raw hashes, counts and row indices
  pass the existing v1.0 integrity checks.
- All five v1.0 report files match `verification.json`; the v1.0 utility code hash
  and analysis hash match their recorded versions. These files were not rewritten.
- `problem_inventory.csv` contains all 50 original exact questions; independent
  comparison against raw records confirms the full text round-trips unchanged.
- Raw records are independently rechecked for complete criterion coverage, valid
  labels, complete active descriptions, no conflicting records and static standard
  C++ candidate classification. Every strict decision matches v1.0.
- Seventeen problems have at least 50 eligible groups with complete consistent
  rubric definitions. Explicit assistant-authored judgments, pending human review,
  document clarity/alignment rather than assuming the largest pool is best.
- The recommended problem has 152 eligible groups and six original criteria.
  The proposed sample contains 50 unique source hashes and one exact question.
- All sampled labels, source hashes, original split/row references, exact criterion
  names, rating counts and descriptions were checked directly against original
  records. No A/B/C/D-to-mark conversion was introduced.
- The sample contains all 18 observed criterion/category pairs, with the per-
  criterion distributions in `pilot_label_distribution.csv`. All 50 items come
  from the publisher train split. No new train/test or held-out claim is made.
- A frozen-data integration test generates all nine artifacts twice in separate
  temporary directories with seed 20261102 and checks byte-identical content.
  Raw files, original v1.0 reports and original v1.0 utility hashes are checked
  before and after generation; they remain unchanged.
- Unit tests also establish input-order invariance, changed-seed fill behavior,
  rare-category coverage, source/ID uniqueness, rejection of mixed questions,
  mixed rubrics, insufficient pools, ineligible entries and invalid seed/size.
- Ranking tests ensure a larger pool cannot override clarity and a semantic
  contradiction is deprioritized. Raw output-directory overlap is rejected.
- Rubric JSON contains category meanings but no awarded publisher labels; the
  annotation protocol explicitly requires new independent blind E1/E2 records and
  separate adjudication, with NOT_RATEABLE/UNRESOLVED instead of invented labels.
- Markdown fences, generated artifact checksums, rubric checksum, sampler checksum,
  desk-review policy checksum and sample manifest checksum were independently
  checked. Final evidence is in `verification_v1_1.json`.

## Outputs and limits

The artifact index and detailed methods are in [README-v1.1.md](README-v1.1.md).
The nine generated reports are inventory CSV/Markdown, sample manifest, rubric,
annotation protocol, provenance checklist, selection report, label-distribution
CSV and full ranking JSON. `problem_reviews.json` is the explicit review policy.

The proposal is **not approved and not research-ready**. Generic rubric meanings
need evaluator calibration; code compatibility is static only. Publisher evaluator
identities, counts, independence and adjudication remain UNKNOWN. Source uniqueness
does not verify distinct students. Public-source prior exposure, near duplicates,
selection bias and consent/privacy still need review. Label-bearing coordinator
files must not be supplied to blind evaluators. No annotation packets were
distributed and no new human annotations were collected.
