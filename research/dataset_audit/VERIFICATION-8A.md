# Milestone 8A verification — 2026-11-03

Final status: **PREPARED_PENDING_RESEARCH_APPROVAL**.
Technically prepared as restricted local staging; **NOT authorized for
distribution**. No real evaluator submissions were collected, no packets sent,
and Milestone 8B was not started. E1, E2 and ADJ are role placeholders, not claimed
real identities or completed research participation.

## Created and modified files

New public implementation/documentation, all under `research/dataset_audit/`:

- `annotation_common.py`: frozen input checks, neutral schema/version contracts,
  ACL restriction, packet integrity and safe CSV handling.
- `prepare_annotations.py`: private keyed opaque IDs, separate presentation
  orders, local source staging, privacy signals, blank templates, verify-only mode.
- `validate_annotations.py`: schema/identity/coverage/status/timestamp/version/
  supersession validation, explicit local checksum locks, independent adjudication
  and resolution validation. No correction or backend import.
- `test_annotations.py`: synthetic annotation/lock tests and local frozen-pilot
  packet integrity/blinding/reproducibility checks.
- `reports/annotation_protocol_v1.2.md`: revised active labels, hash privacy,
  calibration, independence, stop conditions, adjudication and privacy workflow.
- `reports/annotation_readiness_checklist.md`: evidenced technical checks, separate
  pending research/institutional approvals.
- `reports/calibration_memo_template.md`: DRAFT only, no invented material,
  discussion, participants, decisions or outcomes.
- `ANNOTATION-README.md`: schema, directory/access separation and exact commands.
- `VERIFICATION-8A.md`: this report.
- `annotation_private/.gitignore`: protects the entire private area except itself.

Modified existing file: only `research/dataset_audit/.gitignore`, adding private-
directory protections. Original dataset/v1.0/v1.1 code, reports, questions, rubric,
labels and verification files are preserved. No backend, migration, database,
dependency or root project file changed as part of this milestone.

Generated private local material (Git-ignored; never uploaded or displayed):

- `annotation_private/id_key.key`: random coordinator-only 32-byte ID key.
- `annotation_private/coordinator_mapping.csv`: exactly 50 opaque/provenance
  mappings, including source/problem checksums, split/row references, rubric,
  revision, sample seed and method. No publisher labels are added to this file.
- `annotation_private/packet_manifest.json`: coordinator-only content/order/file
  integrity, privacy-review status and distribution block.
- `annotation_private/privacy_review.csv`: signal locations only; currently header
  only because no heuristic flags were found.
- `annotation_private/E1/`: 50 evaluator JSON packets.
- `annotation_private/E2/`: 50 evaluator JSON packets.
- `annotation_private/templates/evaluator_E1_template.csv`: 300 blank records.
- `annotation_private/templates/evaluator_E2_template.csv`: 300 blank records.
- `annotation_private/templates/adjudicator_initial_template.csv`: 300 blank
  independent-phase placeholders with no peer-label fields; later filter to
  actual disputes only after independent E1/E2 locks exist.
- `annotation_private/templates/adjudication_template.csv`: 300 blank separate
  resolution placeholders with the required adjudication fields.
- `annotation_private/validation/annotation_validation_report.json`: preparation
  template report; zero accepted annotations, 600 structurally valid blank rows.
- `annotation_private/validation/E1_template_validation.json` and
  `E2_template_validation.json`: 300 expected/received template rows each.
- `annotation_private/validation/preparation_verification.json`: final technical
  aggregate and preservation/code hashes, coordinator-only.

## Stage 1/2 — original integrity

The actual v1.1 verification files are at the audit directory root, not under
`reports/`; this path discrepancy was recorded and no files moved. Existing
verification checks pass for the fixed CodeGraderBench revision, specified
problem and original rubric checksum. Every selected source, label, split/row
reference and original criterion definition was checked against the raw snapshot.

Result: 50 proposed source groups, exactly 50 unique source hashes, one exact
original question and six exact original criteria. Both E1/E2 source strings
preserve exact UTF-8 content. Original raw/v1.0/v1.1 hashes match before and after
preparation/tests. Hashes identify source content, not verified unique students.

## Stages 3–6 — protocol, packets, templates and validation

Protocol v1.2 explicitly permits only A/B/C. D remains inactive; no numerical
marks, maxima or category weights were inferred. Hashes, publisher identifiers,
labels/distributions and internal IDs stay in coordinator-controlled evidence.
Packets have exactly four keys: opaque ID, original question, original rubric,
unchanged source. The neutral rubric version is not a checksum or publisher ID.

E1 and E2 each have the same 50 opaque IDs and source contents, with different
independently domain-separated HMAC presentation orders. No mapping/manifest is
inside either evaluator directory. Checksums and packet content reproduce with
the same private ID key and frozen inputs; the temporary-copy test verifies both
copies and equality to the actual staged package. Key creation is random once,
then persisted; no public seed allows direct provenance lookup.

Automatic privacy scan result: **0 flagged items, 0 signals**. All **50 manual
privacy reviews remain PENDING**, as do research approval and release. The scan
checks comments/literals without logging matched text and is not proof of anonymity.
No source content is scrubbed or rewritten and no packet is distributable yet.

Each E1/E2 template has exactly 300 unique known item/criterion rows and the
required schema/versions. They contain blank annotations/statuses/rationales/
timestamps. `--template-check` passes with zero accepted annotations. Ordinary
annotation validation correctly rejects blank templates: they are not research data.
The combined preparation report is TEMPLATES_VALID_NOT_ANNOTATED.

Validation tests cover all requested positive and negative cases: role, IDs,
criterion coverage, duplicates, extra/missing items, A/B/C-only, NOT_RATEABLE null,
rationale, line ranges, UTC dates, protocol/rubric versions, initial version,
supersession chains, modified locked records, and publisher/score column rejection.
Reports contain counts/error codes, not arbitrary submitted data; no automatic
correction, default labels, mark calculation, aggregation or import exists.

Adjudication tests cover agreement, disagreement, NOT_RATEABLE, independent
initial judgment lock, corrected-peer stale-basis rejection, preserved peer/initial
records and UNRESOLVED null resolution. A full synthetic CLI phase test creates
a peer-free blank dispute template, locks an initial judgment, validates a separate
resolution and rejects a stale basis. These synthetic records are confined to
temporary private test directories and deleted on test completion. No real lock
store or actual annotation records exist in the staged package.

## Stages 7/8 — commands and test results

Executed from the repository root:

```powershell
$python = '.\research\dataset_audit\.venv\Scripts\python.exe'
$audit = 'research/dataset_audit'
& $python -m py_compile "$audit/annotation_common.py" "$audit/prepare_annotations.py" "$audit/validate_annotations.py"
& $python "$audit/prepare_annotations.py"
& $python -m unittest discover -s $audit -p 'test_annotations.py' -v
& $python -m unittest discover -s $audit -p 'test_*.py' -v
& $python "$audit/prepare_annotations.py" --verify-only
git diff --check
```

New focused suite: **34 passed**, first in 10.670 seconds, then in 10.027 seconds
after additional CLI phase/output-safety assertions. Final complete relevant
research suite: **86 passed in 33.633 seconds, zero skipped, zero failed**. This
includes all existing 52 audit/review cases and 34 new annotation-preparation cases.
No backend/database tests were invoked because this task must remain isolated.

Intentionally invalid synthetic annotations, stale locks, output overwrite
attempts and tampered temporary packets are rejected as expected. Their INVALID/
safe-error outputs are passing negative tests, not failed tests. There were no
failing automated tests or skipped/incomplete tests. An initial standalone
line-based Git-ignore audit assertion failed; a NUL-delimited `git check-ignore
--stdin -z` audit confirmed all private files ignored. No protection change was
needed; the corrected check and `git ls-files` verify zero private tracked files.

Compilation, new-source/document whitespace, packet/source/rubric integrity and
Markdown link/fence checks pass. Git emits only existing LF/CRLF notices for
unrelated pre-existing root files. Original upstream whitespace is preserved.

## Security review and remaining limits

The current Windows ACL was independently inspected: directory inheritance is
disabled and only coordinator account/SYSTEM access remains. File generation
uses safe derived filenames and local standard libraries; only trusted OS ACL
commands are invoked. Student code is always data. Git-ignore checks cover keys,
mapping, all packet files, templates, validation and later lock data. Private
materials are not committed, transmitted, uploaded, exposed by APIs or displayed.

Checksums/exclusive lock files detect edits but are not signatures, WORM storage
or proof of human behavior. The file owner/system administrator remains trusted.
Actual evaluator identities, their separate access accounts, qualifications,
conflicts, prior exposure and human independence require manual evidence. Public
dataset lookup or collusion cannot be completely excluded technically. Code
compatibility remains static and publisher annotation provenance remains UNKNOWN.

Institutional/privacy and research rights approvals, every manual privacy review,
non-pilot calibration material, discussion outcomes, approved interpretation memo,
retention/deletion and incident procedures, recipient access controls and explicit
coordinator/research release authorization all remain pending. Final resolution
validation currently supports version-1 adjudication records; later corrections
need a separately reviewed append-only resolution-version procedure.

## Next step (verification and human review only)

```powershell
.\research\dataset_audit\.venv\Scripts\python.exe research/dataset_audit/prepare_annotations.py --verify-only
```

Review `reports/annotation_readiness_checklist.md`, the v1.2 protocol and
`ANNOTATION-README.md`. Do not distribute/collect data or start 8B until explicit
human/research approval is supplied. **PREPARED_PENDING_RESEARCH_APPROVAL**.
