# Milestone 8C initial audit

The live 8B CLI reported `PREPARED_PENDING_RESEARCH_APPROVAL` and
`annotation_release_authorized: false`. The protected register contains 17
pending decisions and no evidence. All four research roles are unassigned.
The verified journal contains one preparation event. There are no actual
E1/E2 submissions, peer lock receipts, adjudication records, or exports.
Export checksum verification is unavailable because both export files are
absent. Eligibility review and authorized handoff remain pending.

| Location under `research/dataset_audit/` | Inspection |
| --- | --- |
| `raw/`, `verification.json`, `verification_v1_1.json`, Dataset Audit verification reports and pilot reports | Reloaded the frozen pilot and verified 29 frozen inputs, including upstream source provenance and original rubric definitions. |
| `ANNOTATION-README.md`, `VERIFICATION-8A.md`, `reports/annotation_protocol*.md`, `reports/annotation_readiness_checklist.md` | Compared the preparation rules and the controlling v1.2 protocol. |
| `annotation_common.py`, `prepare_annotations.py`, `validate_annotations.py`, private 8A packet manifest, mapping and templates | Verified 100 packet checksums, seven private control file checksums, exact source hashes, 50 mapped opaque IDs, different role orders, and four blank templates. |
| `milestone_8b/MILESTONE-8B-*.md` | Reviewed the initial audit, approval register, operations, implementation, security, verification, README and handoff. |
| `milestone_8b/` Python and tests | Traced approval, storage, intake, peer corrections, adjudicator phase order, receipts and exact reconstruction of the version-1 JSONL export. |
| `annotation_private/milestone_8b/` | Checked register and role state, journal inventory, and the absence of real locks, review records and export artifacts. Printed aggregate readiness only. |

Source `CodeGraderBench/CodeGraderBench` at frozen revision
`4d9ffacbeb4dc5a86793b78736b94e0907834d53`. Problem SHA-256
`541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736`.
Original rubric SHA-256
`83587903994d269b8ac285a53fb588216432ad85167a8a92d5a629155574ab68`.
Coverage is 50 sources by six criteria, with A/B/C active and D inactive.
Protocol is `1.2` and rubric version is `frozen-original-rubric-v1`.
The source groups were selected by label-informed diversity sampling from the
publisher training split. Unique students and publisher rater provenance are unknown.

The planned 8C architecture is a read-only consumer of the canonical local 8B
journal, with a second exact-schema and eligibility check, explicit handoff and
analysis-plan evidence, pure statistics, deterministic reporting, and a separate
ignored output area. The CLI will accept no replacement input or test flag.
The live phase is blocked at 8B authorization and reference availability.
