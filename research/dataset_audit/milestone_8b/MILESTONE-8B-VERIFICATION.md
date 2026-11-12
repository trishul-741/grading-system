# Milestone 8B verification

**`PREPARED_PENDING_RESEARCH_APPROVAL`**

The coordinator workflow is implemented and exercised with synthetic fixtures.
The local live workspace contains one preparation event, 17 pending decisions,
four unassigned roles and empty inboxes and evidence storage. The live CLI
reports `annotation_release_authorized: false`. Packet distribution, real
intake, annotation locks, adjudication and the reference export remain blocked.

## Files and integrity

- Created `__init__.py`, `__main__.py`, `contracts.py`, `approvals.py`,
  `storage.py`, `workflow.py`, `adjudication.py`, `tests/__init__.py` and
  `tests/test_workflow.py` inside `milestone_8b/`.
- Created the initial audit, README, implementation guide, approval register,
  operations guide, security and privacy guide, 8C handoff and this verification
  report in the same directory.
- Initialized the ignored coordinator-only 8B workspace, blank register and
  registry, evidence and role inbox directories, and preparation journal.
- Modified `../validate_annotations.py` to close the legacy live CLI and lock
  path while preserving 8A schema validation, blank template checks and the
  existing temporary test fixtures.
- Verified 29 original frozen input checksums, 100 packet checksums and seven
  private control file checksums. Preserved the 50 opaque IDs and exact sample,
  question, rubric, source bytes, mapping, HMAC key, existing templates and
  Dataset Audit v1.0/v1.1 outputs. Production grading and database files were
  outside the change.

The full initial findings, exact dataset and problem identifiers, and frozen
contracts are in [the initial audit](MILESTONE-8B-INITIAL-AUDIT.md).

## Test runs

Commands ran from the repository root in PowerShell using
`$python = '.\research\dataset_audit\.venv\Scripts\python.exe'` and
`$workflow = 'research.dataset_audit.milestone_8b'`.

| Command | Exit | Result | Duration |
| --- | ---: | --- | ---: |
| `& $python -B -m unittest research.dataset_audit.milestone_8b.tests.test_workflow -v` | 0 | 14 passed, 0 failed, 0 skipped | 31.672 s |
| `& $python -B -m unittest discover -s research/dataset_audit -p 'test_*.py' -v` | 0 | 100 passed, 0 failed, 0 skipped | 98.395 s |
| `& $python -B -m unittest research.dataset_audit.milestone_8b.tests.test_workflow.RepositoryPrivacyTests -v` | 0 | 1 passed, 0 failed, 0 skipped | 0.294 s |
| `& $python -B research/dataset_audit/prepare_annotations.py --verify-only` | 0 | 100 packets verified, same 50 groups, zero heuristic flags | 4.079 s |
| `& $python -B -m $workflow --help` | 0 | 15 commands listed | Included in CLI checks |
| `& $python -B -m $workflow build-export --evidence-file absent.json --evidence-sha256 invalid` | 2 | Blocked by the live approval gate | Included in final CLI batch |
| `& $python -B -m $workflow verify-export` | 2 | Blocked by the live approval gate | Included in final CLI batch |
| `& $python -B research/dataset_audit/validate_annotations.py --lock` | 2 | Legacy live operation refused | Included in final CLI batch |
| `& $python -B -m $workflow status` | 0 | Pending approval and four NOT_STARTED phases | Final CLI batch total 12.2265709 s |

The full run included Dataset Audit v1.0 (29), Dataset Audit v1.1 (23),
Milestone 8A (34) and Milestone 8B (14). The 8B cases exercised missing and
revoked approval, invalid evidence and role separation, packet blinding and
cross-role intake denial, full CSV coverage, exact-byte and concurrent locking,
interrupted publication, versioned corrections and tampering, early peer
reveal, incomplete resolution, and reproducible export with unresolved nulls.
The existing 8A negative-path messages in the full run were expected.

## Additional checks and corrections during verification

- Compiled ten Python modules using `compile(path.read_bytes(), str(path),
  "exec")` via `& $python -B -`. Exit 0, with no compilation artifacts.
- Used a read-only `& $python -B -` audit with `load_pilot()`,
  `verify_package()` and checks of the private forms and journal. Exit 0.
  Rechecked the frozen input checksums and confirmed zero live execution
  artifacts. The initial standalone audit of mappings and blank templates
  exited 0 in 6.457 s after correcting the script import path.
- Ran `git diff --check`, `git diff --stat`, `git status --short
  --untracked-files=all -- research/dataset_audit/milestone_8b` and scoped diff
  review. Exit 0. Git reported pre-existing LF-to-CRLF notices for
  `.env.example` and `README.md`. Research files were already in an
  untracked tree, so the new files were reviewed directly.
- Ran `git check-ignore` on the live blank register, registry and preparation
  event, and `git ls-files -- research/dataset_audit/annotation_private`.
  Exit 0 for the combined check. The private data were ignored and zero private
  data files were tracked.
- Before the Git framing fix, focused runs of 14 tests took 657.789 s and
  209.428 s, and a full run of 100 took 282.170 s. Each exited 1 on the same
  Git ignore assertion. Windows text-mode input added carriage returns to the
  path strings. NUL-delimited input fixed the test, and the actual ignore
  rules already covered the private files. The final runs above passed.
- Early initialization checks exited 2 while verifying Windows ACLs. The
  implementation now loads the matching PowerShell security module, applies
  the DACL on the empty workspace, and inherits the restricted parent ACL for
  journal staging. The first blank preparation event's permissions were
  corrected without changing its bytes. No execution artifacts existed.
- In a live negative-path batch, `stage-evaluator`, `confirm-handoff`,
  `validate`, `receive`, `lock`, `disagreements`, `stage-adjudicator` and
  `stage-peer-review` returned approval-gate exit 2. A concurrent 8A regression
  fixture triggered the strict tree ACL check during the export attempt. The
  batch exited 1 because it expected an approval diagnostic. The final CLI
  batch ran after the fixture was removed and verified the export gate and
  live pending status.

## Security, export readiness and remaining work

The live Windows DACL checks passed. The synthetic tests exercised the software
boundary and byte integrity. Actual institutional authority, role workspaces,
participant identities, consent, calibration, source privacy and evaluator
independence require genuine reviewed evidence. No external authority or
recipient access was verified. The audit chain detects ordinary changes and
partial publication under a trusted coordinator account. Privileged rewrite or
rollback remains possible, and neither the journal nor receipts prove identity
or provide WORM storage.

The software can produce an export from complete locked judgments and a
separately reviewed eligibility policy. The live workspace has neither.
Post-reveal corrections and final-resolution amendments require separate
protocol review. The proposed sample is label-informed diversity sampling on a
single problem, with no claim of random representativeness or verified gold.

The next action is for an authorized coordinator to collect and verify all
17 approvals, complete manual privacy review of the 50 sources, document
distinct participant accounts and calibration, and obtain explicit release
authorization. Follow the [approval register](MILESTONE-8B-APPROVAL-REGISTER.md)
and [operations guide](MILESTONE-8B-OPERATIONS-GUIDE.md). The
[8C handoff](MILESTONE-8B-HANDOFF-TO-8C.md) remains pending actual authorized
annotations, verified adjudication, and a reviewed export.
