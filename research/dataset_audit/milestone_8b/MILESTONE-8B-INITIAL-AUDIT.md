# Milestone 8B initial audit

Status `PREPARED_PENDING_RESEARCH_APPROVAL`.

## Repository and frozen inputs

Inspected the local research workspace before editing. The production backend and
its pre-existing working-tree changes are outside this milestone.

| Location under `research/dataset_audit/` | Finding |
| --- | --- |
| `ANNOTATION-README.md`, `VERIFICATION-8A.md`, `reports/annotation_readiness_checklist.md` | Preparation and manual approval prerequisites are documented. |
| `reports/annotation_protocol.md`, `reports/annotation_protocol_v1.2.md` | v1.1 is the frozen proposal. v1.2 is the controlling preparation and annotation protocol. |
| `raw/manifest.json`, `raw/records.jsonl`, `raw/upstream/`, `verification.json`, `verification_v1_1.json`, `reports/` | Read-only verification checked 29 frozen inputs, upstream checksums, v1.0/v1.1 checksums, sample provenance and original rubric definitions. The verification JSON files are at the audit root. |
| `annotation_common.py`, `prepare_annotations.py` | Reusable packet verification, exact content checks and CSV contracts. |
| `validate_annotations.py`, `test_annotations.py`, `test_inspect_dataset.py`, `test_prepare_review.py` | Reusable evaluator, correction, comparison and adjudication validation. Legacy locks rely on procedural approval and separately read input bytes for hashing and copying. |
| `annotation_private/` and its existing ignore rules | Read-only checks covered 100 packet checksums, 7 private control files (mapping, key, privacy flags and four templates), original source hashes, opaque ID derivation, role-specific order and exact original content. Windows inheritance is disabled at the staging root. Git reported no tracked private files. |

Both packet roles contain the same 50 exact source groups in different orders.
All four templates contain 300 blank records with the expected keys and fields.
The mapping agrees with the frozen source IDs, split/row references and revision.
There are zero heuristic flags and 50 pending manual privacy reviews. No packets
were regenerated and no identifiers or private contents were printed.

- Dataset revision `4d9ffacbeb4dc5a86793b78736b94e0907834d53`
- Selected problem SHA-256 `541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736`
- Original rubric SHA-256 `83587903994d269b8ac285a53fb588216432ad85167a8a92d5a629155574ab68`
- Six criteria, A/B/C active, D inactive, protocol `1.2`, rubric `frozen-original-rubric-v1`

`prepare_annotations.py --verify-only` exited 0. A separate Python audit using
`load_pilot`, `verify_package`, the mapping, and the template validator exited 0
after adding the audit directory to Python's module search path. The first
invocation of that standalone check failed at import before reading any data.
No critical integrity check failed.

## Gaps and implementation boundaries

There was no approval register, verified onboarding, approved transfer channel,
controlled real intake or export. Preserve the v1.2 rule that NOT_RATEABLE has
a null label **and an explanation**. Route live actions through an internally
gated coordinator workflow and retire the live path through the old validator.
Bind receipts to exact validated bytes and prior events. Separate adjudicator
staging from peer reveal and preserve unresolved outcomes for 8C.

Institutional verification, privacy review, independent identities, calibration,
approved external role-specific access, and explicit release authority require
real evidence. Use a manual handoff at that boundary. Changes after peer reveal,
final-resolution amendments, and a new eligibility policy require separate
research review. The local software cannot determine whether a person is
authorized or whether a free-text rationale contains identifying information.
