# Dataset audit verification — 2026-11-02

All task changes are confined to `research/dataset_audit/`. Existing backend,
migration, PostgreSQL, and earlier uncommitted application work was preserved.
No LLM-provider requests, source compilation/execution, importer, final sampling,
or grading experiment was performed.

## Acquisition

```powershell
python -m venv research/dataset_audit/.venv
.\research\dataset_audit\.venv\Scripts\python.exe -m pip install -r research/dataset_audit/requirements.txt
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/inspect_dataset.py
```

Package installation initially failed under the network sandbox and succeeded
with authorized network access. Acquisition also used authorized public network
access. No Hugging Face login or token was supplied.

The actual downloaded revision is
`4d9ffacbeb4dc5a86793b78736b94e0907834d53`; timestamp and original file hashes
are in `raw/manifest.json`. The acquisition environment used datasets 4.8.5,
pandas 3.1.0, and huggingface_hub 1.33.0. Exact installed dependencies are in
`requirements-lock.txt`.

Actual split counts: **8,784 train + 40,282 test = 49,066 rows**. Original
Parquet bytes were retained and SHA-256 checked. A separate pandas read of each
preserved Parquet file compared every original row to the parsed JSONL snapshot;
all 49,066 matched, with missing-value representations compared as null.

## Final unit tests and static checks

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe -m unittest discover -s research/dataset_audit -p 'test_*.py' -v
.\research\dataset_audit\.venv\Scripts\python.exe -m py_compile research/dataset_audit/inspect_dataset.py research/dataset_audit/test_inspect_dataset.py
git diff --check
```

**29 tests passed in 0.237 seconds** in the final recorded unit run, with no
skips or failures. Earlier 22-, 26-, and 27-case runs passed while coverage was
expanded. Compilation passed. Git's existing LF/CRLF notices for unrelated
pre-existing `.env.example`/`README.md` changes do not indicate whitespace errors.
New utility source/documentation whitespace is checked separately because these
files are untracked. Original upstream files are not reformatted.

The synthetic tests cover exact grouping/hashing, duplicate rows, criterion
conflicts and gaps, missing values, raw schema/integrity failures, zero-row splits,
original categorical labels, active/unused rating levels, standard/custom/non-C++
and incomplete source, entry-point prototypes, comments/raw literals, immutable
directory separation, reproducible reports, CSV safety, and citation code fences.
All test source snippets remain strings; none are compiled or executed.

## Final audit and reproducibility

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/inspect_dataset.py --offline
```

The final rules require a main definition rather than a mere declaration. This
conservatively excludes seven additional source groups from the early language
candidate count. Final counts are **3,041 standard C++ candidates, 3,729
nonstandard/custom groups, 338 incomplete sources, and zero unknowns**. Combining
all language, criterion, label and description checks yields **2,375 provisional
audit candidates**, across 35 of the 50 problems. None were selected.

Successive offline audits of the final utility produce byte-identical content
for all five report files. SHA-256 checks confirm the raw manifest, original
upstream files and JSONL records remain unchanged. The code hash and canonical
analysis JSON hash are verified independently. Output hashes and Python version
are recorded in `verification.json`; timestamps do not enter derived results
except the frozen original acquisition timestamp.

The generated Markdown uses a longer enclosing fence for the publisher's fenced
citation, preserving it as text. The readable report, JSON, submission inventory,
criterion inventory, and exclusion log are present under `reports/`.

## Scope and limitations

Static classification is not compiler verification or a proof of complete source.
The source groups are not verified unique people. Categorical labels are claimed
to be human-assigned by the publisher, but rater identities/counts/adjudication
are UNKNOWN. No numeric mark mapping or maxima were invented. The candidate count
supports reviewing a 50-submission sampling plan, not starting a study before
provenance, rubric issues, and curriculum compatibility have been reviewed.

Backend regressions and database integration were not invoked because this utility
must remain independent of the grading backend. Only the requested primary
dataset was acquired; CodeStream was not substituted.
