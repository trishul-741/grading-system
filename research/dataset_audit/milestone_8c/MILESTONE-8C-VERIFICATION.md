# Milestone 8C verification

**`WAITING_FOR_VERIFIED_8B_HANDOFF`**

The workflow is implemented and tested. Live 8B has 17 pending decisions and
four unassigned roles. E1 and E2 submissions, peer locks, adjudication, approved
eligibility evidence and a verified export are absent. Export integrity is
unassessable until an export exists. The CLI blocked every live handoff and
analysis operation. The live 8C private workspace is absent.

## Implementation and preservation

Added `__init__.py`, `__main__.py`, `handoff.py`, `reference.py`,
`analysis.py`, `charts.py`, `reporting.py`, `tests/__init__.py`,
`tests/test_handoff.py` and `tests/test_reference_and_analysis.py`. Added the
ten Milestone 8C documents and three waiting-state report templates.
All additions are under `milestone_8c/`. Earlier milestones and grading
services are outside the change.

The [initial audit](MILESTONE-8C-INITIAL-AUDIT.md) verified 29 frozen inputs,
100 packets, 50 mapped opaque groups, six criteria and four blank templates.
The read-only live journal audit found a single preparation event and no
execution artifacts. The 8B CLI independently reported pending authorization.
The [implementation](MILESTONE-8C-IMPLEMENTATION.md) describes how the
verifier checks current lock histories, authenticated transfer evidence,
independent-before-reveal ordering, and the exact v1 export bytes.

## Statistical implementation

Grade agreement and unweighted Cohen's kappa use independent E1/E2 decisions
on the mutually rateable A/B/C subset. Rateability agreement uses all valid
pairs and reports its four combinations separately. The overall rows are
clustered within sources. Adjudication remains separate, and unresolved rows
retain null labels. Undefined statistics carry reasons. Descriptive point
estimates, criterion counts and reproducible figures are implemented.
Confidence intervals, weighted metrics and significance tests require a
separately reviewed plan. See [statistical methods](MILESTONE-8C-STATISTICAL-METHODS.md).

## Commands and results

Commands ran from the repository root in PowerShell.

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$eightb = 'research.dataset_audit.milestone_8b'
$eightc = 'research.dataset_audit.milestone_8c'
```

| Command | Exit | Passed / failed / skipped | Duration |
| --- | ---: | --- | ---: |
| `& $python -B -m unittest discover -s research/dataset_audit/milestone_8c/tests -p 'test_*.py' -v` | 0 | 20 / 0 / 0 | 22.962 s |
| `& $python -B -m unittest discover -s research/dataset_audit -p 'test_*.py' -v` | 0 | 120 / 0 / 0 | 84.832 s |
| `& $python -B -m $eightc --help` and `& $python -B -m $eightc analysis-plan` | 0 each | Ten commands listed, plan scope reported | 9.033 s with initial 8C status |
| `& $python -B -m $eightb status` and `& $python -B -m $eightc status` | 0 each | Pending 8B and waiting 8C | Included in final CLI batch |
| `& $python -B -m $eightc verify-handoff`, `validate-reference`, `analyze-agreement`, `analyze-adjudication`, `analyze-quality`, `build-reports` and `verify-outputs` | 2 each | All seven commands blocked by pending 8B approval | Final CLI batch 33.8919139 s |
| `& $python -B research/dataset_audit/prepare_annotations.py --verify-only` | 0 | 50 E1 packets and 50 E2 packets, same 50 groups | Included in initial audit |

The full suite included Dataset Audit v1.0 (29), Dataset Audit v1.1 (23),
Milestone 8A (34), Milestone 8B (14), and Milestone 8C (20). The 8C tests used
synthetic data only. They exercised missing handoffs, corrupt or rehashed
exports, correction and adjudication provenance, invalid receipt and
approval evidence, 300-row coverage, forbidden fields, and agreement against
hand-calculated examples. They also verified deterministic figures and
manifests, separate scope approval, null unresolved labels, and Git privacy.
The 8A negative-path log messages in the regression run were expected.

The first focused run exited 1 in 19.029 s with 18 passed and one test error.
An isolated rerun of that test exited 1 in 0.003 s and identified an erroneous
unary operator in the CLI test harness. The corrected test and the
additional status-evidence test passed in both final suites.

Ten 8C Python files compiled in memory using `& $python -B -` with
`compile(path.read_bytes(), str(path), "exec")` in 0.068 s. Compilation exit 0.
The read-only frozen and live audit also used `& $python -B -` with
`load_pilot()`, `verify_package()`, template and mapping checks, and aggregate
register and journal checks. Audit exit 0.

`git diff --check`, scoped `git status --short --untracked-files=all`,
`git check-ignore` and `git ls-files` completed with exit 0 in a 1.261 s
batch. Git printed the existing LF-to-CRLF notices for root `.env.example`
and `README.md`. The research tree is untracked, so the new files were
reviewed directly. There are zero tracked private 8C files.

## Research validity and remaining work

The tests establish software behavior. No human ratings, reference dataset,
agreement results, quality findings, or live charts were produced. The
source sample is label-informed diversity sampling on one problem. It
supports no population or unique-student claim. The statistical plan is
descriptive and requires approval. The private handoff still needs genuine
institutional authority, complete verified 8B evidence and separate privacy
and plan reviews. Local hashes and ACLs cannot establish human identity or
independence. The 8B verifier also requires its access and authority windows
to remain valid during verification.

Complete authorized 8B annotation and review the exact export before applying
the [8C handoff procedure](MILESTONE-8C-HANDOFF.md).
